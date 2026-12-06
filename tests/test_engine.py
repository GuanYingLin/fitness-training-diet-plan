from dataclasses import replace

import pytest

from engine import (
    AUTHOR_CASE, CASES, CUSTOM_CASE, EMPTY_PLAN, MUSCLE_GROUPS, SET_FIELDS, SPLITS, Status, Verdict,
    bmr_mifflin_st_jeor, calculation_details, check_carbs, check_energy, check_fat, check_intensity,
    check_protein, check_rows, check_session_time, check_split, check_volume, current_volume_row_index,
    evaluate, input_checklist, is_ready, key_points, macro_chart_rows, macro_kcal, micro_details,
    muscle_frequency, normalize_plan, resistance_met, session_kcal, session_minutes_needed,
    split_frequency_table, training_load, verdict_headline, volume_sensitivity, warnings,
)

AUTHOR = CASES[AUTHOR_CASE]


def sets_all(n: int) -> dict:
    return {f: n for f in SET_FIELDS}


# ---------------------------------------------------------------------------
# 作者範例驗收數字
# ---------------------------------------------------------------------------

class TestAuthorCase:
    @pytest.fixture(scope="class")
    def r(self):
        return evaluate(AUTHOR)

    def test_energy(self, r):
        assert r.bmr == pytest.approx(10 * 70 + 6.25 * 172 - 5 * 30 + 5)  # 1,630
        assert r.activity_factor == 1.30
        assert r.met == 5.0
        assert r.training_kcal_week == pytest.approx((5 - 1) * 70 * 1.25 * 4)  # 1,400
        assert r.training_kcal_day == pytest.approx(200)
        assert r.tdee == pytest.approx(1630 * 1.3 + 200)  # 2,319
        assert r.target_kcal == pytest.approx((2319 * 1.10, 2319 * 1.15))
        assert r.intake_kcal == pytest.approx(140 * 4 + 340 * 4 + 75 * 9)  # 2,595
        assert r.weekly_weight_change_kg == pytest.approx((2595 - 2319) * 7 / 7700)

    def test_lean_mass_reference(self, r):
        assert r.lean_mass_kg == pytest.approx(57.4)
        assert r.bmr_katch == pytest.approx(370 + 21.6 * 57.4)

    def test_training(self, r):
        assert r.frequency == 2
        assert r.total_sets == 70
        assert r.weekly_hours == pytest.approx(5.0)
        assert r.minutes_needed == pytest.approx(70 / 4 * 3 + 10)

    def test_macros(self, r):
        assert r.protein_g_per_kg == pytest.approx(2.0)
        assert r.load == "light"
        assert r.carb_range == (3.0, 5.0)
        assert r.fat_share == pytest.approx(675 / 2595)
        assert r.protein_attainment == pytest.approx(140 / 112)

    def test_all_checks_pass(self, r):
        for c in r.training_checks + r.diet_checks + r.micro_checks:
            assert c.status == Status.PASS, c

    def test_verdict(self, r):
        assert r.verdict == Verdict.EXCELLENT
        assert verdict_headline(r) == "計畫配置優良（訓練與宏量雙達標）"
        assert warnings(r) == []

    def test_text_outputs(self, r):
        assert "1,630" in calculation_details(r)
        assert "Katch-McArdle" in calculation_details(r)
        assert "36 g" in micro_details(r)
        assert len(key_points(r)) == 3
        rows = check_rows(r.training_checks)
        assert list(rows[0]) == ["項目", "計畫值", "建議區間", "狀態", "說明"]


# ---------------------------------------------------------------------------
# 能量代謝
# ---------------------------------------------------------------------------

def test_bmr_female():
    assert bmr_mifflin_st_jeor("female", 55, 160, 25) == pytest.approx(550 + 1000 - 125 - 161)


@pytest.mark.parametrize("rpe,met", [(6, 3.5), (6.5, 3.5), (7, 5.0), (8.5, 5.0), (9, 6.0), (10, 6.0)])
def test_resistance_met(rpe, met):
    assert resistance_met(rpe) == met


def test_session_kcal_net_met():
    assert session_kcal(80, 60, 9) == pytest.approx(5 * 80)


@pytest.mark.parametrize("goal,factor", [("bulk", (1.10, 1.15)), ("cut", (0.80, 0.85)),
                                         ("recomp", (0.95, 1.05))])
def test_target_kcal_by_goal(goal, factor):
    r = evaluate(replace(AUTHOR, goal=goal))
    assert r.target_kcal == pytest.approx((r.tdee * factor[0], r.tdee * factor[1]))


def test_activity_increases_tdee():
    tdees = [evaluate(replace(AUTHOR, activity=a)).tdee for a in ("sedentary", "light", "moderate", "high")]
    assert tdees == sorted(tdees)


def test_training_load_threshold():
    assert training_load(4, 75) == "light"      # 42.9 分/日
    assert training_load(5, 63) == "moderate"   # 45 分/日
    assert training_load(0, 0) == "light"


# ---------------------------------------------------------------------------
# Check ① 分化匹配度
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("split,days,status", [
    ("full_body", 2, Status.PASS),
    ("full_body", 3, Status.PASS),
    ("full_body", 5, Status.WARN),        # 全身練太多天，恢復壓力
    ("full_body", 1, Status.WARN),        # 每肌群 1 次/週
    ("upper_lower", 4, Status.PASS),
    ("upper_lower", 3, Status.WARN),      # 1.5 次/週
    ("upper_lower", 1, Status.FAIL),      # 一週輪不完
    ("ppl", 6, Status.PASS),
    ("ppl", 3, Status.WARN),              # 1 次/週
    ("ppl", 2, Status.FAIL),
    ("body_part", 2, Status.FAIL),        # 每週 2 天卻選四分化
    ("body_part", 4, Status.WARN),        # 1 次/週，低於 2 次
    ("upper_lower", 7, Status.WARN),      # 無休息日
])
def test_check_split(split, days, status):
    assert check_split(days, split).status == status


def test_split_frequency():
    assert muscle_frequency(6, "ppl") == 2
    assert muscle_frequency(4, "body_part") == 1
    assert muscle_frequency(3, "full_body") == 3


def test_split_warning_suggests_alternative():
    assert "全身訓練" in check_split(3, "ppl").note
    assert "二分化" in check_split(4, "body_part").note
    assert "輪不完" in check_split(2, "body_part").note


def test_split_table_lists_all_splits():
    rows = split_frequency_table(2)
    assert len(rows) == len(SPLITS)
    assert rows[-1]["判定"] == Status.FAIL.value
    assert split_frequency_table(0)[0]["判定"] == "—"


def test_body_part_two_days_fixes_training():
    r = evaluate(replace(AUTHOR, split="body_part", training_days=2, session_minutes=150))
    assert r.verdict == Verdict.FIX_TRAINING
    assert "分化匹配度" in verdict_headline(r)


# ---------------------------------------------------------------------------
# Check ① 訓練容量、強度、時間
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("n,status", [(0, Status.FAIL), (9, Status.FAIL), (10, Status.PASS),
                                      (20, Status.PASS), (21, Status.WARN)])
def test_volume_boundaries(n, status):
    assert check_volume({g: n for g in MUSCLE_GROUPS}, freq=3).status == status


def test_volume_worst_group_wins():
    sets = {g: 14 for g in MUSCLE_GROUPS} | {"arms": 6, "legs": 24}
    c = check_volume(sets, freq=2)
    assert c.status == Status.FAIL
    assert "手臂" in c.note and "腿" in c.note


def test_volume_per_session_too_high():
    c = check_volume({g: 18 for g in MUSCLE_GROUPS}, freq=1)  # 單次 18 組
    assert c.status == Status.WARN
    assert "報酬遞減" in c.note


@pytest.mark.parametrize("rpe,status", [(6, Status.WARN), (7, Status.PASS), (9, Status.PASS),
                                        (10, Status.WARN)])
def test_intensity(rpe, status):
    assert check_intensity(rpe).status == status


def test_session_time():
    need = session_minutes_needed(70, 4)
    assert need == pytest.approx(62.5)
    assert check_session_time(60, need).status == Status.PASS     # ≥ 90%
    assert check_session_time(50, need).status == Status.WARN
    assert session_minutes_needed(70, 0) == 0


def test_volume_sensitivity_table():
    r = evaluate(AUTHOR)
    rows = volume_sensitivity(r)
    assert rows[0]["每肌群每週組數"] == 4 and rows[-1]["每肌群每週組數"] == 30
    labels = {row["每肌群每週組數"]: row["容量判定"] for row in rows}
    assert labels[8] == "刺激不足" and labels[14] == "最佳肌肥大區間" and labels[22].startswith("恢復負擔")
    idx = current_volume_row_index(r, rows)
    assert rows[idx]["每肌群每週組數"] == 14
    assert current_volume_row_index(r, []) is None
    times = [row["單次課表需時(分)"] for row in rows]
    assert times == sorted(times)


# ---------------------------------------------------------------------------
# Check ② 宏量營養素階梯：增肌／減脂邊界
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("goal,g,status", [
    ("bulk", 1.59 * 70, Status.FAIL),
    ("bulk", 1.6 * 70, Status.PASS),
    ("bulk", 2.2 * 70, Status.PASS),
    ("bulk", 2.3 * 70, Status.WARN),
    ("recomp", 1.6 * 70, Status.PASS),
    ("cut", 1.9 * 70, Status.FAIL),        # 增肌夠，減脂期不夠
    ("cut", 2.0 * 70, Status.PASS),
    ("cut", 2.4 * 70, Status.PASS),
    ("cut", 2.5 * 70, Status.WARN),
])
def test_protein_boundaries(goal, g, status):
    from engine import PROTEIN_G_PER_KG
    assert check_protein(g, 70, PROTEIN_G_PER_KG[goal], goal).status == status


def test_cut_protein_note_mentions_lean_mass():
    assert "瘦體組織" in check_protein(100, 70, (2.0, 2.4), "cut").note


@pytest.mark.parametrize("fat_g,status", [(44, Status.FAIL), (45, Status.PASS),
                                          (77, Status.PASS), (80, Status.WARN)])
def test_fat_share_boundaries(fat_g, status):
    assert check_fat(fat_g, 2000).status == status   # 20% = 44.4 g、35% = 77.8 g


@pytest.mark.parametrize("goal,carbs,status", [
    ("bulk", 200, Status.FAIL),      # 2.86 g/kg < 3
    ("bulk", 210, Status.PASS),
    ("bulk", 350, Status.PASS),
    ("bulk", 360, Status.WARN),
    ("cut", 150, Status.WARN),       # 減脂期碳水偏低只提醒
])
def test_carb_boundaries(goal, carbs, status):
    assert check_carbs(carbs, 70, (3.0, 5.0), "light", goal).status == status


@pytest.mark.parametrize("intake,status", [(1899, Status.FAIL), (1900, Status.WARN), (1950, Status.WARN), (2000, Status.PASS),
                                           (2200, Status.PASS), (2300, Status.WARN), (2301, Status.FAIL)])
def test_energy_boundaries(intake, status):
    assert check_energy(intake, (2000, 2200), "bulk").status == status


def test_cut_plan_verdict():
    """減脂：增肌期的飲食直接拿來減脂，熱量過高；蛋白質 2.0 g/kg 剛好在減脂下限。"""
    r = evaluate(replace(AUTHOR, goal="cut"))
    assert r.verdict == Verdict.FIX_DIET
    names = [c.name for c in r.diet_checks if c.status == Status.FAIL]
    assert names == ["熱量目標"]
    assert r.protein_range == (2.0, 2.4)
    # 1.9 g/kg：增肌期達標、減脂期不足
    r2 = evaluate(replace(AUTHOR, goal="cut", protein_g=133))
    assert [c.name for c in r2.diet_checks if c.status == Status.FAIL] == ["熱量目標", "第一階：蛋白質底線"]
    assert evaluate(replace(AUTHOR, protein_g=133)).diet_checks[1].status == Status.PASS


def test_cut_plan_passes_when_adjusted():
    # 減脂目標約 1,855–1,971 kcal；蛋白質 2.2 g/kg、脂肪 25%、其餘碳水
    p = replace(AUTHOR, goal="cut", protein_g=154, fat_g=53, carbs_g=200, fiber_g=30)
    r = evaluate(p)
    assert r.diet_ok, check_rows(r.diet_checks)
    assert r.weekly_weight_change_kg < 0
    assert r.verdict in (Verdict.EXCELLENT, Verdict.GOOD)


def test_both_fail_verdict():
    r = evaluate(replace(AUTHOR, split="body_part", training_days=2, fat_g=30))
    assert r.verdict == Verdict.FIX_BOTH
    h = verdict_headline(r)
    assert "訓練" in h and "飲食" in h and "脂肪底線" in h


def test_good_verdict_with_warnings():
    r = evaluate(replace(AUTHOR, protein_g=165, carbs_g=315))   # 蛋白質 2.36 g/kg 高於上限
    assert r.verdict == Verdict.GOOD
    assert r.diet_checks[1].status == Status.WARN
    assert "1 項可微調" in verdict_headline(r)


def test_macro_chart_rows():
    rows = macro_chart_rows(evaluate(AUTHOR))
    assert [row["營養素"] for row in rows] == ["蛋白質", "碳水化合物", "脂肪"]
    assert sum(row["實際占比(%)"] for row in rows) == pytest.approx(100, abs=0.2)
    assert all(row["判定"] == "區間內" for row in rows)
    assert rows[2]["建議下限(%)"] == 20 and rows[2]["建議上限(%)"] == 35


def test_macro_kcal():
    assert macro_kcal(100, 200, 50) == 100 * 4 + 200 * 4 + 50 * 9


# ---------------------------------------------------------------------------
# Check ③ 微量元素
# ---------------------------------------------------------------------------

def test_micro_skip_when_empty():
    r = evaluate(replace(AUTHOR, fiber_g=0, water_ml=0))
    assert [c.status for c in r.micro_checks] == [Status.SKIP, Status.SKIP]
    assert r.verdict == Verdict.EXCELLENT   # 選填不影響結論
    assert any("未填" in s for s in key_points(r))


def test_micro_targets():
    r = evaluate(replace(AUTHOR, fiber_g=20, water_ml=1500))
    assert r.fiber_target == pytest.approx(2595 / 1000 * 14)
    assert r.water_range == pytest.approx((2100, 2450))
    assert [c.status for c in r.micro_checks] == [Status.WARN, Status.WARN]
    assert r.verdict == Verdict.EXCELLENT


def test_micro_reference_only_when_macros_fail():
    r = evaluate(replace(AUTHOR, protein_g=80))
    assert any("僅供參考" in s for s in key_points(r))


# ---------------------------------------------------------------------------
# 防呆與警告
# ---------------------------------------------------------------------------

def test_normalize_clamps_inputs():
    p, notes = normalize_plan(replace(AUTHOR, training_days=9, rpe=12, body_fat_pct=80,
                                      sets_chest=99, protein_g=-5, goal="bogus"))
    assert p.training_days == 7 and p.rpe == 10 and p.body_fat_pct is None
    assert p.sets_chest == 40 and p.protein_g == 0 and p.goal is None
    assert len(notes) == 4


def test_normalize_nan_and_none():
    p, _ = normalize_plan(replace(AUTHOR, carbs_g=float("nan"), age=None, water_ml="abc"))
    assert p.carbs_g == 0 and p.age is None and p.water_ml == 0


def test_warning_below_bmr():
    r = evaluate(replace(AUTHOR, goal="cut", protein_g=150, carbs_g=100, fat_g=40))
    assert any("低於基礎代謝" in w for w in warnings(r))


def test_warning_underweight_cut_and_minor():
    r = evaluate(replace(AUTHOR, goal="cut", weight_kg=50, age=16))
    ws = " ".join(warnings(r))
    assert "BMI" in ws and "未成年" in ws


def test_evaluate_rejects_incomplete_plan():
    with pytest.raises(ValueError):
        evaluate(EMPTY_PLAN)


# ---------------------------------------------------------------------------
# 空狀態與範例切換
# ---------------------------------------------------------------------------

def test_cases_order():
    assert list(CASES) == [CUSTOM_CASE, AUTHOR_CASE]
    assert CUSTOM_CASE == "自行輸入（清空）"


def test_custom_case_is_empty():
    p = CASES[CUSTOM_CASE]
    assert p is EMPTY_PLAN
    assert p.sex is p.age is p.height_cm is p.weight_kg is p.body_fat_pct is None
    assert p.goal is p.activity is p.split is p.rpe is None
    assert p.training_days == 0 and p.session_minutes == 0
    assert all(v == 0 for v in p.sets.values())
    assert p.protein_g == p.carbs_g == p.fat_g == p.fiber_g == p.water_ml == 0


def test_empty_plan_not_ready():
    assert not is_ready(EMPTY_PLAN)
    todo = input_checklist(EMPTY_PLAN)
    assert len(todo) == 5
    assert not any(done for _, done in todo)


def test_author_ready():
    assert is_ready(AUTHOR)
    assert all(done for _, done in input_checklist(AUTHOR))


def test_ready_without_optional_fields():
    p = replace(AUTHOR, body_fat_pct=None, fiber_g=0, water_ml=0)
    assert is_ready(p)
    assert evaluate(p).bmr_katch is None


@pytest.mark.parametrize("field,value,item", [
    ("sex", None, 0), ("weight_kg", None, 0), ("goal", None, 1), ("activity", None, 1),
    ("training_days", 0, 2), ("rpe", None, 2), ("split", None, 2), ("session_minutes", 0, 2),
    ("protein_g", 0, 4),
])
def test_ready_requires_each_field(field, value, item):
    p = replace(AUTHOR, **{field: value})
    assert not is_ready(p)
    assert not input_checklist(p)[item][1]


def test_ready_requires_any_sets():
    p = replace(AUTHOR, **sets_all(0))
    assert not is_ready(p)
    assert is_ready(replace(p, sets_legs=12))

"""個人健身訓練與飲食計畫評估系統：計算引擎。

這個模組只放純 Python 計算邏輯與判斷規則，不含任何 Streamlit 程式碼，
方便單獨測試，也方便日後換成其他介面。

定位：把公開的運動科學與營養文獻公式自動化試算，不提供個人化醫療或營養處方。

檢核分成三塊：
- Check ① 訓練計畫效益：分化匹配度、每肌群每週有效組數、訓練強度、單次訓練時間
- Check ② 宏量營養素階梯：熱量目標 → 第一階蛋白質 → 第二階脂肪與碳水
- Check ③ 微量元素加分項：膳食纖維、飲水量（選填，宏量過關後再看）
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Optional

# ---------------------------------------------------------------------------
# 頁尾資訊
# ---------------------------------------------------------------------------

AUTHOR = "林冠穎"
GITHUB_URL = "https://github.com/GuanYingLin/fitness-training-diet-plan"
DATA_UPDATED = "2026-12-06"  # 文獻公式與基準的最後查證日
DISCLAIMER = ("本系統為公開運動科學與營養文獻公式之自動化試算工具，結果為族群平均值的粗估，"
              "不構成個人化醫療、營養或訓練處方。患有慢性病、懷孕、未成年或有飲食疾患者，"
              "請先諮詢醫師、營養師或合格教練。")
SOURCES_SHORT = ("Mifflin-St Jeor 1990、Compendium of Physical Activities 2024、"
                 "Schoenfeld 等 2016／2017／2019、ISSN 立場聲明 2017、ACSM 2016、IOM DRIs")

# ---------------------------------------------------------------------------
# 常數基準表
# ---------------------------------------------------------------------------

DAYS_PER_WEEK = 7
KCAL_PER_KG_BODY_MASS = 7700  # 體重每變化 1 kg 約需的能量差（Wishnofsky 1958 的常用近似）

#: 熱量換算（Atwater 係數，kcal/g）
KCAL_PER_G = {"protein": 4, "carbs": 4, "fat": 9}

SEX_LABELS = {"male": "男", "female": "女"}

#: 體態目標 → (標籤, 目標熱量相對 TDEE 的倍數區間)
GOALS = {
    "bulk": {"label": "增肌（熱量盈餘）", "kcal_factor": (1.10, 1.15)},
    "cut": {"label": "減脂（熱量赤字）", "kcal_factor": (0.80, 0.85)},
    "recomp": {"label": "體態重組／維持", "kcal_factor": (0.95, 1.05)},
}

#: 建議體重變化速率（每週占體重 %）：Iraki 等 2019（增肌 0.25–0.5%）、Helms 等 2014（減脂 0.5–1.0%）
WEIGHT_RATE_PCT = {"bulk": (0.25, 0.50), "cut": (-1.00, -0.50), "recomp": (-0.25, 0.25)}

#: 日常活動水平（NEAT，不含重訓）→ 非運動活動係數。
#: 以 1.2（久坐，含食物熱效應）為基底，每級 +0.1；重訓消耗另依 MET 計算，避免重複計入。
ACTIVITY_LEVELS = {
    "sedentary": {"label": "久坐（辦公室、通勤以搭車為主）", "factor": 1.20},
    "light": {"label": "輕度活動（每日步行約 5,000–7,500 步）", "factor": 1.30},
    "moderate": {"label": "中度活動（每日步行約 7,500–10,000 步、站立工作）", "factor": 1.40},
    "high": {"label": "高度活動（每日 > 10,000 步或勞力工作）", "factor": 1.50},
}

#: 訓練分化模式 → 一個循環需要幾次課表（每肌群每週頻率 = 每週天數 ÷ 循環次數）
SPLITS = {
    "full_body": {"label": "全身訓練（Full Body）", "cycle": 1, "days": (2, 4)},
    "upper_lower": {"label": "二分化（Upper/Lower 上下肢）", "cycle": 2, "days": (4, 6)},
    "ppl": {"label": "三分化（PPL 推拉腿）", "cycle": 3, "days": (6, 6)},
    "body_part": {"label": "四分化（部位分化）", "cycle": 4, "days": (4, 5)},
}

#: 主要大肌群
MUSCLE_GROUPS = {
    "chest": "胸",
    "back": "背",
    "legs": "腿（股四頭／後側鏈／臀）",
    "shoulders": "肩",
    "arms": "手臂（二頭／三頭）",
}
SET_FIELDS = [f"sets_{g}" for g in MUSCLE_GROUPS]

#: 每肌群每週頻率：Schoenfeld 等 2016 統合分析，每週 ≥ 2 次優於 1 次
FREQ_OPTIMAL = 2.0
#: 每肌群每週有效組數：Schoenfeld 等 2017 劑量反應（≥ 10 組）；Baz-Valle 等 2022（12–20 組）
VOLUME_RANGE = (10, 20)
#: 單次課表同一肌群超過此組數，報酬遞減（系統假設，見 ASSUMPTIONS_MD）
SESSION_SETS_PER_MUSCLE_MAX = 10
#: 肌肥大建議強度：RPE 7–9（距力竭 1–3 下，Refalo 等 2023）
RPE_RANGE = (7.0, 9.0)
RPE_MIN, RPE_MAX = 6.0, 10.0

#: 單次課表時間估算：每組（含組間休息）約 3 分鐘＋熱身 10 分鐘（系統假設）
MIN_PER_SET = 3.0
WARMUP_MIN = 10.0
SESSION_TIME_TOLERANCE = 0.9  # 可用時間 ≥ 需求 × 0.9 視為足夠

#: 重量訓練 MET（Compendium of Physical Activities，Herrmann 等 2024）依 RPE 分級
def resistance_met(rpe: float) -> float:
    """RPE ≤ 6.5 → 3.5（輕中度）；6.5–8.5 → 5.0（中等）；> 8.5 → 6.0（高強度）。"""
    if rpe <= 6.5:
        return 3.5
    if rpe <= 8.5:
        return 5.0
    return 6.0


#: 蛋白質（g/kg 體重）：ISSN（Jäger 等 2017；Aragon 等 2017）、Morton 等 2018
PROTEIN_G_PER_KG = {"bulk": (1.6, 2.2), "recomp": (1.6, 2.2), "cut": (2.0, 2.4)}
#: 脂肪占攝取熱量：ACSM 2016（Thomas 等）20–35%
FAT_ENERGY_SHARE = (0.20, 0.35)
#: 碳水（g/kg 體重）：ACSM 2016 依訓練量分級
CARB_G_PER_KG = {"light": (3.0, 5.0), "moderate": (5.0, 7.0)}
CARB_LOAD_THRESHOLD_MIN = 45.0  # 平均每日訓練分鐘 ≥ 45 視為中等訓練量
LOAD_LABELS = {"light": "輕中度訓練量（平均每日 < 45 分鐘）",
               "moderate": "中高訓練量（平均每日 ≥ 45 分鐘）"}

#: 微量元素與基礎指標：IOM DRIs（2005）纖維 14 g / 1,000 kcal；飲水 30–35 ml/kg
FIBER_G_PER_1000KCAL = 14.0
WATER_ML_PER_KG = (30.0, 35.0)

#: 輸入合理範圍（擋掉明顯打錯的值）
BODY_FAT_RANGE = (3.0, 60.0)
MAX_SETS_PER_GROUP = 40


def macro_kcal(protein: float, carbs: float, fat: float) -> float:
    """三大營養素換算熱量：蛋白質×4 + 碳水×4 + 脂肪×9。"""
    return protein * KCAL_PER_G["protein"] + carbs * KCAL_PER_G["carbs"] + fat * KCAL_PER_G["fat"]


# ---------------------------------------------------------------------------
# 資料結構
# ---------------------------------------------------------------------------

@dataclass
class UserPlan:
    """使用者輸入。None 或 0 代表未填。"""

    # A. 生理基準與體態目標
    sex: Optional[str] = None               # "male" / "female"
    age: Optional[float] = None
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    body_fat_pct: Optional[float] = None    # 選填（%）
    goal: Optional[str] = None              # GOALS 的 key
    activity: Optional[str] = None          # ACTIVITY_LEVELS 的 key

    # B. 訓練計畫（FITT 與分化）
    training_days: int = 0                  # 每週訓練天數 1–7
    session_minutes: float = 0.0            # 單次訓練時間
    rpe: Optional[float] = None             # 6–10
    split: Optional[str] = None             # SPLITS 的 key
    sets_chest: int = 0
    sets_back: int = 0
    sets_legs: int = 0
    sets_shoulders: int = 0
    sets_arms: int = 0

    # C. 飲食計畫（每日）
    protein_g: float = 0.0
    carbs_g: float = 0.0
    fat_g: float = 0.0
    fiber_g: float = 0.0                    # 選填
    water_ml: float = 0.0                   # 選填

    @property
    def sets(self) -> dict[str, int]:
        return {g: int(getattr(self, f"sets_{g}")) for g in MUSCLE_GROUPS}

    @property
    def intake_kcal(self) -> float:
        return macro_kcal(self.protein_g, self.carbs_g, self.fat_g)


def _nonneg(x) -> float:
    """把 None、NaN、負數、非數字一律轉成 0。"""
    if x is None:
        return 0.0
    try:
        x = float(x)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(x) or x < 0:
        return 0.0
    return x


def _opt(x) -> Optional[float]:
    v = _nonneg(x)
    return v if v > 0 else None


def normalize_plan(plan: UserPlan) -> tuple[UserPlan, list[str]]:
    """清理輸入：負數歸零、超出範圍夾回、選項不合法改為未填。回傳 (清理後 plan, 調整說明)。"""
    notes: list[str] = []

    days = int(_nonneg(plan.training_days))
    if days > DAYS_PER_WEEK:
        notes.append(f"每週訓練天數 {days} 超過 7 天，已調整為 7 天。")
        days = DAYS_PER_WEEK

    rpe = _opt(plan.rpe)
    if rpe is not None and not (RPE_MIN <= rpe <= RPE_MAX):
        clipped = min(max(rpe, RPE_MIN), RPE_MAX)
        notes.append(f"RPE {rpe:g} 超出 {RPE_MIN:g}–{RPE_MAX:g}，已調整為 {clipped:g}。")
        rpe = clipped

    bf = _opt(plan.body_fat_pct)
    if bf is not None and not (BODY_FAT_RANGE[0] <= bf <= BODY_FAT_RANGE[1]):
        notes.append(f"體脂率 {bf:g}% 不在 {BODY_FAT_RANGE[0]:g}–{BODY_FAT_RANGE[1]:g}% 合理範圍，已忽略。")
        bf = None

    sets = {}
    for g, name in MUSCLE_GROUPS.items():
        n = int(_nonneg(getattr(plan, f"sets_{g}")))
        if n > MAX_SETS_PER_GROUP:
            notes.append(f"{name}每週 {n} 組超過 {MAX_SETS_PER_GROUP} 組上限，已調整為 {MAX_SETS_PER_GROUP} 組。")
            n = MAX_SETS_PER_GROUP
        sets[f"sets_{g}"] = n

    clean = replace(
        plan,
        sex=plan.sex if plan.sex in SEX_LABELS else None,
        age=_opt(plan.age), height_cm=_opt(plan.height_cm), weight_kg=_opt(plan.weight_kg),
        body_fat_pct=bf,
        goal=plan.goal if plan.goal in GOALS else None,
        activity=plan.activity if plan.activity in ACTIVITY_LEVELS else None,
        training_days=days, session_minutes=_nonneg(plan.session_minutes), rpe=rpe,
        split=plan.split if plan.split in SPLITS else None,
        protein_g=_nonneg(plan.protein_g), carbs_g=_nonneg(plan.carbs_g), fat_g=_nonneg(plan.fat_g),
        fiber_g=_nonneg(plan.fiber_g), water_ml=_nonneg(plan.water_ml),
        **sets,
    )
    return clean, notes


# ---------------------------------------------------------------------------
# 範例
# ---------------------------------------------------------------------------

CUSTOM_CASE = "自行輸入（清空）"
AUTHOR_CASE = "作者範例"
AUTHOR_CASE_DESC = ("30 歲男性／172 cm／70 kg／體脂 18%／增肌期、輕度活動；二分化上下肢每週 4 天、"
                    "每次 75 分鐘、RPE 8、每肌群每週 14 組；每日蛋白質 140 g、碳水 340 g、脂肪 75 g")

EMPTY_PLAN = UserPlan()

CASES: dict[str, UserPlan] = {
    CUSTOM_CASE: EMPTY_PLAN,
    AUTHOR_CASE: UserPlan(
        sex="male", age=30, height_cm=172, weight_kg=70, body_fat_pct=18,
        goal="bulk", activity="light",
        training_days=4, session_minutes=75, rpe=8, split="upper_lower",
        sets_chest=14, sets_back=14, sets_legs=14, sets_shoulders=14, sets_arms=14,
        protein_g=140, carbs_g=340, fat_g=75, fiber_g=38, water_ml=3000,
    ),
}


# ---------------------------------------------------------------------------
# 空畫面引導
# ---------------------------------------------------------------------------

def input_checklist(plan: UserPlan) -> list[tuple[str, bool]]:
    """必填項目清單：(說明, 是否已填)。"""
    p, _ = normalize_plan(plan)
    return [
        ("A. 生理基準：性別、年齡、身高、體重",
         bool(p.sex and p.age and p.height_cm and p.weight_kg)),
        ("A. 體態目標與日常活動水平（NEAT）", bool(p.goal and p.activity)),
        ("B. 每週訓練天數、單次訓練時間、訓練強度（RPE）與分化模式",
         bool(p.training_days and p.session_minutes and p.rpe and p.split)),
        ("B. 各主要肌群每週有效訓練組數", any(v > 0 for v in p.sets.values())),
        ("C. 每日蛋白質、碳水化合物、脂肪攝取量（g）", p.protein_g > 0 and p.intake_kcal > 0),
    ]


def is_ready(plan: UserPlan) -> bool:
    """必填項目都填了才進行試算。"""
    return all(done for _, done in input_checklist(plan))


# ---------------------------------------------------------------------------
# 能量代謝
# ---------------------------------------------------------------------------

def bmr_mifflin_st_jeor(sex: str, weight_kg: float, height_cm: float, age: float) -> float:
    """Mifflin-St Jeor：10×體重 + 6.25×身高 − 5×年齡 + 5（女性 −161）。"""
    base = 10 * weight_kg + 6.25 * height_cm - 5 * age
    return base + (5 if sex == "male" else -161)


def bmr_katch_mcardle(lean_mass_kg: float) -> float:
    """Katch-McArdle：370 + 21.6 × 去脂體重（有體脂率時作為參考）。"""
    return 370 + 21.6 * lean_mass_kg


def session_kcal(weight_kg: float, minutes: float, rpe: float) -> float:
    """單次重訓淨消耗：(MET − 1) × 體重 × 時數（扣掉休息代謝，避免與 BMR 重複）。"""
    return (resistance_met(rpe) - 1) * weight_kg * minutes / 60


def muscle_frequency(days: int, split: str) -> float:
    """每肌群每週訓練頻率 = 每週天數 ÷ 分化循環次數。"""
    return days / SPLITS[split]["cycle"]


def session_minutes_needed(total_weekly_sets: int, days: int) -> float:
    """完成課表所需的單次時間：每次組數 × 3 分鐘 + 熱身 10 分鐘。"""
    if days <= 0:
        return 0.0
    return total_weekly_sets / days * MIN_PER_SET + WARMUP_MIN


def training_load(days: int, minutes: float) -> str:
    """依平均每日訓練分鐘決定碳水需求級距。"""
    return "moderate" if days * minutes / DAYS_PER_WEEK >= CARB_LOAD_THRESHOLD_MIN else "light"


# ---------------------------------------------------------------------------
# 檢核結果
# ---------------------------------------------------------------------------

class Status(str, Enum):
    PASS = "✅ 達標"
    WARN = "⚠️ 注意"
    FAIL = "❌ 未達"
    SKIP = "➖ 未填"


@dataclass
class CheckItem:
    name: str
    value: str
    target: str
    status: Status
    note: str


class Verdict(str, Enum):
    EXCELLENT = "excellent"
    GOOD = "good"
    FIX_TRAINING = "fix_training"
    FIX_DIET = "fix_diet"
    FIX_BOTH = "fix_both"


@dataclass
class Result:
    plan: UserPlan
    notes: list[str]
    # 能量
    bmr: float
    bmr_katch: Optional[float]
    lean_mass_kg: Optional[float]
    activity_factor: float
    neat_tdee: float
    training_kcal_week: float
    training_kcal_day: float
    tdee: float
    target_kcal: tuple[float, float]
    intake_kcal: float
    weekly_weight_change_kg: float
    weekly_weight_change_pct: float
    # 訓練
    met: float
    frequency: float
    total_sets: int
    weekly_hours: float
    minutes_needed: float
    # 宏量
    load: str
    protein_range: tuple[float, float]
    carb_range: tuple[float, float]
    protein_g_per_kg: float
    carbs_g_per_kg: float
    fat_share: float
    # 微量
    fiber_target: float
    water_range: tuple[float, float]
    # 檢核
    training_checks: list[CheckItem] = field(default_factory=list)
    diet_checks: list[CheckItem] = field(default_factory=list)
    micro_checks: list[CheckItem] = field(default_factory=list)

    @property
    def target_mid(self) -> float:
        return sum(self.target_kcal) / 2

    @property
    def protein_attainment(self) -> float:
        """蛋白質達標率 = 計畫攝取 ÷ 建議下限。"""
        return _safe_div(self.plan.protein_g, self.protein_range[0] * self.plan.weight_kg)

    @property
    def training_ok(self) -> bool:
        return all(c.status != Status.FAIL for c in self.training_checks)

    @property
    def diet_ok(self) -> bool:
        return all(c.status != Status.FAIL for c in self.diet_checks)

    @property
    def verdict(self) -> Verdict:
        if not self.training_ok and not self.diet_ok:
            return Verdict.FIX_BOTH
        if not self.training_ok:
            return Verdict.FIX_TRAINING
        if not self.diet_ok:
            return Verdict.FIX_DIET
        if any(c.status == Status.WARN for c in self.training_checks + self.diet_checks):
            return Verdict.GOOD
        return Verdict.EXCELLENT


def _safe_div(a: float, b: float, default: float = 0.0) -> float:
    return a / b if b else default


def _worst(statuses: list[Status]) -> Status:
    for s in (Status.FAIL, Status.WARN, Status.PASS):
        if s in statuses:
            return s
    return Status.SKIP


# --- Check ① 訓練計畫效益 ---------------------------------------------------

def check_split(days: int, split: str) -> CheckItem:
    """分化匹配度：每週天數是否足以讓每肌群每週練到 2 次（Schoenfeld 等 2016）。"""
    info = SPLITS[split]
    freq = muscle_frequency(days, split)
    lo, hi = info["days"]
    value = f"{info['label']}／每週 {days} 天 → 每肌群 {freq:.2g} 次/週"
    target = f"每肌群 ≥ {FREQ_OPTIMAL:g} 次/週（此分化建議每週 {lo}–{hi} 天）" if lo != hi \
        else f"每肌群 ≥ {FREQ_OPTIMAL:g} 次/週（此分化建議每週 {lo} 天）"
    if days < info["cycle"]:
        return CheckItem("分化匹配度", value, target, Status.FAIL,
                         f"每週只練 {days} 天，{info['cycle']} 次課表的分化一週輪不完，"
                         "部分肌群整週沒有被訓練到；建議改用全身訓練或二分化。")
    if freq < FREQ_OPTIMAL:
        better = "全身訓練" if days <= 3 else "二分化（上下肢）"
        return CheckItem("分化匹配度", value, target, Status.WARN,
                         f"每肌群每週只有約 {freq:.2g} 次刺激，低於文獻建議的 2 次；"
                         f"每週 {days} 天可考慮改用{better}。")
    if days >= DAYS_PER_WEEK:
        return CheckItem("分化匹配度", value, target, Status.WARN,
                         "頻率足夠，但每週 7 天沒有完整休息日，留意恢復與睡眠。")
    if split == "full_body" and days > SPLITS["full_body"]["days"][1]:
        return CheckItem("分化匹配度", value, target, Status.WARN,
                         f"全身訓練每週 {days} 天，每次都練全身，恢復壓力偏高；可改為二分化。")
    return CheckItem("分化匹配度", value, target, Status.PASS,
                     "每肌群每週至少練到 2 次，符合訓練頻率文獻建議。")


def volume_status(sets: int) -> Status:
    lo, hi = VOLUME_RANGE
    if sets < lo:
        return Status.FAIL
    if sets > hi:
        return Status.WARN
    return Status.PASS


def volume_label(sets: int) -> str:
    lo, hi = VOLUME_RANGE
    if sets == 0:
        return "未安排"
    if sets < lo:
        return "刺激不足"
    if sets > hi:
        return "恢復負擔／垃圾容量風險"
    return "最佳肌肥大區間"


def check_volume(sets: dict[str, int], freq: float) -> CheckItem:
    lo, hi = VOLUME_RANGE
    value = "、".join(f"{MUSCLE_GROUPS[g].split('（')[0]} {n}" for g, n in sets.items())
    target = f"每肌群 {lo}–{hi} 組/週"
    low = [MUSCLE_GROUPS[g] for g, n in sets.items() if n < lo]
    high = [MUSCLE_GROUPS[g] for g, n in sets.items() if n > hi]
    status = _worst([volume_status(n) for n in sets.values()])
    parts = []
    if low:
        parts.append(f"{'、'.join(low)}低於 {lo} 組，刺激不足（Schoenfeld 等 2017）")
    if high:
        parts.append(f"{'、'.join(high)}高於 {hi} 組，恢復負擔重、可能出現垃圾容量")
    per_session = max(sets.values()) / freq if freq > 0 else 0
    if status == Status.PASS and per_session > SESSION_SETS_PER_MUSCLE_MAX:
        status = Status.WARN
        parts.append(f"單次課表同一肌群最多約 {per_session:.0f} 組，超過 {SESSION_SETS_PER_MUSCLE_MAX} 組"
                     "報酬遞減，建議提高頻率分散組數")
    if not parts:
        parts.append(f"所有肌群都落在 {lo}–{hi} 組的最佳肌肥大區間。")
    return CheckItem("有效訓練容量", value, target, status, "；".join(parts))


def check_intensity(rpe: float) -> CheckItem:
    lo, hi = RPE_RANGE
    value = f"RPE {rpe:g}（距力竭約 {max(RPE_MAX - rpe, 0):g} 下）"
    target = f"RPE {lo:g}–{hi:g}（距力竭 1–3 下）"
    if rpe < lo:
        return CheckItem("訓練強度", value, target, Status.WARN,
                         "離力竭太遠，有效刺激偏低；肌肥大建議每組做到剩 1–3 下（Refalo 等 2023）。")
    if rpe > hi:
        return CheckItem("訓練強度", value, target, Status.WARN,
                         "每組都接近力竭，疲勞累積快；建議主項保留 1–2 下、只在最後一組做到力竭。")
    return CheckItem("訓練強度", value, target, Status.PASS, "強度落在肌肥大有效區間。")


def check_session_time(minutes: float, needed: float) -> CheckItem:
    value = f"可用 {minutes:.0f} 分鐘／課表約需 {needed:.0f} 分鐘"
    target = f"每組含休息約 {MIN_PER_SET:g} 分鐘 + 熱身 {WARMUP_MIN:g} 分鐘"
    if minutes < needed * SESSION_TIME_TOLERANCE:
        return CheckItem("單次訓練時間", value, target, Status.WARN,
                         f"時間不夠完成計畫組數，差約 {needed - minutes:.0f} 分鐘；"
                         "可增加訓練天數、改用超級組，或刪減組數。")
    return CheckItem("單次訓練時間", value, target, Status.PASS, "時間足以完成計畫組數。")


# --- Check ② 宏量營養素階梯 -------------------------------------------------

def check_energy(intake: float, target: tuple[float, float], goal: str) -> CheckItem:
    lo, hi = target
    value = f"{intake:,.0f} kcal"
    tgt = f"{lo:,.0f}–{hi:,.0f} kcal（{GOALS[goal]['label']}）"
    if intake < lo:
        gap = lo - intake
        status = Status.WARN if gap <= 100 else Status.FAIL
        return CheckItem("熱量目標", value, tgt, status, f"比目標下限少 {gap:,.0f} kcal。")
    if intake > hi:
        gap = intake - hi
        status = Status.WARN if gap <= 100 else Status.FAIL
        return CheckItem("熱量目標", value, tgt, status, f"比目標上限多 {gap:,.0f} kcal。")
    return CheckItem("熱量目標", value, tgt, Status.PASS, "計畫攝取落在目標熱量區間。")


def check_protein(g: float, weight: float, rng: tuple[float, float], goal: str) -> CheckItem:
    per_kg = _safe_div(g, weight)
    lo, hi = rng
    value = f"{g:.0f} g（{per_kg:.2f} g/kg）"
    target = f"{lo:g}–{hi:g} g/kg（{lo * weight:.0f}–{hi * weight:.0f} g）"
    if per_kg < lo:
        why = "減脂期需拉高蛋白質以保留瘦體組織" if goal == "cut" else "蛋白質不足會限制肌肉合成"
        return CheckItem("第一階：蛋白質底線", value, target, Status.FAIL,
                         f"還差 {lo * weight - g:.0f} g；{why}（ISSN 立場聲明）。")
    if per_kg > hi:
        return CheckItem("第一階：蛋白質底線", value, target, Status.WARN,
                         "高於建議上限，額外效益有限；可把部分熱量挪給碳水支撐訓練。")
    return CheckItem("第一階：蛋白質底線", value, target, Status.PASS, "蛋白質落在 ISSN 建議區間。")


def check_fat(fat_g: float, intake: float) -> CheckItem:
    share = _safe_div(fat_g * KCAL_PER_G["fat"], intake)
    lo, hi = FAT_ENERGY_SHARE
    value = f"{fat_g:.0f} g（占熱量 {share:.0%}）"
    target = f"占總熱量 {lo:.0%}–{hi:.0%}（{lo * intake / 9:.0f}–{hi * intake / 9:.0f} g）"
    if share < lo:
        return CheckItem("第二階：脂肪底線", value, target, Status.FAIL,
                         "脂肪低於 20% 可能影響荷爾蒙分泌與脂溶性維生素吸收（ACSM 2016）。")
    if share > hi:
        return CheckItem("第二階：脂肪底線", value, target, Status.WARN,
                         "脂肪占比偏高，會壓縮碳水，可能影響訓練表現。")
    return CheckItem("第二階：脂肪底線", value, target, Status.PASS, "脂肪占比在 ACSM 建議範圍內。")


def check_carbs(carbs_g: float, weight: float, rng: tuple[float, float], load: str,
                goal: str) -> CheckItem:
    per_kg = _safe_div(carbs_g, weight)
    lo, hi = rng
    value = f"{carbs_g:.0f} g（{per_kg:.2f} g/kg）"
    target = f"{lo:g}–{hi:g} g/kg（{LOAD_LABELS[load]}）"
    if per_kg < lo:
        if goal == "cut":
            return CheckItem("第二階：碳水燃料", value, target, Status.WARN,
                             "減脂期碳水低於 ACSM 建議可接受，但高強度訓練表現可能下降，"
                             "建議把碳水集中在訓練前後。")
        return CheckItem("第二階：碳水燃料", value, target, Status.FAIL,
                         f"還差 {lo * weight - carbs_g:.0f} g，肌肝醣可能不足以支撐無氧訓練表現（ACSM 2016）。")
    if per_kg > hi:
        return CheckItem("第二階：碳水燃料", value, target, Status.WARN,
                         "碳水高於此訓練量的建議上限；若熱量也超標，可先從碳水下調。")
    return CheckItem("第二階：碳水燃料", value, target, Status.PASS, "碳水足以支撐目前訓練量。")


# --- Check ③ 微量元素加分項 -------------------------------------------------

def check_fiber(fiber_g: float, target: float) -> CheckItem:
    tgt = f"每 1,000 kcal 攝取 {FIBER_G_PER_1000KCAL:g} g → {target:.0f} g"
    if fiber_g <= 0:
        return CheckItem("膳食纖維", "未填", tgt, Status.SKIP, "選填；填入後檢核。")
    value = f"{fiber_g:.0f} g"
    if fiber_g < target:
        return CheckItem("膳食纖維", value, tgt, Status.WARN,
                         f"還差 {target - fiber_g:.0f} g；可增加蔬菜、全穀、豆類與水果（IOM DRIs）。")
    return CheckItem("膳食纖維", value, tgt, Status.PASS, "達到 IOM 建議量。")


def check_water(water_ml: float, rng: tuple[float, float]) -> CheckItem:
    lo, hi = rng
    tgt = f"每公斤體重 {WATER_ML_PER_KG[0]:g}–{WATER_ML_PER_KG[1]:g} ml → {lo:,.0f}–{hi:,.0f} ml"
    if water_ml <= 0:
        return CheckItem("飲水量", "未填", tgt, Status.SKIP, "選填；填入後檢核。")
    value = f"{water_ml:,.0f} ml"
    if water_ml < lo:
        return CheckItem("飲水量", value, tgt, Status.WARN,
                         f"還差約 {lo - water_ml:,.0f} ml；訓練日流汗量大時再額外補充。")
    note = "達到基準；訓練日依流汗量額外補充。" if water_ml <= hi else "高於基準，訓練流汗多時合理。"
    return CheckItem("飲水量", value, tgt, Status.PASS, note)


# ---------------------------------------------------------------------------
# 主評估
# ---------------------------------------------------------------------------

def evaluate(plan: UserPlan) -> Result:
    """完整試算。呼叫前請先確認 is_ready(plan)。"""
    if not is_ready(plan):
        raise ValueError("必填欄位未填齊，請先用 is_ready() 檢查。")
    p, notes = normalize_plan(plan)
    w = p.weight_kg

    bmr = bmr_mifflin_st_jeor(p.sex, w, p.height_cm, p.age)
    lbm = w * (1 - p.body_fat_pct / 100) if p.body_fat_pct else None
    bmr_k = bmr_katch_mcardle(lbm) if lbm else None
    factor = ACTIVITY_LEVELS[p.activity]["factor"]
    neat_tdee = bmr * factor
    kcal_week = session_kcal(w, p.session_minutes, p.rpe) * p.training_days
    kcal_day = kcal_week / DAYS_PER_WEEK
    tdee = neat_tdee + kcal_day
    f_lo, f_hi = GOALS[p.goal]["kcal_factor"]
    target = (tdee * f_lo, tdee * f_hi)
    intake = p.intake_kcal
    dw = (intake - tdee) * DAYS_PER_WEEK / KCAL_PER_KG_BODY_MASS

    freq = muscle_frequency(p.training_days, p.split)
    total_sets = sum(p.sets.values())
    needed = session_minutes_needed(total_sets, p.training_days)
    load = training_load(p.training_days, p.session_minutes)
    protein_rng = PROTEIN_G_PER_KG[p.goal]
    carb_rng = CARB_G_PER_KG[load]
    fiber_target = intake / 1000 * FIBER_G_PER_1000KCAL
    water_rng = (w * WATER_ML_PER_KG[0], w * WATER_ML_PER_KG[1])

    r = Result(
        plan=p, notes=notes,
        bmr=bmr, bmr_katch=bmr_k, lean_mass_kg=lbm, activity_factor=factor, neat_tdee=neat_tdee,
        training_kcal_week=kcal_week, training_kcal_day=kcal_day, tdee=tdee,
        target_kcal=target, intake_kcal=intake,
        weekly_weight_change_kg=dw, weekly_weight_change_pct=_safe_div(dw, w) * 100,
        met=resistance_met(p.rpe), frequency=freq, total_sets=total_sets,
        weekly_hours=p.training_days * p.session_minutes / 60, minutes_needed=needed,
        load=load, protein_range=protein_rng, carb_range=carb_rng,
        protein_g_per_kg=_safe_div(p.protein_g, w), carbs_g_per_kg=_safe_div(p.carbs_g, w),
        fat_share=_safe_div(p.fat_g * KCAL_PER_G["fat"], intake),
        fiber_target=fiber_target, water_range=water_rng,
    )
    r.training_checks = [
        check_split(p.training_days, p.split),
        check_volume(p.sets, freq),
        check_intensity(p.rpe),
        check_session_time(p.session_minutes, needed),
    ]
    r.diet_checks = [
        check_energy(intake, target, p.goal),
        check_protein(p.protein_g, w, protein_rng, p.goal),
        check_fat(p.fat_g, intake),
        check_carbs(p.carbs_g, w, carb_rng, load, p.goal),
    ]
    r.micro_checks = [check_fiber(p.fiber_g, fiber_target), check_water(p.water_ml, water_rng)]
    return r


# ---------------------------------------------------------------------------
# 輸出文字
# ---------------------------------------------------------------------------

def _gap_names(checks: list[CheckItem]) -> str:
    return "、".join(c.name.split("：")[-1] for c in checks if c.status == Status.FAIL)


def verdict_headline(r: Result) -> str:
    v = r.verdict
    if v == Verdict.EXCELLENT:
        return "計畫配置優良（訓練與宏量雙達標）"
    if v == Verdict.GOOD:
        n = sum(c.status == Status.WARN for c in r.training_checks + r.diet_checks)
        return f"計畫大致可行（訓練與宏量皆過關，有 {n} 項可微調）"
    if v == Verdict.FIX_TRAINING:
        return f"飲食過關，訓練計畫需調整：{_gap_names(r.training_checks)}"
    if v == Verdict.FIX_DIET:
        return f"訓練過關，飲食配置需調整：{_gap_names(r.diet_checks)}"
    return (f"訓練與飲食皆有缺口：訓練（{_gap_names(r.training_checks)}）；"
            f"飲食（{_gap_names(r.diet_checks)}）")


def check_rows(checks: list[CheckItem]) -> list[dict]:
    return [{"項目": c.name, "計畫值": c.value, "建議區間": c.target, "狀態": c.status.value,
             "說明": c.note} for c in checks]


def warnings(r: Result) -> list[str]:
    """輸入防呆與安全提醒。"""
    out = list(r.notes)
    p = r.plan
    if r.intake_kcal < r.bmr:
        out.append(f"計畫攝取 {r.intake_kcal:,.0f} kcal 低於基礎代謝 {r.bmr:,.0f} kcal，"
                   "長期可能影響代謝與恢復，建議在專業人員指導下進行。")
    bmi = p.weight_kg / (p.height_cm / 100) ** 2
    if p.goal == "cut" and bmi < 18.5:
        out.append(f"BMI {bmi:.1f} 已低於 18.5，不建議再進行減脂。")
    if p.age < 18:
        out.append("未成年者的熱量與營養需求不同，本系統的成人公式僅供參考。")
    return out


def key_points(r: Result) -> list[str]:
    p = r.plan
    lo, hi = r.target_kcal
    pts = [
        f"TDEE 約 {r.tdee:,.0f} kcal（BMR {r.bmr:,.0f} × 活動係數 {r.activity_factor:.2f} "
        f"+ 重訓每日 {r.training_kcal_day:,.0f}）；{GOALS[p.goal]['label']}目標 {lo:,.0f}–{hi:,.0f} kcal，"
        f"計畫攝取 {r.intake_kcal:,.0f} kcal，預估每週體重 {r.weekly_weight_change_kg:+.2f} kg"
        f"（{r.weekly_weight_change_pct:+.2f}%）。",
        f"{SPLITS[p.split]['label']}每週 {p.training_days} 天，每肌群每週約 {r.frequency:.2g} 次、"
        f"共 {r.total_sets} 組／{r.weekly_hours:.1f} 小時。",
        f"宏量階梯：蛋白質 {r.protein_g_per_kg:.2f} g/kg、脂肪占 {r.fat_share:.0%}、"
        f"碳水 {r.carbs_g_per_kg:.2f} g/kg。",
    ]
    micro_filled = [c for c in r.micro_checks if c.status != Status.SKIP]
    if not micro_filled:
        pts.append("微量元素（纖維、飲水）未填；宏量過關後可再補上做進階檢核。")
    elif not r.diet_ok:
        pts.append("宏量尚未過關，微量元素檢核僅供參考，請先補齊宏量。")
    return pts


def weight_rate_note(r: Result) -> str:
    lo, hi = WEIGHT_RATE_PCT[r.plan.goal]
    pct = r.weekly_weight_change_pct
    ok = lo <= pct <= hi
    return (f"建議速率 {lo:+.2f}% ~ {hi:+.2f}%/週"
            + ("（符合）" if ok else "（偏離建議速率）"))


def macro_chart_rows(r: Result) -> list[dict]:
    """宏量營養素熱量占比與文獻建議區間（換算成占計畫熱量的 %）。"""
    p, intake, w = r.plan, r.intake_kcal, r.plan.weight_kg
    rows = []
    for name, grams, kcal_g, rng in (
        ("蛋白質", p.protein_g, 4, tuple(x * w * 4 / intake for x in r.protein_range)),
        ("碳水化合物", p.carbs_g, 4, tuple(x * w * 4 / intake for x in r.carb_range)),
        ("脂肪", p.fat_g, 9, FAT_ENERGY_SHARE),
    ):
        share = grams * kcal_g / intake
        rows.append({"營養素": name, "公克": grams, "熱量(kcal)": grams * kcal_g,
                     "實際占比(%)": round(share * 100, 1),
                     "建議下限(%)": round(rng[0] * 100, 1), "建議上限(%)": round(rng[1] * 100, 1),
                     "判定": "區間內" if rng[0] - 1e-9 <= share <= rng[1] + 1e-9
                     else ("低於建議" if share < rng[0] else "高於建議")})
    return rows


def volume_chart_rows(r: Result) -> list[dict]:
    return [{"肌群": MUSCLE_GROUPS[g].split("（")[0], "每週組數": n, "判定": volume_label(n)}
            for g, n in r.plan.sets.items()]


# ---------------------------------------------------------------------------
# 計算依據
# ---------------------------------------------------------------------------

def split_frequency_table(days: int) -> list[dict]:
    """在目前每週天數下，各分化模式的每肌群頻率與判定。"""
    rows = []
    for key, info in SPLITS.items():
        c = check_split(days, key) if days > 0 else None
        lo, hi = info["days"]
        rows.append({"分化模式": info["label"], "一個循環課表數": info["cycle"],
                     "建議每週天數": f"{lo}" if lo == hi else f"{lo}–{hi}",
                     f"每週 {days} 天的每肌群頻率": f"{muscle_frequency(days, key):.2g} 次/週",
                     "判定": c.status.value if c else "—"})
    return rows


def volume_sensitivity(r: Result, levels: Optional[list[int]] = None) -> list[dict]:
    """假設五大肌群都採同樣組數，比較每週組數對容量判定與單次時間的影響。"""
    p = r.plan
    levels = levels or list(range(4, 31, 2))
    rows = []
    for s in levels:
        total = s * len(MUSCLE_GROUPS)
        need = session_minutes_needed(total, p.training_days)
        per_session = s / r.frequency if r.frequency > 0 else 0
        rows.append({"每肌群每週組數": s, "每週總組數": total,
                     "每肌群單次組數": round(per_session, 1),
                     "單次課表需時(分)": round(need),
                     "時間夠不夠": "夠" if p.session_minutes >= need * SESSION_TIME_TOLERANCE else "不夠",
                     "容量判定": volume_label(s)})
    return rows


def current_volume_row_index(r: Result, rows: list[dict]) -> Optional[int]:
    """找出最接近目前平均每肌群組數的列（敏感度表反白用）。"""
    if not rows:
        return None
    avg = r.total_sets / len(MUSCLE_GROUPS)
    return min(range(len(rows)), key=lambda i: abs(rows[i]["每肌群每週組數"] - avg))


def calculation_details(r: Result) -> str:
    p = r.plan
    sex_adj = "+ 5" if p.sex == "male" else "− 161"
    lo, hi = r.target_kcal
    f_lo, f_hi = GOALS[p.goal]["kcal_factor"]
    lines = [
        "**1. 基礎代謝 BMR（Mifflin-St Jeor）**",
        f"- 10 × {p.weight_kg:g} + 6.25 × {p.height_cm:g} − 5 × {p.age:g} {sex_adj} = "
        f"**{r.bmr:,.0f} kcal**",
    ]
    if r.bmr_katch:
        lines.append(f"- 參考：體脂 {p.body_fat_pct:g}% → 去脂體重 {r.lean_mass_kg:.1f} kg，"
                     f"Katch-McArdle = 370 + 21.6 × {r.lean_mass_kg:.1f} = {r.bmr_katch:,.0f} kcal"
                     "（僅供對照，不參與計算）")
    lines += [
        "",
        "**2. 每日總消耗 TDEE**",
        f"- 日常活動（NEAT）：BMR × {r.activity_factor:.2f}（{ACTIVITY_LEVELS[p.activity]['label']}）"
        f" = {r.neat_tdee:,.0f} kcal",
        f"- 重訓消耗：(MET {r.met:g} − 1) × {p.weight_kg:g} kg × {p.session_minutes:g}/60 h × "
        f"{p.training_days} 天 = {r.training_kcal_week:,.0f} kcal/週 → 每日 {r.training_kcal_day:,.0f} kcal",
        f"- TDEE = {r.neat_tdee:,.0f} + {r.training_kcal_day:,.0f} = **{r.tdee:,.0f} kcal**",
        "",
        "**3. 目標熱量**",
        f"- {GOALS[p.goal]['label']}：TDEE × {f_lo:g}–{f_hi:g} = **{lo:,.0f}–{hi:,.0f} kcal**",
        f"- 計畫攝取 = 蛋白質 {p.protein_g:g}×4 + 碳水 {p.carbs_g:g}×4 + 脂肪 {p.fat_g:g}×9 = "
        f"**{r.intake_kcal:,.0f} kcal**",
        f"- 預估週體重變化 = ({r.intake_kcal:,.0f} − {r.tdee:,.0f}) × 7 ÷ {KCAL_PER_KG_BODY_MASS:,} = "
        f"**{r.weekly_weight_change_kg:+.2f} kg/週**（{r.weekly_weight_change_pct:+.2f}% 體重；"
        f"{weight_rate_note(r)}）",
        "",
        "**4. 宏量營養素階梯（先保宏量、再看微量）**",
        f"- 第一階 蛋白質：{r.protein_range[0]:g}–{r.protein_range[1]:g} g/kg × {p.weight_kg:g} kg = "
        f"{r.protein_range[0] * p.weight_kg:.0f}–{r.protein_range[1] * p.weight_kg:.0f} g；"
        f"計畫 {p.protein_g:g} g（{r.protein_g_per_kg:.2f} g/kg，達標率 {r.protein_attainment:.0%}）",
        f"- 第二階 脂肪：{p.fat_g:g} × 9 ÷ {r.intake_kcal:,.0f} = {r.fat_share:.1%}（建議 20%–35%）",
        f"- 第二階 碳水：{LOAD_LABELS[r.load]}（每週 {p.training_days} × {p.session_minutes:g} 分 ÷ 7 = "
        f"{p.training_days * p.session_minutes / 7:.0f} 分/日）→ {r.carb_range[0]:g}–{r.carb_range[1]:g} g/kg"
        f" = {r.carb_range[0] * p.weight_kg:.0f}–{r.carb_range[1] * p.weight_kg:.0f} g；"
        f"計畫 {p.carbs_g:g} g（{r.carbs_g_per_kg:.2f} g/kg）",
        "",
        "**5. 訓練結構**",
        f"- 每肌群頻率 = {p.training_days} 天 ÷ {SPLITS[p.split]['cycle']}（{SPLITS[p.split]['label']}）"
        f" = {r.frequency:.2g} 次/週",
        f"- 每週總組數 = {' + '.join(str(n) for n in p.sets.values())} = {r.total_sets} 組；"
        f"單次課表需時 = {r.total_sets} ÷ {p.training_days} × {MIN_PER_SET:g} + {WARMUP_MIN:g} = "
        f"{r.minutes_needed:.0f} 分鐘",
    ]
    return "\n".join(lines)


def micro_details(r: Result) -> str:
    p = r.plan
    return "\n".join([
        f"- **膳食纖維**：IOM DRIs（2005）以每 1,000 kcal 攝取 {FIBER_G_PER_1000KCAL:g} g 估算。"
        f"{r.intake_kcal:,.0f} ÷ 1,000 × {FIBER_G_PER_1000KCAL:g} = **{r.fiber_target:.0f} g**"
        f"（目前 {'未填' if not p.fiber_g else f'{p.fiber_g:g} g'}）。",
        f"- **飲水量**：一般成人常用每公斤體重 {WATER_ML_PER_KG[0]:g}–{WATER_ML_PER_KG[1]:g} ml 估算"
        f"（IOM 2004 水分 DRIs 的總水量建議含食物水分）。{p.weight_kg:g} kg → "
        f"**{r.water_range[0]:,.0f}–{r.water_range[1]:,.0f} ml**"
        f"（目前 {'未填' if not p.water_ml else f'{p.water_ml:,.0f} ml'}）。訓練日依流汗量額外補充，"
        "可用訓練前後體重差估算（每減少 1 kg 約補 1.25–1.5 L）。",
        "- 微量元素屬於「加分項」：只在宏量營養素過關後才有意義，不影響綜合決策橫幅。",
    ])


VERDICT_RULES_MD = (
    "Check ① 或 Check ② 任一項出現「❌ 未達」即視為該面向有缺口：兩者皆有缺口為「訓練與飲食皆有缺口」，"
    "只有一邊有缺口則指出需調整的面向與項目；兩者皆無「❌」但有「⚠️ 注意」為「計畫大致可行」；"
    "全部「✅ 達標」為「計畫配置優良（訓練與宏量雙達標）」。"
    "Check ③（纖維、飲水）為選填加分項，不影響結論。"
    "熱量差距在 100 kcal 以內、減脂期碳水略低、蛋白質高於上限等情況列為「⚠️ 注意」而非「❌ 未達」。"
)

ASSUMPTIONS_MD = f"""
**系統假設**

- NEAT 活動係數（不含重訓）：久坐 1.20、輕度 1.30、中度 1.40、高度 1.50。以 1.2（含食物熱效應）為基底，
  每級 +0.1；重訓消耗另依 MET 估算，避免與傳統含運動的活動係數重複計入。
- 重訓 MET 依 RPE 分級：≤ 6.5 → 3.5、6.5–8.5 → 5.0、> 8.5 → 6.0；消耗以淨 MET（MET − 1）計，扣除休息代謝。
- 單次課表時間：每組含組間休息約 {MIN_PER_SET:g} 分鐘，熱身 {WARMUP_MIN:g} 分鐘；可用時間 ≥ 需求 × 90% 視為足夠。
- 單次課表同一肌群超過 {SESSION_SETS_PER_MUSCLE_MAX} 組視為報酬遞減（實務常見建議，非單一研究的硬性門檻）。
- 碳水級距：平均每日訓練 ≥ {CARB_LOAD_THRESHOLD_MIN:g} 分鐘採 5–7 g/kg，其餘採 3–5 g/kg。
- 體重變化以 1 kg ≈ {KCAL_PER_KG_BODY_MASS:,} kcal 估算，為靜態近似；實際會因代謝適應、水分與肝醣變動而不同。
- 蛋白質以「總體重」計算；體脂率偏高者（男 > 25%、女 > 32%）可改以目標體重或去脂體重估算。

**文獻來源**

1. Mifflin MD, St Jeor ST, et al. (1990). A new predictive equation for resting energy expenditure in healthy individuals. *Am J Clin Nutr*, 51(2), 241–247.
2. Herrmann SD, et al. (2024). 2024 Adult Compendium of Physical Activities. *J Sport Health Sci*, 13(1), 6–12.
3. Schoenfeld BJ, Ogborn D, Krieger JW (2016). Effects of resistance training frequency on measures of muscle hypertrophy: a systematic review and meta-analysis. *Sports Med*, 46(11), 1689–1697.
4. Schoenfeld BJ, Grgic J, Krieger J (2019). How many times per week should a muscle be trained to maximize muscle hypertrophy? *J Sports Sci*, 37(11), 1286–1295.
5. Schoenfeld BJ, Ogborn D, Krieger JW (2017). Dose-response relationship between weekly resistance training volume and increases in muscle mass. *J Sports Sci*, 35(11), 1073–1082.
6. Baz-Valle E, et al. (2022). A systematic review of the effects of different resistance training volumes on muscle hypertrophy. *J Hum Kinet*, 81, 199–210.
7. Refalo MC, et al. (2023). Influence of resistance training proximity-to-failure on skeletal muscle hypertrophy: a systematic review with meta-analysis. *Sports Med*, 53(3), 649–665.
8. Jäger R, et al. (2017). International Society of Sports Nutrition position stand: protein and exercise. *J Int Soc Sports Nutr*, 14, 20.
9. Aragon AA, et al. (2017). International Society of Sports Nutrition position stand: diets and body composition. *J Int Soc Sports Nutr*, 14, 16.
10. Morton RW, et al. (2018). A systematic review, meta-analysis and meta-regression of the effect of protein supplementation on resistance training-induced gains in muscle mass and strength. *Br J Sports Med*, 52(6), 376–384.
11. Thomas DT, Erdman KA, Burke LM (2016). ACSM / AND / DC Joint Position Statement: Nutrition and Athletic Performance. *Med Sci Sports Exerc*, 48(3), 543–568.
12. Helms ER, Aragon AA, Fitschen PJ (2014). Evidence-based recommendations for natural bodybuilding contest preparation: nutrition and supplementation. *J Int Soc Sports Nutr*, 11, 20.
13. Iraki J, et al. (2019). Nutrition recommendations for bodybuilders in the off-season: a narrative review. *Sports*, 7(7), 154.
14. Institute of Medicine (2005). *Dietary Reference Intakes for Energy, Carbohydrate, Fiber, Fat, Fatty Acids, Cholesterol, Protein, and Amino Acids*. National Academies Press.
15. Institute of Medicine (2004). *Dietary Reference Intakes for Water, Potassium, Sodium, Chloride, and Sulfate*. National Academies Press.
"""

"""個人健身訓練與飲食計畫評估系統｜Streamlit 介面。

只負責收輸入與渲染，所有計算都呼叫 engine.py。
執行：streamlit run app.py
"""
import importlib

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import engine as E

# Streamlit 更新程式時只重跑 app.py，可能沿用記憶體裡舊版的 engine；每次執行都重新載入
importlib.reload(E)

st.set_page_config(page_title="個人健身訓練與飲食計畫評估", layout="wide")
# 深黑極簡數據風：底色與文字色在 .streamlit/config.toml，補充樣式在 theme.css
st.html(f"<style>{Path(__file__).with_name('theme.css').read_text(encoding='utf-8')}</style>")

SEX_OPTIONS = {"未填": None, "男": "male", "女": "female"}
SEX_LABEL = {v: k for k, v in SEX_OPTIONS.items()}
OPTIONAL_FLOAT_KEYS = ("age", "height_cm", "weight_kg", "body_fat_pct", "rpe")  # 可留空（None）
CHOICE_KEYS = ("goal", "activity", "split")  # 下拉選單，未選為 None
INT_KEYS = ("training_days", *E.SET_FIELDS)
FLOAT_KEYS = ("session_minutes", "protein_g", "carbs_g", "fat_g", "fiber_g", "water_ml")
CASE_OPTIONS = list(E.CASES)  # 「自行輸入（清空）」排第一，開啟時預設

# 側欄數字欄位的顯示格式（只影響顯示，不影響計算）
FMT_INT = "%.0f"
FMT_1 = "%.1f"

COLOR_ACTUAL = "#38BDF8"  # 計畫值：亮青
COLOR_RANGE = "#64748B"  # 文獻建議區間：灰藍
COLOR_WARN = "#F87171"  # 超出區間：紅（深底上看得清楚）
HIGHLIGHT_ROW = "background-color: #0C4A6E; color: #F9FAFB; font-weight: 600"  # 目前組數：深青底白字


# ---------------------------------------------------------------------------
# 欄位值與案例載入
# ---------------------------------------------------------------------------
def ui_values(plan: E.UserPlan) -> dict:
    """把 UserPlan 轉成畫面欄位（session_state）的值。"""
    state = {"sex": SEX_LABEL.get(plan.sex, "未填")}
    for k in OPTIONAL_FLOAT_KEYS:
        v = getattr(plan, k)
        state[k] = None if v is None else float(v)
    for k in CHOICE_KEYS:
        state[k] = getattr(plan, k)
    for k in INT_KEYS:
        state[k] = int(getattr(plan, k))
    for k in FLOAT_KEYS:
        state[k] = float(getattr(plan, k))
    return state


def apply_case():
    """依「範例」選單重設所有欄位：選作者範例時載入，選自行輸入時清空。"""
    st.session_state.update(ui_values(E.CASES[st.session_state.case]))


if "case" not in st.session_state:  # 第一次開啟：預設「自行輸入（清空）」
    st.session_state.case = CASE_OPTIONS[0]
    apply_case()
for _k, _v in ui_values(E.CASES[E.CUSTOM_CASE]).items():
    st.session_state.setdefault(_k, _v)


FEEDBACK_URL = "https://forms.gle/6ZztwHHDLfdjYsfz5"  # 三個工具共用的「工具使用回饋與許願池」Google 表單
FEEDBACK_LABEL = "意見回饋與功能許願"


def footer():
    """頁尾：作者、GitHub、文獻來源、更新日期、免責聲明。"""
    st.divider()
    st.link_button(FEEDBACK_LABEL, FEEDBACK_URL)
    st.caption("想要新功能、發現算錯，或願意匿名分享實際數字，都可以填。回饋僅供工具優化與統計研究使用。")
    st.divider()
    st.caption(f"作者：{E.AUTHOR}｜GitHub：[{E.GITHUB_URL.removeprefix('https://')}]({E.GITHUB_URL})"
               f"｜文獻基準：{E.SOURCES_SHORT}｜資料更新：{E.DATA_UPDATED}")
    st.caption(E.DISCLAIMER)


# ---------------------------------------------------------------------------
# 輸入（側欄）
# ---------------------------------------------------------------------------
ss = st.session_state
with st.sidebar:
    st.selectbox("範例", CASE_OPTIONS, key="case", on_change=apply_case,
                 help=f"作者範例：{E.AUTHOR_CASE_DESC}。選「自行輸入（清空）」會清空所有欄位；"
                      "載入後仍可修改任何欄位。")
    st.header("健身與飲食計畫")

    with st.expander("A. 生理基準與體態目標", expanded=False):
        st.radio("性別", list(SEX_OPTIONS), key="sex", horizontal=True)
        c1, c2 = st.columns(2)
        c1.number_input("年齡", 0.0, 120.0, step=1.0, format=FMT_INT, key="age", placeholder="30")
        c2.number_input("身高 cm", 0.0, 250.0, step=1.0, format=FMT_INT, key="height_cm",
                        placeholder="172")
        c1, c2 = st.columns(2)
        c1.number_input("體重 kg", 0.0, 300.0, step=0.5, format=FMT_1, key="weight_kg",
                        placeholder="70")
        c2.number_input("體脂率 %（選填）", 0.0, 70.0, step=0.5, format=FMT_1, key="body_fat_pct",
                        placeholder="18", help="選填。填入後會另外列出 Katch-McArdle 公式的 BMR 作為對照。")
        st.selectbox("體態目標", list(E.GOALS), key="goal", format_func=lambda k: E.GOALS[k]["label"],
                     placeholder="請選擇",
                     help="增肌：TDEE +10%～15%；減脂：TDEE −15%～20%；體態重組／維持：TDEE ±5%。")
        st.selectbox("日常活動水平（NEAT，不含重訓）", list(E.ACTIVITY_LEVELS), key="activity",
                     format_func=lambda k: E.ACTIVITY_LEVELS[k]["label"], placeholder="請選擇",
                     help="只算上班、通勤、走路等日常活動；重訓消耗在 B 區另外計算，避免重複。")

    with st.expander("B. 訓練計畫設定（FITT 與分化結構）", expanded=False):
        c1, c2 = st.columns(2)
        c1.number_input("每週訓練天數", 0, 7, step=1, key="training_days", help="1～7 天。")
        c2.number_input("單次訓練時間（分鐘）", 0.0, 300.0, step=5.0, format=FMT_INT,
                        key="session_minutes", help="含熱身，不含通勤。")
        st.number_input("訓練強度 RPE（6～10）", E.RPE_MIN, E.RPE_MAX, step=0.5, format=FMT_1, key="rpe",
                        placeholder="8",
                        help="RPE 10 = 力竭；9 = 還能再做 1 下；8 = 還能做 2 下；7 = 還能做 3 下；6 = 還能做 4 下以上。")
        st.selectbox("訓練分化模式", list(E.SPLITS), key="split",
                     format_func=lambda k: E.SPLITS[k]["label"], placeholder="請選擇",
                     help="全身：每次練全身；二分化：上肢／下肢輪替；三分化：推／拉／腿；四分化：一次只練 1～2 個部位。")
        st.markdown("**每週各肌群有效訓練組數**")
        st.caption("只算接近力竭（RPE ≥ 7）的正式組，不含熱身組。文獻建議每肌群 10～20 組/週。")
        cols = st.columns(2)
        for i, (g, name) in enumerate(E.MUSCLE_GROUPS.items()):
            cols[i % 2].number_input(name, 0, E.MAX_SETS_PER_GROUP, step=1, key=f"sets_{g}")
        st.caption(f"每週總組數：**{sum(ss[f] for f in E.SET_FIELDS)}** 組")

    with st.expander("C. 飲食計畫設定（先保宏量、再看微量）", expanded=False):
        st.markdown("**每日三大宏量營養素（g）**")
        c1, c2, c3 = st.columns(3)
        c1.number_input("蛋白質", 0.0, 1_000.0, step=5.0, format=FMT_INT, key="protein_g")
        c2.number_input("碳水", 0.0, 2_000.0, step=5.0, format=FMT_INT, key="carbs_g")
        c3.number_input("脂肪", 0.0, 1_000.0, step=5.0, format=FMT_INT, key="fat_g")
        st.caption(f"總攝取熱量（自動換算）：**{E.macro_kcal(ss.protein_g, ss.carbs_g, ss.fat_g):,.0f} kcal**"
                   "　= 蛋白質×4 + 碳水×4 + 脂肪×9")
        st.markdown("**微量元素與基礎指標（選填）**")
        st.caption("宏量營養素達標後的進階檢核，留 0 代表未填。")
        c1, c2 = st.columns(2)
        c1.number_input("每日膳食纖維（g）", 0.0, 200.0, step=1.0, format=FMT_INT, key="fiber_g")
        c2.number_input("每日飲水量（ml）", 0.0, 10_000.0, step=100.0, format=FMT_INT, key="water_ml")

    with st.expander("D. 範例與進階參數", expanded=False):
        st.markdown(f"**{E.AUTHOR_CASE}**：{E.AUTHOR_CASE_DESC}。")
        st.caption("在側欄最上方的「範例」選單切換即可一鍵載入；載入後可再修改任何欄位。")
        st.markdown(
            f"- 每組含休息約 {E.MIN_PER_SET:g} 分鐘、熱身 {E.WARMUP_MIN:g} 分鐘（單次時間檢核）\n"
            f"- 肌肥大有效組數區間：{E.VOLUME_RANGE[0]}～{E.VOLUME_RANGE[1]} 組/肌群/週\n"
            f"- 碳水級距門檻：平均每日訓練 {E.CARB_LOAD_THRESHOLD_MIN:g} 分鐘\n"
            f"- 體重換算：1 kg ≈ {E.KCAL_PER_KG_BODY_MASS:,} kcal")

plan = E.UserPlan(
    sex=SEX_OPTIONS[ss.sex], age=ss.age, height_cm=ss.height_cm, weight_kg=ss.weight_kg,
    body_fat_pct=ss.body_fat_pct, goal=ss.goal, activity=ss.activity,
    training_days=ss.training_days, session_minutes=ss.session_minutes, rpe=ss.rpe, split=ss.split,
    protein_g=ss.protein_g, carbs_g=ss.carbs_g, fat_g=ss.fat_g,
    fiber_g=ss.fiber_g, water_ml=ss.water_ml,
    **{f: ss[f] for f in E.SET_FIELDS},
)

# ---------------------------------------------------------------------------
# 輸出
# ---------------------------------------------------------------------------
st.title("個人健身訓練與飲食計畫評估系統")
st.caption("把公開運動科學與營養文獻的公式自動化：檢核你的分化、訓練組數，以及「先保宏量、再看微量」的飲食階梯。")
st.caption("在左側欄輸入你的訓練與飲食計畫或切換範例（手機請點左上角 »）。")

if not E.is_ready(plan):
    todo = E.input_checklist(plan)
    st.info(f"**請在左側欄填寫以下 {len(todo)} 大項目**\n"
            + "\n".join(f"- {'✓' if done else '☐'} {item}" for item, done in todo)
            + "\n\n點開側欄各區塊即可手動輸入；體脂率、膳食纖維與飲水量為選填。"
              f"不知道怎麼填？可以先在左上角「範例」選單切換至「{E.AUTHOR_CASE}」查看完整試算，"
              "再把數字改成自己的。欄位旁的問號有說明。")
    footer()
    st.stop()

r = E.evaluate(plan)
p = r.plan

# ===========================================================================
# 重點摘要
# ===========================================================================
st.header("重點摘要")
show = {
    E.Verdict.EXCELLENT: st.success,
    E.Verdict.GOOD: st.info,
    E.Verdict.FIX_TRAINING: st.warning,
    E.Verdict.FIX_DIET: st.warning,
    E.Verdict.FIX_BOTH: st.error,
}[r.verdict]
show(f"**{E.verdict_headline(r)}**")

for w in E.warnings(r):
    st.warning(w)

st.markdown("\n".join(f"{i}. {s}" for i, s in enumerate(E.key_points(r), start=1)))

# 2×2 排列：側欄展開時主畫面在 800–1024px 寬只剩約 500–720px，四欄並排每張卡僅約 100–126px，
# 標籤、數值與 delta 都會被截斷；兩欄可讓每張卡寬度加倍
k1, k2 = st.columns(2)
k3, k4 = st.columns(2)
lo, hi = r.target_kcal
k1.metric("計畫攝取 vs 目標熱量", f"{r.intake_kcal:,.0f} kcal",
          f"{r.intake_kcal - r.target_mid:+,.0f} vs 目標中點 {r.target_mid:,.0f}", delta_color="off",
          help=f"目標區間 {lo:,.0f}–{hi:,.0f} kcal（TDEE {r.tdee:,.0f} kcal）")
k2.metric("蛋白質達標率", f"{r.protein_attainment:.0%}",
          f"{r.protein_g_per_kg:.2f} g/kg（建議 {r.protein_range[0]:g}–{r.protein_range[1]:g}）",
          delta_color="off", help="計畫蛋白質 ÷ 建議下限 × 100%")
k3.metric("每週訓練總組數", f"{r.total_sets} 組", f"{r.weekly_hours:.1f} 小時/週", delta_color="off",
          help=f"每週 {p.training_days} 天 × {p.session_minutes:.0f} 分鐘")
k4.metric("預估週體重變化", f"{r.weekly_weight_change_kg:+.2f} kg",
          f"{r.weekly_weight_change_pct:+.2f}% 體重/週", delta_color="off",
          help=E.weight_rate_note(r) + "；以 1 kg ≈ 7,700 kcal 靜態估算")

st.subheader("① 訓練計畫效益檢核")
st.dataframe(pd.DataFrame(E.check_rows(r.training_checks)), hide_index=True, width="stretch")
st.subheader("② 飲食宏量營養素階梯檢核")
st.dataframe(pd.DataFrame(E.check_rows(r.diet_checks)), hide_index=True, width="stretch")
st.subheader("③ 微量元素加分項（選填）")
if not r.diet_ok:
    st.caption("宏量營養素尚未過關，以下僅供參考。")
st.dataframe(pd.DataFrame(E.check_rows(r.micro_checks)), hide_index=True, width="stretch")
with st.expander("結論規則"):
    st.markdown(E.VERDICT_RULES_MD)

# ===========================================================================
# 圖表分析
# ===========================================================================
st.header("圖表分析")
st.subheader("宏量營養素熱量占比 vs 文獻建議區間")
mdf = pd.DataFrame(E.macro_chart_rows(r))
y = alt.Y("營養素:N", title=None, sort=list(mdf["營養素"]),
          axis=alt.Axis(labelOverlap=False, labelFontSize=13))
range_bar = alt.Chart(mdf).mark_bar(size=22, color=COLOR_RANGE).encode(
    y=y, x=alt.X("建議下限(%):Q", title="占計畫總熱量（%）", scale=alt.Scale(domain=[0, 100])),
    x2="建議上限(%):Q", tooltip=["營養素", "建議下限(%)", "建議上限(%)"])
actual = alt.Chart(mdf).mark_point(size=220, filled=True, shape="diamond").encode(
    y=y, x="實際占比(%):Q",
    color=alt.Color("判定:N", scale=alt.Scale(domain=["區間內", "低於建議", "高於建議"],
                                              range=[COLOR_ACTUAL, COLOR_WARN, COLOR_WARN]),
                    legend=alt.Legend(title="計畫值", orient="bottom")),
    tooltip=["營養素", "公克", "熱量(kcal)", "實際占比(%)", "判定"])
st.altair_chart(alt.layer(range_bar, actual).properties(height=220), width="stretch")
st.caption("灰藍色長條為文獻建議區間（蛋白質、碳水由 g/kg 換算成占目前計畫熱量的比例；脂肪為 20–35%），"
           "菱形為你的計畫值。")

st.subheader("各肌群每週有效組數 vs 10–20 組肌肥大區間")
vdf = pd.DataFrame(E.volume_chart_rows(r))
y_max = max(int(vdf["每週組數"].max()) + 4, E.VOLUME_RANGE[1] + 6)
band = alt.Chart(pd.DataFrame({"lo": [E.VOLUME_RANGE[0]], "hi": [E.VOLUME_RANGE[1]]})).mark_rect(
    color=COLOR_RANGE, opacity=0.3).encode(y=alt.Y("lo:Q", scale=alt.Scale(domain=[0, y_max])), y2="hi:Q")
bars = alt.Chart(vdf).mark_bar(size=36).encode(
    x=alt.X("肌群:N", sort=None, title=None, axis=alt.Axis(labelAngle=0, labelFontSize=13)),
    y=alt.Y("每週組數:Q", title="每週有效組數", scale=alt.Scale(domain=[0, y_max])),
    color=alt.Color("判定:N", scale=alt.Scale(
        domain=["最佳肌肥大區間", "刺激不足", "恢復負擔／垃圾容量風險", "未安排"],
        range=[COLOR_ACTUAL, "#FBBF24", COLOR_WARN, "#6B7280"]),
        legend=alt.Legend(title="判定", orient="bottom")),
    tooltip=["肌群", "每週組數", "判定"])
st.altair_chart(alt.layer(band, bars).properties(height=260), width="stretch")
st.caption("灰藍色色帶為 10–20 組的最佳肌肥大區間（Schoenfeld 等 2017；Baz-Valle 等 2022）。")

# ===========================================================================
# 計算依據
# ===========================================================================
st.divider()
st.header("計算依據")
st.caption("每一塊回答一個問題，點開想看的部分。")

with st.expander("我選的分化模式和每週天數搭得起來嗎？（訓練分化與頻率文獻依據）", expanded=False):
    st.markdown(
        "Schoenfeld 等（2016）統合分析指出，每個肌群**每週訓練 2 次**的肌肥大效果優於 1 次；"
        "Schoenfeld 等（2019）進一步指出，在總組數相同時頻率差異縮小，因此**頻率的主要價值是把每週組數分散**，"
        "讓每次課表維持高品質。每肌群頻率 = 每週天數 ÷ 分化循環次數；"
        "天數少於一個循環時，部分肌群整週練不到。")
    st.dataframe(pd.DataFrame(E.split_frequency_table(p.training_days)), hide_index=True, width="stretch")

with st.expander("每個肌群加減幾組會怎樣？（每週組數敏感度分析）", expanded=False):
    st.markdown(f"假設五大肌群採相同組數，其他條件維持目前設定（每週 {p.training_days} 天、"
                f"每次 {p.session_minutes:.0f} 分鐘、每肌群 {r.frequency:.2g} 次/週）。"
                "深青底列為最接近你目前平均組數的一列。")
    rows = E.volume_sensitivity(r)
    hi_idx = E.current_volume_row_index(r, rows)
    styled = pd.DataFrame(rows).style.apply(
        lambda row: [HIGHLIGHT_ROW if row.name == hi_idx else "" for _ in row], axis=1
    ).format({"每肌群單次組數": "{:.1f}"})
    st.dataframe(styled, hide_index=True, width="stretch")

with st.expander("目標熱量和三大營養素是怎麼算的？（BMR、TDEE 與宏量階梯公式）", expanded=False):
    st.markdown(E.calculation_details(r))

with st.expander("膳食纖維和水要吃多少才夠？（微量元素基準）", expanded=False):
    st.markdown(E.micro_details(r))

with st.expander("系統假設與文獻來源", expanded=False):
    st.markdown(E.ASSUMPTIONS_MD)

footer()

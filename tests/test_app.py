"""Streamlit AppTest 端對端測試：空白引導頁、範例切換與輸出結構。"""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from engine import AUTHOR_CASE, CUSTOM_CASE, GITHUB_URL

APP = str(Path(__file__).resolve().parent.parent / "app.py")
TITLE = "個人健身訓練與飲食計畫評估系統"


@pytest.fixture
def at():
    return AppTest.from_file(APP, default_timeout=60).run()


def _text(at) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    parts += [e.value for e in at.info] + [e.value for e in at.success]
    parts += [e.value for e in at.warning] + [e.value for e in at.error]
    return "\n".join(parts)


def test_empty_state(at):
    assert not at.exception
    assert at.selectbox(key="case").value == CUSTOM_CASE
    assert at.title[0].value == TITLE
    # 空白狀態：沒有 KPI、表格與圖表
    assert len(at.metric) == 0
    assert len(at.dataframe) == 0
    assert len(at.main.header) == 0
    assert len(at.info) == 1
    guide = at.info[0].value
    assert guide.count("☐") == 5 and "✓" not in guide
    assert AUTHOR_CASE in guide
    assert GITHUB_URL in _text(at)
    # 所有輸入欄位為空白／0
    assert at.number_input(key="age").value is None
    assert at.number_input(key="weight_kg").value is None
    assert at.selectbox(key="goal").value is None
    assert at.selectbox(key="split").value is None
    assert at.number_input(key="training_days").value == 0
    assert at.number_input(key="protein_g").value == 0


def test_sidebar_expanders_collapsed(at):
    labels = [e.label for e in at.sidebar.expander]
    assert [lbl[0] for lbl in labels] == ["A", "B", "C", "D"]
    for e in at.sidebar.expander:
        assert e.proto.expanded is False


def test_checklist_updates_dynamically(at):
    at.radio(key="sex").set_value("男")
    at.number_input(key="age").set_value(30.0)
    at.number_input(key="height_cm").set_value(172.0)
    at.number_input(key="weight_kg").set_value(70.0).run()
    guide = at.info[0].value
    assert guide.count("✓") == 1 and guide.count("☐") == 4
    assert len(at.metric) == 0


def test_author_case_full_output(at):
    at.selectbox(key="case").set_value(AUTHOR_CASE).run()
    assert not at.exception
    assert len(at.info) == 0 or "☐" not in at.info[0].value
    assert [h.value for h in at.main.header] == ["重點摘要", "圖表分析", "計算依據"]
    assert at.success[0].value == "**計畫配置優良（訓練與宏量雙達標）**"
    labels = [m.label for m in at.metric]
    assert labels == ["計畫攝取 vs 目標熱量", "蛋白質達標率", "每週訓練總組數", "預估週體重變化"]
    assert at.metric[0].value == "2,595 kcal"
    assert at.metric[1].value == "125%"
    assert at.metric[2].value == "70 組"
    assert at.metric[3].value == "+0.25 kg"
    assert len(at.dataframe) >= 3     # 三大檢核表（＋計算依據表）
    # 計算依據 expander 預設收合
    main_exp = [e for e in at.main.expander]
    assert main_exp and all(e.proto.expanded is False for e in main_exp)
    assert GITHUB_URL in _text(at)


def test_switch_back_to_empty(at):
    at.selectbox(key="case").set_value(AUTHOR_CASE).run()
    assert len(at.metric) == 4
    at.selectbox(key="case").set_value(CUSTOM_CASE).run()
    assert not at.exception
    assert len(at.metric) == 0
    assert at.number_input(key="weight_kg").value is None
    assert at.selectbox(key="goal").value is None
    assert at.info[0].value.count("☐") == 5


def test_edit_after_loading_case(at):
    at.selectbox(key="case").set_value(AUTHOR_CASE).run()
    at.selectbox(key="split").set_value("body_part")
    at.number_input(key="training_days").set_value(2).run()
    assert not at.exception
    assert any("分化匹配度" in w.value for w in at.warning)


def test_cut_goal_shows_diet_gap(at):
    at.selectbox(key="case").set_value(AUTHOR_CASE).run()
    at.selectbox(key="goal").set_value("cut").run()
    assert not at.exception
    assert any("飲食配置需調整" in w.value for w in at.warning)

# HANDOFF：個人健身訓練與飲食計畫評估系統

- Repo（正式倉庫）：https://github.com/GuanYingLin/fitness-training-diet-plan（公開，預設分支 `main`）
- 線上網址（Streamlit Community Cloud，由 GuanYingLin 主帳號部署）：https://fitness-training-diet-plan-tw.streamlit.app/
- 程式碼狀態：commit `ef55e6a`（README 線上網址與頁尾 `GITHUB_URL` 皆已對齊 GuanYingLin），
  `python3 -m pytest` 112 項全數通過（2026-12-07，streamlit 1.58.0）
- 姊妹專案（架構與風格的參照來源）：`../meals-eatout-vs-prep`、`../catering-startup-risk`

### 倉庫與帳號沿革（2026-12-06～07）

- 倉庫曾短暫轉移到事業帳號 `t20250425/fitness-training-diet-plan`（commit `18e917b` 把頁尾連結改過去），
  之後已轉回主帳號 **GuanYingLin**，並在主帳號重新部署 Streamlit。`ef55e6a` 已把頁尾連結改回 GuanYingLin。
  **以 GuanYingLin 為準，不要再改回 t20250425。**
- `.devcontainer/devcontainer.json`（`fe10bdf`）是部署時由 Streamlit／Codespaces 自動加入的，保留即可。
- 本機 `git remote origin` 指向 `https://github.com/GuanYingLin/fitness-training-diet-plan.git`，`main` 追蹤 `origin/main`。
- 本機 `gh` 登入兩個帳號（GuanYingLin、t20250425），git 透過 `gh auth setup-git` 取得憑證。推送失敗時先跑
  `gh auth status`，確認作用中帳號有這個倉庫的寫入權限。
- 本機 `git config user.name` 為 GuanYingLin。要更改 commit 署名前先詢問倉庫擁有者。
- 姊妹專案（架構與風格的參照來源）：`../meals-eatout-vs-prep`、`../catering-startup-risk`

## 1. 專案目標與核心架構

- **目標**：Streamlit 網頁工具，用公開的運動科學與營養文獻公式，自動檢核使用者的「訓練課表」與「飲食計畫」配置是否合理。
- **定位**：「公開運動科學與營養文獻公式之自動化試算工具」，**不提供個人化醫療或營養處方**（頁尾與 README 都有免責聲明）。
- **檔案結構**
  - `engine.py`：純 Python 計算引擎，**不可 import streamlit**。內容包括常數基準表、`UserPlan` 輸入資料類別、`normalize_plan` 防呆、`evaluate()` 主試算、各項 `check_*`、文字與表格輸出函式、`ASSUMPTIONS_MD` 書目。
  - `app.py`：只負責側欄輸入與畫面渲染，所有計算都呼叫 `engine`。
  - `tests/test_engine.py`：引擎單元測試與邊界測試。
  - `tests/test_app.py`：Streamlit `AppTest` 端對端測試。
  - `pytest.ini`（`pythonpath = .`）、`requirements.txt`（streamlit／pandas／altair）、`requirements-dev.txt`（另加 pytest）、`README.md`（算式、驗收數字、畫面結構）。
- **app.py 運作流程**（沿用姊妹專案的模式）
  1. 用 `importlib.reload(E)` 每次重新載入 engine，避免 Streamlit 熱更新時沿用舊模組。
  2. 側欄最上方「範例」selectbox 的 `on_change=apply_case`，會用 `ui_values(E.CASES[...])` 覆寫整個 `session_state`。第一次開啟預設為 `自行輸入（清空）`。
  3. 側欄 A～D 四區全部 `st.expander(..., expanded=False)`。
  4. 用 `E.is_ready(plan)` 判斷：必填沒填齊時只顯示 5 項 ✓／☐ 勾選清單與頁尾，然後 `st.stop()`。
  5. 填齊後依序顯示：重點摘要（決策橫幅、提醒、重點、4 張 KPI、三張檢核表、結論規則）→ 圖表分析（宏量占比 vs 建議區間、各肌群組數 vs 10–20 組區間）→ 計算依據（5 個問答式 expander，預設收合）→ 頁尾。
- **引擎邏輯**
  - 能量：Mifflin-St Jeor 算 BMR；BMR × NEAT 係數，加上重訓的 (MET−1)×體重×時數 得出 TDEE；再依體態目標乘上倍數（增肌 1.10–1.15、減脂 0.80–0.85、維持 0.95–1.05）。
  - Check ① 訓練：分化匹配度（每肌群頻率 = 天數 ÷ 分化循環）、每肌群 10–20 組/週、RPE 7–9、單次訓練時間。
  - Check ② 宏量階梯：依序檢核熱量 → 蛋白質（增肌／維持 1.6–2.2、減脂 2.0–2.4 g/kg）→ 脂肪 20–35% → 碳水 3–5 或 5–7 g/kg。
  - Check ③ 微量（選填、不影響結論）：纖維 14 g/1,000 kcal；飲水 30–35 ml/kg。
  - 結論：`Result.verdict` 依 ①② 有沒有 ❌、⚠️ 分為五種結果，`verdict_headline()` 產生橫幅文字。

## 2. 已完成進度

- [x] engine.py 全部功能：能量代謝、三大檢核、五種結論、輸入防呆（負數／NaN／超範圍夾回，並附調整說明）、安全提醒（攝取低於 BMR、BMI < 18.5 還要減脂、未成年）。
- [x] 作者範例（30 歲男性／172 cm／70 kg、二分化每週 4 天、每肌群 14 組、蛋白質 140／碳水 340／脂肪 75 g）：結果為「計畫配置優良」。驗收數字寫在 README，也有測試鎖定（TDEE 2,319、攝取 2,595、+0.25 kg/週）。
- [x] app.py 全畫面：空白引導頁、範例切換與切回清空、側欄 A～D 收合、KPI、三張檢核表、兩張 Altair 圖、5 個計算依據 expander（含組數敏感度表，目前組數那列以黃底標示）、頁尾（作者、GitHub、文獻、更新日期、免責）。
- [x] 測試 112 項全數通過，涵蓋：
  - 四種分化 × 不同天數
  - 組數／RPE／時間的邊界
  - 增肌與減脂的蛋白質、脂肪、碳水、熱量邊界
  - 五種結論分支、微量選填、防呆
  - AppTest：空白頁、側欄收合、勾選清單動態更新、範例切換與切回、載入範例後修改欄位、切換為減脂目標
- [x] 已在瀏覽器實測 1440px 寬度下的版面與圖表。
- [x] 已初始化 Git 並推上 GitHub `main`。
- [x] 已部署到 Streamlit Community Cloud（主程式 `app.py`，連接 GuanYingLin/fitness-training-diet-plan）：
  https://fitness-training-diet-plan-tw.streamlit.app/ ，網址已寫進 README。
- [x] 窄螢幕 KPI 截斷（2026-12-07）：KPI 由四欄並排改為 2×2（`st.columns(2)` 兩列），標籤文字未變。
  實測：原本側欄展開時 1024px 每張卡僅 126px、800px 僅 102px，數值被截成「2,59…」；
  修改後 800px 每張 221px、手機 375px 堆疊為 343px，標籤／數值／delta 皆無截斷。

## 3. 踩坑紀錄與限制

- **踩過的坑（已修好）**
  - AppTest 的 expander 收合狀態要讀 `e.proto.expanded`。`e.proto.expandable.expanded` 會丟 AttributeError。
  - AppTest 的 `at.header` 會把側欄的「健身與飲食計畫」也算進去，斷言主畫面標題要用 `at.main.header`。
  - Altair 分類軸的中文標籤會被自動省略（漏掉「碳水化合物」）。要用 `axis=alt.Axis(labelOverlap=False)` 並明確指定 `sort`。
  - 長條圖的中文 x 標籤會被轉成直排，要設 `labelAngle=0`。y 軸若不指定 domain 會被截在 20，10–20 色帶就蓋滿整張圖，所以 y 上限要動態設為 ≥ 26。
  - 用 pandas Styler 加黃底時，浮點數會顯示成 `2.000000`，要再加 `.format({...})`。
  - 瀏覽器自動化時，對 Streamlit selectbox 用 `form_input` 只會把字打進搜尋框，必須實際點選下拉選項。
  - 線上版的 App 包在 iframe 裡，直接點外層頁面打不開下拉選單；自動化測試時改開 `https://fitness-training-diet-plan-tw.streamlit.app/~/+/`。
  - 第一版測試的期望值寫錯：熱量差剛好 100 kcal 屬於 ⚠️（判定條件是 `≤ 100`）；作者範例 2.0 g/kg 剛好等於減脂下限，所以是 ✅。
- **不能更動的紅線**
  - `engine.py` 不可 import streamlit，UI 和計算要維持分離。
  - 第一次開啟必須是 `自行輸入（清空）`，而且所有欄位空白或 0。`CASES` 的順序是 `[CUSTOM_CASE, AUTHOR_CASE]`，有測試鎖定。
  - 空白狀態不得顯示 KPI、表格與圖表。側欄與計算依據的 expander 一律 `expanded=False`。
  - 定位與免責聲明不可拿掉，不得把結果寫成個人化處方。
  - 修改作者範例或常數時，要同步更新 README 的驗收數字和 `TestAuthorCase`。
  - 不要提交 `.claude/`（裡面只有本機預覽用的 `launch.json`，已列入 `.gitignore`）。
- **環境限制**
  - 開發機是 MacBook Air M1、8GB RAM。跑 Python 或 pytest 時加前綴 `OMP_NUM_THREADS=2 VECLIB_MAXIMUM_THREADS=2 taskpolicy -b nice -n 15`，平行度最多 2。
  - 開發時的版本：Python 3（anaconda）、streamlit 1.58.0、altair 6.0.0、pandas 3.0.3。`requirements.txt` 只設下限，沒有鎖版本。
  - 程式用到 `width="stretch"` 和 selectbox 的 `None` 值，舊版 Streamlit 可能不支援。實測過的是 1.58（線上部署會裝當時最新版），requirements 寫 ≥ 1.45 但未在 1.45 驗證。
- **已知的系統假設**（自訂值，不是文獻直接給的數字，都寫在 App 的「系統假設」裡）
  - NEAT 係數 1.2／1.3／1.4／1.5。
  - 重訓 MET 依 RPE 分 3.5／5.0／6.0 三級。
  - 每組含休息 3 分鐘、熱身 10 分鐘。
  - 碳水級距門檻：平均每日訓練 45 分鐘。
  - 單次同一肌群上限 10 組。
  - 1 kg ≈ 7,700 kcal。

## 4. 下一步待辦清單（依優先順序）

1. ~~**檢查線上版與窄螢幕／手機版面**~~ ✅ 已完成（2026-12-07）：線上版空白頁與作者範例正常；KPI 改為 2×2，800px 與手機寬度皆無截斷（詳見第 2 節）。
2. **確認最低版本**：在 Streamlit 1.45 跑一次測試。如果不相容，就把 `requirements.txt` 的下限調高。
3. **書目查證**：逐條核對 `engine.ASSUMPTIONS_MD` 的 15 筆文獻（卷期、頁碼），尤其是 Compendium 2024 的重訓 MET 值，以及飲水 30–35 ml/kg 的出處。
4. **功能擴充（可選）**
   - 體脂率偏高者，改用去脂體重或目標體重計算蛋白質（目前只在系統假設裡提醒）。
   - 加入「預估體重變化速率」檢核列（目前只在 KPI 的 help 和計算依據中顯示是否符合建議速率）。
   - 開放自訂肌群（例如把腿拆成股四頭與後側鏈）。
5. **CI**：加 GitHub Actions，在 push／PR 時跑 `pytest`（可順便用版本矩陣跑 Streamlit 1.45，一併處理第 2 項）。

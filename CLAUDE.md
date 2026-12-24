# Cash-flow：期貨高人 agent 專案

目標：從一位期貨高人的公開文章學出他的底層邏輯，做成可以重複使用、可以驗證的 agent（`.claude/agents/futures-master.md`）。
所有文件用**繁體中文**。

## 目錄
- `knowledge/corpus/` —— 文章逐字稿（一篇一檔，檔頭有 YAML metadata）
- `knowledge/sources/` —— 原始截圖
- `knowledge/methodology.md` —— 底層邏輯（H-xx 假設＋證據＋信心等級）
- `knowledge/glossary.md` —— 術語表
- `knowledge/market_context.md` —— 已查證的事件時間線（每條都要有來源）
- `knowledge/levels_registry.csv` —— 他喊過的每一個價位（回測用）
- `knowledge/positions_ledger.csv` —— 他本人的持倉記帳（一筆一列；看他怎麼進場、停損、出場）
- `tools/` —— `range_grid.py`（格線）、`market_data.py`（Yahoo K 線）、`validate_grid.py`（驗證）、`chart_reader.py`（K 線截圖讀值）、`intraday.py`（個股日內統計、當沖做空回測、等差格線檢定、前半盤急拉反轉、手畫區間／頸線檢定、區間壓回空單）、`zone_playbook.py`（使用者的區間＋5 分 K 打法：規則化回測、出場比較）、`tw_rank.py`（Yahoo 奇摩股名、已發行股數、週轉率）、`zone_tool.py`（輸入代號畫收盤上下 10% 內的密集區；另有兩年 60 分 K 的「遠期」區間只當參考、不出訊號、不當停損；`zone_tool_mobile.py` 是手機單檔版，改畫法要兩邊一起改）、`nightly.py`（每天晚上更新反壓空名單與圖解頁；昨天漲停、收最高（收在當天高低前 5%）排最前面）、`tick_entry.py`（訊號後的進場方式：二攻反轉、掛單，1 分 K 回測）、`zone_tactics.py`（區間的其他打法回測，和 09:05 盲做配對）、`case_book.py`（實戰案例頁 `validation/cases/`）、`zone_rank_study.py`（區間轉折次數排名／顯著性篩選回測）、`timeframe_study.py`（訊號／停損換 1～5 分 K、漲停風險）、`second_attack_study.py`（二攻不過進場）、`entry_delay_study.py`（晚進場的代價）、`entry_examples.py`（圖解頁進場結構的真實案例）、`m1_rules_study.py`（1 分 K 的攻／破規則）、`tick_attack_study.py`（1 分 K 拉回 N 檔判斷攻擊結束、二攻不過後的進場時機）、`tick_exit_study.py`（出場：下面區間止穩回補、停損上緣／前高）、`daily_zone_study.py`（日 K＋60 分 K 兩年回測）、`sj_fetch.py`（在使用者電腦上用永豐 Shioaji 抓歷史分 K；唯一用第三方套件的檔案，金鑰不印出、不讀檔顯示）、`live_server.py`＋`live_page.html`（`start_live.bat`＝桌面捷徑「重啟盤中看盤」：停掉舊的、git pull、啟動；族群標籤＝奇摩產業類別＋概念股（快取 `data/live_groups.json`）＋使用者在手機上設的族群（`data/themes.txt`，只在使用者電腦、不進 git）；盤中即時看盤：電腦跑、手機瀏覽器看當日名單的 5 分 K＋區間＋二攻訊號；邏輯全部沿用 `zone_tool_mobile.py`，改訊號規則要三邊一起看）、`sj_backtest.py`（永豐兩年 5 分 K 回測原本的打法；密集區 vs 首尾相接等差格、牆 vs 真空、出場時間 12:30／13:00／13:25／最後一盤、二攻的支撐區停利規則、區間畫法變體：長期 250 天 vs 兩年、鎖漲停一字 K 只算一次，證明有用才改正式畫法）、`long_second_study.py`（開低後二站做多＝二攻上下顛倒；負期望值）、`shadow_long_study.py`（昨天或前天長上影線＋紅 K 之後做多：開盤買、突破／站穩密集區、突破第一根 5 分 K 高；全部負期望值，有沒有長上影沒差）、`shadow_swing_study.py`（日 K：長紅後高檔橫盤留長上影，抱 1～3 天；大漲機會略高，但扣成本沒有正期望值）、`chg_bucket_study.py`（二攻依昨日漲跌幅分組：只有漲停組 t ≥2，3～5% 次之，5～9.5% 沒有優勢，昨跌的是負的；讀 strong_study 的快取）、`sample_review.py`（樣本排查頁 `validation/review/`：隨機抽二攻訊號，使用者先看圖寫想做／不想做的理由再揭曉；使用者寫的在成品 d1466738-84e0-487e-9b22-978ddeb1b63c 的資料庫 `reviews/<日期-代號>`：d＝go／maybe／skip、pros、cons、after＝看過結果的補充、first＝改之前的原文；找規則用抽到的，驗證一定用沒抽到的；要加批用 --batch 2 並換 seed，不要重抽第一批）、`review_rules_study.py`（把排查頁的理由量化、拿沒抽到的訊號驗證；`--coach` 更新頁面的歷史成績 `coach.json`，加批後要重跑；第一批結論：使用者的主觀選法沒有加分，「像他會做的」+0.01%、「他會跳過的」+0.24%；第一批的理由在 `validation/review/reviews_batch1.json`，第二批起在成品資料庫；測試頁一定要標明「測試用」並關掉，第一批曾因此寫在測試頁差點遺失）、`review_batch2_study.py`（第二批 60 筆的理由：四均下、四均多頭、日K強勢、假突破等 15 條，拿兩批都沒抽到的 2,081 筆驗證；「四均下才做」反而較差（+0.24% vs +0.53%，t −2.1，只算線索），原因是進場時已經跌掉一段、賺得比較少；三條要拿 2020–2024 舊資料驗的寫死在檔頭，不要改；`--coach` 更新排查頁的歷史成績，取代 `review_rules_study.py --coach`；原文在 `validation/review/reviews_batch2.json`）、`review_batch3.py`（排查頁第三批，主題「進場後還剩多少空間」：離 40 均多遠 ÷ 日振幅分三組各 20 題，先猜還會跌多少（資料庫 `room` 1～3）再選做不做；還在 40 均上面的最多跌多 0.79%（t 5.8）、報酬多 0.48%（t 2.6）；評分方式和舊資料要驗的那條寫死在檔頭，不要改；頁面 `place`／`drop` 有同一份算法，要一起改；上榜天數的門檻、區間和線的分工、線追蹤第 1 天見 `validation/2026-12-24_第三批題組與後續累積.md`）、`ma_study.py`（5 分 K 10／20／30／40 均線當二攻濾網、出場、等確認、單獨空：順均線空沒有提升，40 均往下時二攻反而沒優勢（差 t −2.6，只算線索）；均線出場全部比抱到 13:20 差）、`multi_signal_study.py`（一檔一天的二攻訊號全部都進 vs 只做第一次：每筆 +0.10% vs +0.14%，沒有提升、回落變兩倍；只有昨天漲停的後續訊號和第一次差不多好；11:00 後的訊號是負的）、`m1_early_study.py`（9:30 前改用 1／2 分 K 找二攻，永豐兩年：1 分 K +0.02%、2 分 K +0.12%，沒有比 5 分 K 好，找到 11:00 也是週期越快越差；5 分 K 沒出訊號的那些是 −0.84%；1 分 K 在 `data/raw/sj1m/`（不進 git），只有昨漲 ≥3%、非套牢、名單 A 的 6,777 個股票日，清單 `data/universe/m1_days.csv`，補抓用 `sj_fetch.py --days-file`）、`select_vars_study.py`（量的變化、昨天／進場點和大盤強弱差、進場前大量當選股變數：15 個都沒過門檻，最大 t 1.8；盤中大盤是用市值前 60 檔合成的）、`zone_width_study.py`（密集區縮窄、停損收緊：全部變差；只有照波動調寬「日振幅 1/5，0.6～1.7%」不變差、停損較近，現行訊號它也同意時 +0.26%、不同意 −0.01%，t 2.4，只算線索）、`neck_grid_study.py`（每檔自己的等差線：大週期兩條頸線＋中間挑最貼合 15 分 K 轉折的等分，尺用自己的日振幅；有落在轉折密集處的線擋住 59% vs 52%，但等差線和隨便平移的線一樣，差別大半來自離昨收的位置；拿來做二攻、線上掛空單都沒有優勢；程式版不等於使用者肉眼畫的）、`neck_draw.py`（畫線頁 `validation/draw/`：抽 30 張圖，使用者自己畫大週期兩條頸線、選中間切幾格；使用者畫的在成品 0d1814b7-e3a7-405b-8581-79d0d7e97d08 的資料庫 `draws/<d01～d30>`：a、b＝低、高頸線、k＝切幾格、sure＝1～3、note、none＝畫不出來；`key.csv` 是代號日期對照，不要發布、畫完前不要告訴使用者；這批只拿來找規則，驗證用沒畫過的）、`user_grid_check.py`（使用者自己畫的等差線 `knowledge/user_grids.csv` 有什麼規律：一檔一把固定的尺、級距大多約等於一個日振幅、位置比較貼日 K 的轉折；只有 9 檔，是線索）、`daily_draw.py`（每日畫線頁 `validation/daily/`：收盤後篩全市場週轉率前 100、量 >5,000 張、50～900 元，使用者當晚自己畫等差線、隔天直接用；驗證規則寫在檔頭，看結果以前定好的，不要改；成品 cc021e79-e6db-4957-9b9c-9791f2b00923，畫的線在資料庫 `lines/<YYYYMMDD-代號>`；每天更新只換 `today.json`，不要動資料庫）、`user_lines_backtest.py`（使用者每日畫的線：進場×停損×停利，和平移的線比；11 檔在畫線時看得到的 60 天內，做空比平移的線好 +0.33%、t 3.1，但扣成本全是負的，只算線索；「格」當停損的做法已被使用者否定，見下一個；線的快照存 `data/universe/daily_draw/lines_<日期>.csv`；另有二攻的日振幅停損停利，沒有比現行好；快取 `data/raw/user_lines_second.pkl` 不進 git）、`line_touch_study.py`（使用者的進出邏輯：單一條線的互動當依據，不跨線停損；停損＝互動高點＋幾檔、停利＝碰下面的線分批出；二攻不過比第一次收回就空好，昨漲 ≥3% 的二攻 +0.09～+0.40% 但只有 75 筆，只算線索；12/24 起追蹤的規則寫死在 `validation/2026-12-23_單線互動_進出場.md`，不要改；快取 `data/raw/line_touch_second.pkl` 不進 git）、`line_scale_study.py`（使用者的線：一攻掛線空、碰下一條線停利、1／2／3／5／15 分 K 的二攻；一攻空扣成本是負的，第 2、3 次碰反而更擋得住，換小週期沒有變好；平移的對照線一定要對齊檔位，不然使用者的線會被高估）、`line_combo_study.py`（區間二攻搭配使用者的線：當濾網沒用，當停利參考方向是正的但只有 54 筆，只算線索）、`lock_zone_study.py`（鎖漲停一字 K 把轉折數灌水：顯示的次數、顏色、★ 已改成只算一次（`zone_tool`／`zone_tool_mobile` 的 `recount`，要一起改），區間位置和訊號不變；★ ≥21 沒有加分效果）、`line_signal.py`（使用者的線的盤中規則，`live_server.py` 和 `line_touch_study.py` 共用，改了兩邊都會變；看盤頁可切 5 分／15 分／日線，15 分和日線只看圖（區間、線照畫，不畫進出場；歷史走 `api/hist`）；看盤頁的「我的線」是平行訊號、觀察中，不影響區間二攻；線從每日畫線頁「複製給看盤」貼到看盤頁，存 `data/user_lines.txt`，不進 git；每天固定要放的自選在 `data/universe/daily_draw/extra.txt`，不受名單條件限制，驗證時和篩出來的分開算）、`list_age_study.py`（從第一天上高週轉名單算起第幾天做二攻：第 4～6 天 +0.60% 最高、第 1～3 天 +0.23% 最低（2 折），但差別 t 只有 1.2，換算法就變，只算線索，不加進選股）、`strong_study.py`（急漲股要不要排除：5 日漲 ≥30% 或 3 天內 ≥2 個跳空，停損率較高；使用者 12/22 先決定不列入、當晚改成照樣列入當日清單、只標「急漲股」自己肉眼篩，規則在 `zone_tool.surged`，`zone_tool_mobile.py` 有同一份，要一起改）
- `validation/` —— 驗證報告
- `data/raw/` —— 下載的 K 線 JSON

## 新文章進來的流程（每次都照做）
1. 截圖複製到 `knowledge/sources/`，檔名 `YYYY-MM-DD_<簡述>_pN.jpg`（副檔名照原檔格式，PNG 就用 `.png`，不轉檔）。
2. **逐字**轉成 `knowledge/corpus/YYYY-MM-DD_<簡述>.md`：不改字、不補標點，辨識不確定的地方標 `[?]`；檔頭寫 id（A00N）、發文日、日期依據、標的、提到的價位。
3. 每個價位寫進 `levels_registry.csv`（`ex_ante` 填：是／否／部分）；文章裡有他自己的持倉記帳，就一筆一列寫進 `positions_ledger.csv`（看不懂的符號標 `[?]`，不要猜成確定的意思）。
4. 對 `methodology.md` 的每個 H-xx 判斷：確認／推翻／修正，並更新信心等級；有新規則就新增 H-xx。不要默默改掉舊結論，要在條目裡註明「A00N 修正」。
5. 文章提到的事件，查證之後才寫進 `market_context.md`（附來源連結）；查不到的寫在「查無來源的說法」。
6. 能抓到行情的話，用 `tools/validate_grid.py` 對帳，結果寫在 `validation/`。
7. 使用者提供的行情截圖（例如台指期 K 線）也存進 `knowledge/sources/`，檔名 `YYYY-MM-DD_<簡述>_使用者提供.png`；從圖上讀的數字，圖上有標示的照抄，其他一律標「目測」（可以用 `tools/chart_reader.py` 做像素換算，結果仍然算目測）。使用者對記帳符號、價位的說明，寫進 `glossary.md`／`positions_ledger.csv` 並註明「使用者說明」。

## 規範
- 成本：使用者手續費 2 折，當沖來回約 0.207%（使用者 12/24 說明）；舊報告都用不打折 0.435%。以後兩個都列，以 0.207% 為主（`validation/2026-12-24_手續費2折重算.md`）。
- 不編造行情和新聞；他的說法和查證過的事實要分開寫。
- 改了 `tools/` 就跑測試：`python3 -m unittest discover -s tools/tests`
- 只用 Python 標準函式庫。
- 網路：這個環境只開放 Yahoo Finance（query1／query2.finance.yahoo.com，兩個輪流用），而且會限流（HTTP 429；2026-12 連續回 429 的原因是 User-Agent 被擋，`market_data.py` 已改用通用字串）；證交所、期交所、stooq 都被擋。Yahoo 沒有台指期。Yahoo 奇摩股市（tw.stock.yahoo.com）也連得到：中文股名、排行榜（成交量／成交值前 100）、已發行股數；沒有週轉率排行。
- 2026-12-18 加開（使用者同意）：
  - `www.twse.com.tw`：日 K。沒有歷史分 K。
  - `api.finmindtrade.com`：免費只有日 K；分 K（TaiwanStockKBar）和逐筆要付費贊助。
  - `ws.api.cnyes.com`：分 K 只有當天；日 K 有歷史。
  - `api.fugle.tw`：要 API 金鑰。
  - 這個環境目前拿不到多年的台股 1／5 分 K。多年分 K 改在使用者的電腦上用 `tools/sj_fetch.py` 抓，輸出 `data/raw/sj5m/`（太大，不進 git）。
  - 使用者的永豐金鑰寫在他電腦上的某個程式裡：絕對不要讀、不要 cat、不要 grep 那個檔案，只把路徑交給 `sj_fetch.py --cred-file`。

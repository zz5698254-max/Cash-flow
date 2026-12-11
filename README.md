# Cash-flow｜期貨高人 agent

把一位期貨高人的文章拆成**可以學習、可以重現、可以驗證**的底層邏輯，再做成 Claude Code 的 agent。

> 學習他 → 成為他 → 超越他

## 目前進度（v0.5.1，2026-12-11）

| 項目 | 狀態 |
|---|---|
| 語料 | 6 份：A001（2026-11-26 正文，5 張截圖）、A002（2026-12 上旬留言，7 張截圖）、A003（2026-12-09 盤前文＋完整持倉記帳，3 張截圖）、A004（2026-12-10 FOMC 決議後留言，2 張截圖）、A005（2026-12-10 留言：輝達 127 成本與一拆十長線佈單，1 張截圖）、A006（2026-12-11 留言：三日短多結束，多單全平、換邊做空、美股全清倉，1 張截圖） |
| 底層邏輯 | `knowledge/methodology.md` v0.5.1：24 條假設（H-01 ~ H-24），各附原文證據與信心等級；每篇文章的修正都有註明（A003～A006、v0.5.1 修正） |
| 核心發現 | ① **區間格線 = 7 價位／6 等格／中心 c、首尾相接**（金居、金融期、小那都對得上）② **小那的細部價位是固定模板**：中心 +50 +100 轉 +120 +170／−50 −80 轉 −100 −150，A001、A003 兩次一字不差 ③ 他自己的單**貼著價位進場、停損極窄、分批出場** ④ **數據公布前不猜方向**：列三情境，落點都在區間內就只做「有人錯誤反應」之後那一段（H-20）⑤ **價值看法和停損分開**：他重倉 NVDA（均 127、33000 股）也說「破了就暫避」，理由是一拆十之後長線佈單集中在 127（H-22；成交量分布檢查是「不明顯」，跌破後有沒有賣壓 12/17 收盤後算）⑥ **事件窗口到期就全面換邊**：三日短多一結束，期貨多單全平、反手做空，美股全清；NVDA 在 130.9 就賣，沒等到 127／126（H-23、H-11a 修正）；Yahoo 對帳推定 12/10 22:50 前後一次換邊 ⑦ **護盤單**：研判政府會護盤就做多台指期，跟事件單分開記（H-24，使用者說明，一個例子） |
| 持倉記帳 | `knowledge/positions_ledger.csv`：A003 的 46 筆＋A001／A002 提到的成交＋A005 的 NVDA 部位＋A006 的平倉、換邊（14 筆）；記帳符號大多已由使用者說明（餐＝地下單、b＝買進單位、修＝修正成本、寶＝女兒的帳戶、r＝反手、s＝空單、事＝事件單、護＝研判政府護盤做的單） |
| 工具 | 格線產生／定位／簡寫解析／細部模板、Yahoo K 線下載、格線與模板驗證（含轉折點 vs 模板的平移檢定、價位成交量分布）、K 線截圖讀值（台指期用，也支援 TradingView 配色和淡色 JPEG 截圖；共 47 個單元測試通過） |
| 驗證 | 敘事方向全對；但格線和模板價位**沒有比隨機價位更會擋**（約 6 成會被穿過）→ 價位是決策點，優勢在部位管理。台指期 12/09 事前驗證：外圈箱子包住整個日盤到晚上 21:35（下看 38234 差 43 點）、FOMC 後在中心 38787 附近止跌，但轉折點檢定看不出比隨機價位強。小那 12/09 事前驗證：模板最下面被跌破後換下一組（26470）撐了約 9 小時，但整體擋住率 43%，跟隨機差不多；A004「卡著620640」= FOMC 後小那的重心。12/10 CPI 夜 H-20 三個步驟都發生（保守版約 +109 點；v0.5.1 用 Yahoo 修正起跌點）；12/10 台指期日盤（使用者補圖）：中心 38787 跌破約 116 點後站回、39178 是後段的壓力帶（見 `validation/`） |
| 未解 | 台指期五價位的算法（H-18；38787 = 中心已確認；12/08 日 K 排除了「直接拿前一交易日高低點」，剩百分比／波動度兩種猜法）、「區間價值」怎麼算（H-21）、記帳符號（市、(12923)、波；v0.5.1 已解：r＝反手、s＝空單、事＝事件單、護＝護盤單——原本推定「指事」「指護」同一筆，使用者說明不是）、「指事33787」還在不在、台指期 38787／39232／39178 是什麼時候買賣的（日盤補上之後還是好幾段碰得到）、換邊之後的空單怎麼出場（H-23）、中心怎麼選（推定規則） |
| Agent | `.claude/agents/futures-master.md` |

## 怎麼用

在 Claude Code 裡直接說：

> 用 futures-master 分析今天的小那和台積期

或

> 用 futures-master 照他的方法寫金居的區間跟操作計畫

## 工具範例

```bash
# 重現他寫的金居區間表
python3 tools/range_grid.py table --anchor 280 --step 8 --count 3 --labels 防防 防盤 防攻 --desc

# 現價在格線哪裡
python3 tools/range_grid.py locate --anchor 25270 --step 300 --price 26100

# 解析他的簡寫
python3 tools/range_grid.py parse "上220 270轉290 340" --ref 26170

# 小那細部模板（重現 A003：26770中心 上820 870轉890 940 下720 690轉670 620）
python3 tools/range_grid.py fine --center 26770
# 下一組（A004「卡著620640」的 640 = 26470 模板最上面）
python3 tools/range_grid.py fine --center 26470

# 抓 K 線、驗證格線
python3 tools/market_data.py fetch NQ=F --range 6mo --interval 1d
python3 tools/validate_grid.py offset "data/raw/NQ=F_1d_6mo.json" --step 300 --offset 70
python3 tools/market_data.py fetch NQ=F --range 30d --interval 5m
python3 tools/validate_grid.py template "data/raw/NQ=F_5m_30d.json" --step 300 --offset 70 --r 40
# 轉折點有沒有比較靠近整組模板價位（平移對照；可以接好幾個檔案，壞資料用 --bad-low 排除）
python3 tools/validate_grid.py tpivot "data/raw/NQ=F_5m_30d.json" "data/raw/NQ=F_5m_5d.json" --hourly --k 3 --bad-low "2026-12-10 05:40"
# 籌碼成本區（H-22）：某個價位區的成交量是不是比兩旁多（日 K 的量平均攤到高低點之間）
python3 tools/market_data.py fetch NVDA --range 5y --interval 1d
python3 tools/validate_grid.py vprofile data/raw/NVDA_1d_5y.json --since 2024-06-10 --zone 126 128

# 從使用者提供的 K 線截圖讀出每根高低點（台指期沒有資料來源時用；完整參數見檔頭說明）
python3 tools/chart_reader.py gridrows 截圖.png --y0 700 --y1 1800
python3 tools/chart_reader.py bars 截圖.png --grid 785.5:40000 1722:38000 --box 8,1129,770,1721 --sessions 12:25x16 15:00x168
# TradingView 截圖（藍綠＝漲、紅＝跌；CME 行情延遲 10 分鐘）
python3 tools/chart_reader.py bars 截圖.png --grid 1156:27000 1468:26250 --box 0,915,1000,1500 --palette tv --max-gap 3 --split-wide --sessions 16:45x87
# 顏色偏淡的台股 JPEG 截圖（先轉成 PNG 放暫存區；成交量柱半透明疊在 K 棒下段也讀得到）
python3 tools/chart_reader.py bars 暫存.png --grid 771.5:40000 1691:38400 --box 5,660,760,1689 --mask 21,165,848,918 --palette twsoft --max-gap 15 --sessions 08:45x59

# 測試
python3 -m unittest discover -s tools/tests
```

## 加入新文章

把截圖丟進對話，說「新文章」。流程寫在 `CLAUDE.md`：逐字稿 → 價位登錄 → 逐條更新假設 → 查證事件 → 對帳。

---
僅供研究討論，不構成投資建議。

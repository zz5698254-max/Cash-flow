# Cash-flow｜期貨高人 agent

把一位期貨高人的文章拆成**可以學習、可以重現、可以驗證**的底層邏輯，再做成 Claude Code 的 agent。

> 學習他 → 成為他 → 超越他

## 目前進度（v0.1，2026-12-08）

| 項目 | 狀態 |
|---|---|
| 語料 | 2 份：A001（2026-11-26 正文，5 張截圖）、A002（2026-12 上旬留言，7 張截圖） |
| 底層邏輯 | `knowledge/methodology.md`：17 條假設（H-01 ~ H-17），各附原文證據與信心等級 |
| 核心發現 | **區間格線 = 7 價位／6 等格／中心 c、首尾相接**；金居、金融期、小那三個標的都對得上 |
| 工具 | 格線產生／定位／簡寫解析（15 個單元測試通過）、Yahoo K 線下載、格線驗證 |
| 驗證 | 小那 11 月的價位 vs 日線：敘事方向全對；格線本身預測轉折的能力**還沒有統計證據**（見 `validation/`） |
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

# 抓 K 線、驗證格線
python3 tools/market_data.py fetch NQ=F --range 6mo --interval 1d
python3 tools/validate_grid.py offset "data/raw/NQ=F_1d_6mo.json" --step 300 --offset 70

# 測試
python3 -m unittest discover -s tools/tests
```

## 加入新文章

把截圖丟進對話，說「新文章」。流程寫在 `CLAUDE.md`：逐字稿 → 價位登錄 → 逐條更新假設 → 查證事件 → 對帳。

---
僅供研究討論，不構成投資建議。

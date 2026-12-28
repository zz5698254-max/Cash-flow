"""抓融資融券餘額（回測用）：上市＝證交所一天一張表（只抓訊號前一個交易日），上櫃＝FinMind 免費版一檔一次。

存在 data/raw/margin/（不進 git）；抓過的不重抓，中斷再跑一次就會接著抓。先抓主打那組要的日期。
  python tools/margin_fetch.py twse      # 每次間隔 2.2 秒，避免被證交所擋
  python tools/margin_fetch.py halt      # 暫停先賣後買當沖的期間（約 1 分鐘）
  python tools/margin_fetch.py finmind   # 免費版一小時約 300 次，用完等 10 分鐘再試
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import two_bar_study as T  # noqa: E402

ROOT = f"{T.B.ROOT}/data/raw/margin"
UA = {"User-Agent": "Mozilla/5.0"}
FM = ("MarginPurchaseYesterdayBalance", "MarginPurchaseTodayBalance", "MarginPurchaseLimit", "ShortSaleYesterdayBalance", "ShortSaleTodayBalance", "ShortSaleLimit")


def num(s) -> int:
    return int(str(s).replace(",", "").strip() or 0)


def parse_twse(j: dict) -> dict:
    """代號 → [資昨, 資今, 資限額, 券昨, 券今, 券限額, 註記]。融資、融券的欄名一樣，照順序取。"""
    for t in j.get("tables") or []:
        f = t.get("fields") or []
        if f[:1] == ["代號"] and f.count("今日餘額") == 2:
            a, b = f.index("前日餘額"), f.index("前日餘額", f.index("前日餘額") + 1)
            return {r[0].strip(): [num(r[a]), num(r[a + 1]), num(r[a + 2]), num(r[b]), num(r[b + 1]), num(r[b + 2]), r[-1].strip()] for r in t["data"]}
    return {}


def parse_finmind(rows: list) -> dict:
    """日期 → 同上。"""
    return {r["date"]: [r[k] for k in FM] + [(r.get("Note") or "").strip()] for r in rows}


def get(url: str) -> dict:
    return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read())


def save(p: str, d: dict) -> None:
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(p + ".tmp", p)


def wanted() -> tuple:
    """(證交所要的日期, FinMind 要的代號)，主打那組排前面。日期＝看盤日的前一個交易日（用加權日 K 的日期）。"""
    with open(T.S.OUT, encoding="utf-8") as f:
        seen = {r["id"] for r in json.load(f)}
    import idea_scan_study as I
    with open(I.IDX, encoding="utf-8") as f:
        days = [x[0] for x in I.series(json.load(f)["^TWII"], 8)]
    prev = {b: a for a, b in zip(days, days[1:])}
    P = sorted(T.F.held(seen).values(), key=lambda v: not (v["up"] and v["pos"] == 2 and not v["b"]["over"]))
    return (list(dict.fromkeys(prev[v["day"]].isoformat() for v in P if v["sym"].endswith(".TW") and v["day"] in prev)),
            list(dict.fromkeys(v["sym"].split(".")[0] for v in P if v["sym"].endswith(".TWO"))))


def halts() -> None:
    """證交所「暫停先賣後買當日沖銷」歷史（只有上市）：[代號, 起日, 迄日]，一次查一季。"""
    out = set()
    for y in range(2020, 2027):
        for a, b in (("0101", "0331"), ("0401", "0630"), ("0701", "0930"), ("1001", "1231")):
            j = get(f"https://www.twse.com.tw/rwd/zh/dayTrading/TWTBAU2?startDate={y}{a}&endDate={y}{b}&response=json")
            out |= {(r[0].strip(), r[2], r[3]) for r in j.get("data") or []}
            time.sleep(2.2)
    save(f"{ROOT}/halt.json", sorted(out))
    print("暫停先賣後買", len(out), flush=True)


def main(kind: str) -> None:
    if kind == "halt":
        return halts()
    dates, codes = wanted()
    os.makedirs(f"{ROOT}/{kind}", exist_ok=True)
    todo = [x for x in (dates if kind == "twse" else codes) if not os.path.exists(f"{ROOT}/{kind}/{x}.json")]
    print(f"{kind}：還要抓 {len(todo)}", flush=True)
    bad = 0
    for i, x in enumerate(todo):
        while True:
            try:
                if kind == "twse":
                    d = parse_twse(get(f"https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={x.replace('-', '')}&selectType=ALL&response=json"))
                    time.sleep(2.2)
                else:
                    q = urllib.parse.urlencode({"dataset": "TaiwanStockMarginPurchaseShortSale", "data_id": x, "start_date": "2020-03-01", "end_date": "2026-12-25"})
                    d = parse_finmind(get("https://api.finmindtrade.com/api/v4/data?" + q)["data"])
                    time.sleep(1)
                break
            except urllib.error.HTTPError as e:
                print(f"{x} HTTP {e.code}，等一下再試", flush=True)
                time.sleep(600 if e.code in (402, 403, 429) else 30)
            except Exception as e:  # noqa: BLE001
                print(f"{x} {type(e).__name__}", flush=True)
                time.sleep(20)
            bad += 1
            if bad > 30:
                raise SystemExit("錯誤太多，先停")
        save(f"{ROOT}/{kind}/{x}.json", d)
        if i % 50 == 49:
            print(f"{i + 1}/{len(todo)}", flush=True)
    print("抓完", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])

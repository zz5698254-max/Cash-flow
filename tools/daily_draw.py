"""每日畫線頁的資料（使用者 12/23）：當天收盤後篩出活躍股，使用者當晚自己畫等差線，下一個交易日直接用，每天累積。

選股（使用者指定，不看漲跌）：全市場普通股週轉率前 100、成交量 >5,000 張、收盤 50～900 元（證交所＋櫃買中心，market_universe.py）。
排序：昨漲 ≥3%（現行空單名單的條件）的在前，其餘照週轉率。
K 線：Yahoo 15 分（60 天）、60 分（1 年）、日 K（2 年）；中間有跳價（>11%，減資等）只留之後的；收盤和官方對不上的不放、印出來。
輸出：validation/daily/today.json（網頁用，4～5 MB、每天覆蓋、不進 git）；data/universe/daily_draw/<日期>.csv（當天名單，進 git）。
頁面 validation/daily/index.html；使用者畫的在成品資料庫 lines/<YYYYMMDD-代號>：a、b＝兩條線（低、高）、k＝中間切幾格、sure、note、none、prev＝沿用哪一天的。
驗證規則（還沒有任何結果以前先寫死）：只用資料庫 updatedAt 早於下一個交易日 09:00 的；比「碰到線後先回頭 0.25 個日振幅的比例」，
對照＝同一把尺平移 1/4、1/2、3/4 格，和同寬的程式密集區；再比二攻用這些線當區間的每筆淨報酬。累積到 300 次碰線以前不下結論。
  python tools/daily_draw.py [--day 2026-12-23]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import market_universe as MU  # noqa: E402
import neck_draw as ND  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import fetch, load  # noqa: E402

ROOT = MU.ROOT
OUT = f"{ROOT}/validation/daily/today.json"
LISTS = f"{ROOT}/data/universe/daily_draw"
LO, HI, UP = 50, 900, .03


def screen(rows: dict) -> list:
    """[(代號, 資料)]：週轉率前 100、量 >5,000 張、50～900 元；昨漲 ≥3% 的在前，其餘照週轉率名次。"""
    v = [(s, r) for s, r in rows.items() if r["A"] and r["vol"] > MU.MIN_LOTS * 1000 and LO <= r["close"] <= HI]
    return sorted(v, key=lambda x: ((x[1]["chg"] or 0) < UP, x[1]["rank"]))


def by_day(bars: list, day: dt.date) -> list:
    """分成一天一組（只到 day 為止），中間有跳價就只留之後的。"""
    d: dict = {}
    for b in bars:
        if b.time(8).date() <= day:
            d.setdefault(b.time(8).date(), []).append(b)
    v = [d[k] for k in sorted(d)]
    for i in range(len(v) - 1, 0, -1):
        if abs(v[i][0].open / v[i - 1][-1].close - 1) > .11:
            return v[i:]
    return v


def one(sym: str, r: dict, day: dt.date, raw: str) -> dict:
    out = {}
    for k, rng, iv in (("m15", "60d", "15m"), ("m60", "1y", "60m"), ("dk", "2y", "1d")):
        v = by_day(load(fetch(sym, rng, iv, raw, tries=3, base_wait=5)), day)
        if not v or v[-1][-1].time(8).date() != day:
            raise ValueError(f"{iv} 沒有 {day} 的資料")
        if abs(v[-1][-1].close / r["close"] - 1) > .005 and k == "dk":
            raise ValueError(f"收盤對不上：Yahoo {v[-1][-1].close}、官方 {r['close']}")
        out[k] = [[x[0], *x[1:5], round(x[5] / 1000)] for x in ND.rows_of(v, len(v))]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--day", default=dt.date.today().isoformat())
    a = ap.parse_args(argv)
    day = dt.date.fromisoformat(a.day)
    if not MU.fetch_day(day):
        raise SystemExit(f"{day} 休市或還沒有收盤資料")
    d = day
    while True:                                                                  # 前一個交易日，算漲跌用
        d -= dt.timedelta(days=1)
        if d.weekday() < 5 and MU.fetch_day(d):
            break
    rows = MU.build_lists(MU.load_days(d, day), MU.listed_shares())[-1]["rows"]
    sel = screen(rows)
    with open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8") as f:
        names = {s: v.get("name") for s, v in json.load(f).items()}
    raw = f"{ROOT}/data/raw/nightly/draw_{day}"

    def job(x):
        s, r = x
        try:
            return {"id": f"{day:%Y%m%d}-{s.split('.')[0]}", "day": str(day), "code": s.split(".")[0], "name": names.get(s) or M.stock_name(s) or "", "rank": r["rank"], "to": round(r["to"], 4),
                    "vol": round(r["vol"] / 1000), "chg": round(r["chg"] or 0, 4), "pc": r["close"], **one(s, r, day, raw)}
        except Exception as e:  # noqa: BLE001 — 一檔抓不到不影響其他檔
            return f"{s}：{e}"

    t = time.time()
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(job, sel))
    ok = [x for x in res if isinstance(x, dict)]
    os.makedirs(LISTS, exist_ok=True)
    with open(f"{LISTS}/{day}.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["sym", "name", "close", "chg", "lots", "turnover", "rank"])
        nm = {x["code"]: x["name"] for x in ok}
        w.writerows([s, nm.get(s.split(".")[0], names.get(s) or ""), r["close"], f"{r['chg'] or 0:.4f}", round(r["vol"] / 1000), f"{r['to']:.4f}", r["rank"]] for s, r in sel)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in ok) + "\n]\n")
    print(f"{day}：符合 {len(sel)} 檔，放進頁面 {len(ok)} 檔（昨漲 ≥3% {sum(x['chg'] >= UP for x in ok)} 檔），{os.path.getsize(OUT) / 1e6:.1f} MB，{time.time() - t:.0f} 秒")
    for x in res:
        if isinstance(x, str):
            print("  沒放：", x)


if __name__ == "__main__":
    main()

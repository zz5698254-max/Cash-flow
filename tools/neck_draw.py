"""畫線頁的資料（使用者 12/23）：抽 30 張圖，讓使用者自己畫大週期兩條頸線、選中間切幾格，拿來學他的畫法。

母體＝neck_grid_study.py 的快取（名單 A、昨漲 ≥3%、非套牢、≥50 元）；一半是程式畫得出兩條頸線的、一半是畫不出來的；同一檔最多 1 張；
進場排查頁抽過的股票日不要；一年內有減資之類跳價（隔日開盤差 >11%）的不要。
圖只到前一天收盤。網頁資料 validation/draw/samples.json 不放代號、日期和當天走勢；對照表另存 validation/draw/key.csv（不要發布，畫完才對）。
頁面 validation/draw/index.html；使用者畫的存在成品資料庫 draws/<id>：a、b＝兩條頸線（低、高）、k＝切幾格、sure＝1～3、note、none＝這張畫不出來。
這批只拿來找規則，驗證要用沒畫過的股票日。
  python tools/neck_draw.py --n 30 --seed 20261224
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import pickle
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import sj_backtest as B  # noqa: E402
from market_data import load  # noqa: E402

OUT = f"{B.ROOT}/validation/draw"
D15, D60, DK = 120, 250, 500


def rows_of(days: list, n: int) -> list:
    """[[離最後一天幾天（0＝昨天）, 開, 高, 低, 收, 量]]"""
    return [[n - 1 - i] + [round(x, 2) for x in (b.open, b.high, b.low, b.close)] + [round(b.volume)] for i, d in enumerate(days) for b in d]


def long_daily(daily: list, day: dt.date, pc: float) -> list:
    """Yahoo 日 K（已還原分割）最近 DK 根，只用 day 以前；中間有跳價就只留跳價之後。最後收盤和分 K 對不上回 []。"""
    v = [b for b in daily if b.time(8).date() < day][-DK:]
    if not v or abs(v[-1].close / pc - 1) > .005:
        return []
    for i in range(len(v) - 1, 0, -1):
        if abs(v[i].open / v[i - 1].close - 1) > .11:
            return v[i:]
    return v


def pack(raw: list, day: dt.date, daily: list = ()) -> dict | None:
    """只用 day 以前的 K 棒。天數不夠或中間有跳價回 None。"""
    by: dict = {}
    for b in raw:
        d = b.time(8).date()
        if d < day and I.minute_of(b) >= 0:
            by.setdefault(d, []).append(b)
    ds = [by[d] for d in sorted(by)][-D60:]
    if len(ds) < 200 or any(abs(y[0].open / x[-1].close - 1) > .11 for x, y in zip(ds, ds[1:])):
        return None
    s15 = [I.resample_day([b for b in d if I.minute_of(b) < I.CONT_END], 15) for d in ds[-D15:]]
    dk = [[I.Bar(d[0].ts, d[0].open, max(b.high for b in d), min(b.low for b in d), d[-1].close, sum(b.volume for b in d))] for d in ds]
    ld = long_daily(daily, day, ds[-1][-1].close)
    if len(ld) > len(dk):
        dk = [[I.Bar(b.ts, b.open, b.high, b.low, b.close, b.volume / 1000)] for b in ld]
    return {"pc": ds[-1][-1].close, "m15": rows_of(s15, len(s15)), "m60": rows_of([I.resample_day(d, 60) for d in ds], len(ds)), "dk": rows_of(dk, len(dk))}


def pick(rows: list, n: int, seed: int, used: set) -> list:
    """不看輸贏：畫得出、畫不出各一半的候選順序，交錯排好。"""
    rows = sorted(rows, key=lambda r: (r["day"], r["sym"]))
    random.Random(seed).shuffle(rows)
    g = [[r for r in rows if r["r"]["ok"] == w and f"{r['day']:%Y%m%d}-{r['sym'].split('.')[0]}" not in used] for w in (True, False)]
    return [r for x in zip(*g) for r in x]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=20261224)
    a = ap.parse_args(argv)
    with open(f"{B.ROOT}/data/raw/neck_rows.pkl", "rb") as f:
        rows = pickle.load(f)
    with open(f"{B.ROOT}/validation/review/samples.json", encoding="utf-8") as f:
        used = {r["id"] for r in json.load(f)}
    out, key, syms, left = [], [], set(), {True: a.n - a.n // 2, False: a.n // 2}
    for r in pick(rows, a.n, a.seed, used):
        if len(out) == a.n:
            break
        ok = r["r"]["ok"]
        if r["sym"] in syms or not left[ok]:
            continue
        p = pack(load(f"{B.ROOT}/data/raw/sj5m/{r['sym']}_5m_sj.json"), r["day"], load(f"{B.ROOT}/data/raw/daily5y/{r['sym']}_1d_5y.json"))
        if not p:
            continue
        left[ok] -= 1
        syms.add(r["sym"])
        i = f"d{len(out) + 1:02d}"
        out.append({"id": i, "chg": round(r["prev"], 4), **p})
        key.append([i, r["day"], r["sym"], int(ok)])
    os.makedirs(OUT, exist_ok=True)
    with open(f"{OUT}/samples.json", "w", encoding="utf-8", newline="\n") as f:
        f.write("[\n" + ",\n".join(json.dumps(r, separators=(",", ":")) for r in out) + "\n]\n")
    with open(f"{OUT}/key.csv", "w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows([["id", "date", "sym", "program_ok"], *key])
    print(f"{len(out)} 張，程式畫得出 {sum(k[3] for k in key)} 張；{os.path.getsize(OUT + '/samples.json') / 1e6:.1f} MB")


if __name__ == "__main__":
    main()

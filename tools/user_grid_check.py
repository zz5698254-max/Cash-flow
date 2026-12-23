"""使用者自己畫的等差線（knowledge/user_grids.csv，12/23 截圖）有什麼規律。

① 級距 ÷ 自己的 20 日平均日振幅（ADR）、÷ 股價；② 同一個級距，把整把尺平移 40 種位置，使用者放的位置排第幾
（日 K 1 年、60 分 K 1 年、15 分 K 60 天的轉折點，落在線 ±0.1 格內的比例；隨機約 20%）；
③ 換別的級距（使用者的 0.5～2 倍，各自取最好的位置，用 z 分數比），使用者的級距排第幾。
線是使用者看過這些走勢才畫的，所以這只能說明「他怎麼選」，不能證明線能預測。行情來源 Yahoo（比特幣用 BTC-USD，和 USDT 略有價差）。
用法：python tools/user_grid_check.py [--out 報告]
"""
from __future__ import annotations

import argparse
import csv
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
from market_data import fetch, load  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = f"{ROOT}/data/raw/user_grids"
TF = [("日 K 1 年", "2y", "1d", 250 * 86400 * 1.46), ("60 分 K 1 年", "1y", "60m", 366 * 86400), ("15 分 K 60 天", "60d", "15m", 61 * 86400)]


CONCLUSION = """**看到的（2026-12-23，只有 9 檔，都是線索）**：
1. 一檔一把固定的尺：整張圖同一個級距，不是每天重抓兩條頸線再切。`neck_grid_study.py` 每天重抓、級距多半小於一個日振幅，和使用者的畫法不同，那份結果不能拿來否定使用者的畫法。
2. 級距大多約等於一天的振幅：TSM、NVDA、TSLA、MSFT、BTC 是 0.96～1.25 倍；ARM 的實線 10 元一格也是 0.98 倍，5 元是半格。例外：SPCX 3 倍、ZROZ 8 倍。台指期沒有行情可算。
3. 位置比較貼日 K 的轉折（平均百分位 0.69，約 1.9 個標準差），不貼 60 分 K（0.52）和 15 分 K（0.38）。ARM 相反，日 K 是 0.00。
4. 級距本身沒有比別的級距更貼合轉折（0.41～0.57），看不出是照貼合度挑的。"""


def near(ps: list, step: float, a: float, w: float = .1) -> float:
    """轉折點落在線 ±w 格內的比例。"""
    return sum(abs((p - a) / step - round((p - a) / step)) <= w for p in ps) / len(ps)


def phase_rank(ps: list, step: float, a: float, n: int = 40) -> tuple[float, float]:
    """(使用者位置的比例, 百分位：1＝40 種平移裡最貼合、0＝最不貼合、0.5＝和隨便放一樣)。"""
    me = near(ps, step, a)
    o = [near(ps, step, a + step * k / n) for k in range(1, n)]
    return me, (sum(x < me for x in o) + .5 * sum(x == me for x in o)) / len(o)


def best_z(ps: list, step: float) -> float:
    return max((near(ps, step, step * k / 20) - .2) / math.sqrt(.16 / len(ps)) for k in range(20))


def step_rank(ps: list, step: float) -> float:
    me = best_z(ps, step)
    o = [best_z(ps, step * 2 ** (k / 10)) for k in range(-10, 11) if k]
    return sum(x < me for x in o) / len(o)


def report() -> str:
    with open(f"{ROOT}/knowledge/user_grids.csv", encoding="utf-8") as f:
        gs = list(csv.DictReader(f))
    o = ["## ① 級距", "", "| 標的 | 級距 | 占股價 | 20 日平均日振幅 | 級距 ÷ 日振幅 |", "|---|---|---|---|---|"]
    p2 = ["## ② 位置：使用者放的位置在 40 種平移裡的百分位（0.5＝和隨便放一樣）", "", "| 標的 | " + " | ".join(t[0] for t in TF) + " |", "|---|---|---|---|"]
    p3 = ["## ③ 級距：和 0.5～2 倍的其他級距比的百分位", "", p2[2], p2[3]]
    pr, sr, ra = [[], [], []], [[], [], []], []
    for g in gs:
        s, a = float(g["step"]), float(g["anchor"])
        px = float(g["price_shown"])
        c2, c3, adr = [], [], None
        for i, (_, rng, iv, age) in enumerate(TF):
            try:
                if not g["yahoo"]:
                    raise ValueError
                bs = load(fetch(g["yahoo"], rng, iv, RAW, tries=3, base_wait=4))
                bs = [b for b in bs if b.ts > bs[-1].ts - age]
                ps = [p for _, p, _ in I.series_pivots(bs, 2)]
                if len(ps) < 20:
                    raise ValueError
            except Exception:  # noqa: BLE001 — 抓不到就留空
                c2.append("—")
                c3.append("—")
                continue
            if i == 0:
                adr = sum(b.high - b.low for b in bs[-20:]) / 20
            v, r = phase_rank(ps, s, a)
            q = step_rank(ps, s)
            pr[i].append(r)
            sr[i].append(q)
            c2.append(f"{r:.2f}（{v:.0%}，{len(ps)} 個轉折）")
            c3.append(f"{q:.2f}")
        if adr:
            ra.append(s / adr)
        o.append(f"| {g['symbol']} | {s:g} | {s / px:.1%} | {f'{adr:.4g}（{adr / px:.1%}）' if adr else '—'} | {f'{s / adr:.2f}' if adr else '—'} |")
        p2.append(f"| {g['symbol']} | " + " | ".join(c2) + " |")
        p3.append(f"| {g['symbol']} | " + " | ".join(c3) + " |")
    m = lambda x: f"{sum(x) / len(x):.2f}（隨機 0.50±{1 / math.sqrt(12 * len(x)):.2f}）" if x else "—"   # noqa: E731
    p2.append("| **平均** | " + " | ".join(m(x) for x in pr) + " |")
    p3.append("| **平均** | " + " | ".join(m(x) for x in sr) + " |")
    ra.sort()
    o.append("")
    if ra:
        o.append(f"級距 ÷ 日振幅：最小 {ra[0]:.2f}、中位數 {ra[len(ra) // 2]:.2f}、最大 {ra[-1]:.2f}。")
    return "\n".join(["# 使用者自己畫的等差線：怎麼選級距和位置", "", "說明見 `tools/user_grid_check.py` 開頭。線是看過走勢才畫的，只能看出「怎麼選」，不能當成線有預測力的證據。", "", CONCLUSION, ""] + o + [""] + p2 + [""] + p3) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    os.makedirs(RAW, exist_ok=True)
    t = report()
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

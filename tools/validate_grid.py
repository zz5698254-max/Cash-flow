"""驗證他的價位：用實際 K 線打分數（「超越他」的第一步）。

兩種檢定：
1. offset：轉折點（波段高低點）是不是比較常落在他的格線附近？
   作法：把同一個格距的所有可能位移都算一次「轉折點到最近格線的平均距離」，
   看他用的位移排第幾名。排名靠前才代表格線本身有參考價值；排在中間就跟隨機一樣。
2. touch：每個事前喊出的價位，碰到之後的反應（最多穿越多少、之後反彈或回落多少）。

    python3 tools/validate_grid.py offset data/raw/NQ=F_1d_6mo.json --step 300 --offset 70
    python3 tools/validate_grid.py touch data/raw/NQ=F_1d_6mo.json --levels 24970 25270 --band 60 --since 2026-11-21
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(__file__))
from market_data import Bar, load  # noqa: E402


def swing_pivots(bars: list[Bar], k: int = 2) -> list[float]:
    """左右各 k 根內的最高點／最低點。"""
    piv = []
    for i in range(k, len(bars) - k):
        win = bars[i - k:i + k + 1]
        if bars[i].high == max(b.high for b in win):
            piv.append(bars[i].high)
        if bars[i].low == min(b.low for b in win):
            piv.append(bars[i].low)
    return piv


def dist_to_grid(x: float, step: float, offset: float) -> float:
    r = (x - offset) % step
    return min(r, step - r)


def offset_scan(pivots: list[float], step: int) -> list[tuple[float, int]]:
    """回傳 [(平均距離, 位移)]，由小到大。位移以 1 為單位掃完整個格距。"""
    return sorted((st.mean(dist_to_grid(p, step, o) for p in pivots), o) for o in range(int(step)))


def offset_report(bars: list[Bar], step: int, offset: int, k: int = 2) -> dict:
    piv = swing_pivots(bars, k)
    scan = offset_scan(piv, step)
    rank = [o for _, o in scan].index(offset % step) + 1
    mine = st.mean(dist_to_grid(p, step, offset) for p in piv)
    return {
        "pivots": len(piv),
        "step": step,
        "offset": offset % step,
        "mean_dist": round(mine, 2),
        "random_expect": step / 4,
        "rank": rank,
        "of": int(step),
        "p_value_approx": round(rank / step, 3),
        "best_offset": scan[0][1],
        "best_mean_dist": round(scan[0][0], 2),
    }


def touch_report(bars: list[Bar], level: float, band: float, since: dt.date | None = None,
                 lookahead: int = 3, tz: int = -5) -> dict | None:
    """第一次進入 [level-band, level+band] 的 K 線，以及之後 lookahead 根的反應。"""
    for i, b in enumerate(bars):
        if since and b.time(tz).date() < since:
            continue
        if b.low <= level + band and b.high >= level - band:
            nxt = bars[i:i + 1 + lookahead]
            return {
                "level": level,
                "first_touch": b.time(tz).strftime("%Y-%m-%d %H:%M"),
                "approach": "由上往下" if b.open > level else "由下往上",
                "max_below": round(level - min(x.low for x in nxt), 2),
                "max_above": round(max(x.high for x in nxt) - level, 2),
                "close_after": round(nxt[-1].close, 2),
            }
    return None


def _first_hit(bars: list[Bar], start: int, level: float, from_below: bool, r: float,
               lookahead: int) -> str | None:
    """觸價之後往後看：先往回走 r 點算「擋住」，先穿過 r 點算「突破」；同一根都碰到算不明。

    觸價那一根 K 棒內部的先後順序不知道（低點可能出現在碰價之前），
    所以那一根只認「已經穿過 r 點」＝突破，擋住要從下一根開始算。"""
    b0 = bars[start]
    if (b0.high >= level + r) if from_below else (b0.low <= level - r):
        return "break"
    for b in bars[start + 1:start + lookahead + 1]:
        rev = (b.low <= level - r) if from_below else (b.high >= level + r)
        brk = (b.high >= level + r) if from_below else (b.low <= level - r)
        if rev and brk:
            return None
        if rev:
            return "hold"
        if brk:
            return "break"
    return None


def template_reactions(bars: list[Bar], grid_step: float, grid_offset: float,
                       offsets: list[float], start_hour: int = 7, tz: int = 8,
                       r: float = 40, lookahead: int = 24, shift: float = 0) -> dict:
    """每天 start_hour（台北）取開盤價，以最近的格線價位當小區間中心，套用細部模板，
    統計每個價位第一次被碰到後是「擋住」還是「突破」。shift ≠ 0 時把整組價位平移，當成對照組。"""
    tzinfo = dt.timezone(dt.timedelta(hours=tz))
    days: dict[dt.date, int] = {}
    for i, b in enumerate(bars):
        t = dt.datetime.fromtimestamp(b.ts, tzinfo)
        day = (t - dt.timedelta(hours=start_hour)).date()
        days.setdefault(day, i)
    starts = sorted(days.values())
    hold = brk = 0
    for k, i0 in enumerate(starts):
        i1 = starts[k + 1] if k + 1 < len(starts) else len(bars)
        p0 = bars[i0].open
        center = round((p0 - grid_offset) / grid_step) * grid_step + grid_offset + shift
        prev_close = p0
        for off in [0.0] + list(offsets):
            lv = center + off
            for i in range(i0, i1):
                b = bars[i]
                if b.low <= lv <= b.high:
                    from_below = (prev_close if i == i0 else bars[i - 1].close) < lv
                    res = _first_hit(bars[:i1], i, lv, from_below, r, lookahead)
                    if res == "hold":
                        hold += 1
                    elif res == "break":
                        brk += 1
                    break
    n = hold + brk
    return {"days": len(starts), "touches": n, "hold": hold, "break": brk,
            "hold_rate": round(hold / n, 3) if n else None}


NQ_TEMPLATE = [50, 100, 120, 170, -50, -80, -100, -150]


def template_test(bars: list[Bar], grid_step: float = 300, grid_offset: float = 70,
                  offsets: list[float] | None = None, r: float = 40, lookahead: int = 24,
                  start_hour: int = 7, tz: int = 8) -> dict:
    """他的模板 vs 把整組價位平移 ±20~150 點的對照組（每 10 點一組）。"""
    offsets = offsets if offsets is not None else NQ_TEMPLATE
    mine = template_reactions(bars, grid_step, grid_offset, offsets, start_hour, tz, r, lookahead)
    ctrl = []
    for s in list(range(-150, -19, 10)) + list(range(20, 151, 10)):
        res = template_reactions(bars, grid_step, grid_offset, offsets, start_hour, tz, r, lookahead, shift=s)
        if res["hold_rate"] is not None:
            ctrl.append(res["hold_rate"])
    better = sum(1 for c in ctrl if c >= mine["hold_rate"])
    return {"mine": mine, "control_n": len(ctrl),
            "control_mean": round(st.mean(ctrl), 3) if ctrl else None,
            "control_min": min(ctrl) if ctrl else None, "control_max": max(ctrl) if ctrl else None,
            "share_of_controls_at_least_as_good": round(better / len(ctrl), 3) if ctrl else None}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="格線／價位驗證")
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("offset")
    o.add_argument("path")
    o.add_argument("--step", type=int, required=True)
    o.add_argument("--offset", type=int, required=True)
    o.add_argument("--k", type=int, default=2)
    t = sub.add_parser("touch")
    t.add_argument("path")
    t.add_argument("--levels", type=float, nargs="+", required=True)
    t.add_argument("--band", type=float, default=0)
    t.add_argument("--since", default=None)
    t.add_argument("--lookahead", type=int, default=3)
    t.add_argument("--tz", type=int, default=-5)
    m = sub.add_parser("template", help="細部模板 vs 平移對照組（用 5 分 K）")
    m.add_argument("path")
    m.add_argument("--step", type=float, default=300)
    m.add_argument("--offset", type=float, default=70)
    m.add_argument("--r", type=float, default=40, help="擋住／突破的判定距離（點）")
    m.add_argument("--lookahead", type=int, default=24, help="往後看幾根 K")
    m.add_argument("--start-hour", type=int, default=7, help="每天幾點（台北）定中心")
    args = ap.parse_args(argv)
    bars = load(args.path)
    if args.cmd == "offset":
        print(offset_report(bars, args.step, args.offset, args.k))
    elif args.cmd == "template":
        print(template_test(bars, args.step, args.offset, r=args.r, lookahead=args.lookahead,
                            start_hour=args.start_hour))
    else:
        since = dt.date.fromisoformat(args.since) if args.since else None
        for lv in args.levels:
            print(touch_report(bars, lv, args.band, since, args.lookahead, args.tz))


if __name__ == "__main__":
    main()

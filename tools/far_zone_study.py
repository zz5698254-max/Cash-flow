"""「遠期」區間（約兩年 60 分 K，看盤頁的灰色虛線）單獨拿來做二攻，成績怎樣（使用者 12/29：廣積有遠區間，是不是回測很差？）。

§7.25 只比過「現行」和「現行＋遠期」全部加起來（幾乎沒差），沒有單獨看只靠遠期出來的訊號。
看成績以前寫死的：選股同看盤（名單 A、≥50 元、非套牢、昨漲 ≥3%），只看今天以前已有 250 天以上資料的日子（不然遠期和長期一樣），停損、出場都照舊。
  遠期訊號＝只拿遠期區間去找的第一個二攻；其中「當天現行區間沒有訊號」的，才是加了遠期會多出來的
  對照＝同一段日子現行區間的二攻；都分全部、進場價在平盤以上（禁空期間做得到的）、上方區間＋還在 40 均上面
  要放進訊號：扣滑價是正的、t 約 3；要說它比較差：和對照的差 t 約 −3；中間就是分不出來
  python tools/far_zone_study.py --out validation/2026-12-29_遠期區間單獨看.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import long_second_study as L  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402
from intraday import CONT_END, minute_of, tick  # noqa: E402

REC: dict = {}
_LOAD, _Z = L.load, L._Zones


class Rec(_Z):
    """挑長期（250 天）的時候，順便用同一套規則挑兩年的。"""

    def pick(self, j0, j, w, pad, n):
        if n == ZT.LONG_MIN:
            REC.update(j=j, far=super().pick(max(0, j - ZT.FAR_DAYS), j, w, pad, n) or [])
        return super().pick(j0, j, w, pad, n)


def load(p):
    b = _LOAD(p)
    if "sj5m" in p:
        REC["b5"] = b
    return b


def take(c, zs: list) -> dict | None:
    e = B.second_entry(c, zs) if zs else None
    t = T.trade(c, e) if e else None
    if not t:
        return None
    px, ex, h = t["entry"], t["exit"], c.hist[-20:]
    return {"i": t["i_sig"], "px": px, "ex": ex, "stop": t["why"] == "stop", "r": t["ret"] + .8 * .001425 * (px + ex) / px, "slip": (tick(px) + tick(ex)) / 2 / px,
            "par": px >= c.prev_close - 1e-9, "over": t["stop"] > c.prev_close * 1.1 + 1e-9, "up": e.level + e.width >= c.prev_close,
            "cl": [b.close for b in c.bars[:t["i_sig"] + 1]], "adr": sum((b.high - b.low) / b.close for b in h) / len(h)}


def day(c, zs) -> dict:
    far, j = REC.pop("far", []), REC.pop("j", 0)
    if j < ZT.LONG_DAYS or c.prev_close / c.hist[-2].close - 1 < .03 or ZT.trapped(ZT.overhead(c.hist)):
        return {}
    fz = [(a, b, n, "遠期") for a, b, n in far if not any(a < y and b > x for x, y, *_ in zs)]
    near = [z for z in fz if z[1] >= c.prev_close * .9 and z[0] <= c.prev_close * 1.1]
    return {"cur": take(c, zs), "far": take(c, fz), "n": len(near), "room": any(z[0] > c.prev_close for z in near), "cr": any(z[0] > c.prev_close and z[0] <= c.prev_close * 1.1 for z in zs)}


def one(job):
    L.load, L._Zones = load, Rec
    REC.clear()
    rs = [r for r in L.collect_one(job) if r["r"]]
    want = {r["day"] for r in rs if r["r"]["cur"] or r["r"]["far"]}
    pre, last = {}, []
    for b in REC.get("b5", []) if want else []:                                  # 看盤日之前的 45 根收盤（13:25 以前），算 40 均用
        d = b.time(8).date()
        if d in want and d not in pre:
            pre[d] = last[-45:]
        if 0 <= minute_of(b) < CONT_END:
            last.append(b.close)
            del last[:-60]
    for r in rs:
        for s in (r["r"]["cur"], r["r"]["far"]):
            if s:
                q = (pre.get(r["day"], []) + s.pop("cl"))[-40:]
                s["top"] = len(q) == 40 and (q[-1] / (sum(q) / 40) - 1) / s.pop("adr") > .10
                s["day"] = r["day"]
    return [{"day": r["day"], "sym": r["sym"], **r["r"]} for r in rs]


def collect(end: dt.date, jobs: int = 3) -> list:
    by: dict = {}
    for d, s in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"):
        by.setdefault(s, set()).add(d)
    p = lambda s: (f"{B.ROOT}/data/raw/sj5m/{s}_5m_sj.json", f"{B.ROOT}/data/raw/daily5y/{s}_1d_5y.json")   # noqa: E731
    todo = [(*p(s), s, end, ds, day) for s, ds in sorted(by.items()) if all(map(os.path.exists, p(s)))]
    with Pool(jobs) as pool:
        return [r for x in pool.imap_unordered(one, todo, chunksize=4) for r in x]


def row(nm: str, g: list) -> str:
    import idea_scan_study as I
    if len(g) < 20:
        return f"| {nm} | {len(g)} 筆" + (f" {sum(v['r'] for v in g) / len(g):+.2%}（太少，不能看） | {sum(map(I.NET, g)) / len(g):+.2%} |" if g else " | |") + " |"
    return f"| {nm} | {I.cell(g)} | {I.cell(g, I.NET).split(' ', 2)[-1]} | {sum(v['stop'] for v in g) / len(g):.0%} |"


def report(R: list) -> str:
    import idea_scan_study as I
    cur, far = [r["cur"] for r in R if r["cur"]], [r["far"] for r in R if r["far"]]
    new = [r["far"] for r in R if r["far"] and not r["cur"]]
    o = [f"{min(r['day'] for r in R)}～{max(r['day'] for r in R)}，{len(R):,} 個股票日（昨漲 ≥3%、今天以前有 250 天以上資料）；昨收上下 10% 內有遠期區間的 {sum(r['n'] > 0 for r in R) / len(R):.0%}。",
         f"平盤以上沒有現行區間的 {sum(not r['cr'] for r in R):,} 個股票日裡，{sum(r['room'] and not r['cr'] for r in R):,} 個有遠期區間（禁空期間就是廣積這種情況）。", "", "2 折成本，扣滑價＝進出各滑半檔，括號是 t（依日期分群）。"]
    for nm, f in (("全部", lambda v: True), ("進場價在平盤以上", lambda v: v["par"]), ("上方區間＋還在 40 均上面、停損沒超過漲停", lambda v: v["up"] and v["top"] and not v["over"]), ("同上，而且在平盤以上", lambda v: v["up"] and v["top"] and not v["over"] and v["par"])):
        a, b, c = ([v for v in g if f(v)] for g in (cur, far, new))
        o += ["", f"## {nm}", "", "| | 每筆（t） | 扣滑價 | 停損 |", "|---|---|---|---|", row("現行區間（20 天＋長期）", a), row("只看遠期區間", b), row("　其中當天現行沒有訊號的", c), "", f"遠期減現行 {I.diff(b, a)}；多出來的減現行 {I.diff(c, a)}"]
    return "\n".join(o) + "\n"


HEAD = """# 遠期區間單獨拿來做二攻

產生：`python tools/far_zone_study.py --out validation/2026-12-29_遠期區間單獨看.md`（約 2 分鐘）

## 結論（12/29）

1. **不是很差，是筆數少、停損多，分不出來**。上方區間＋還在 40 均上面、進場價在平盤以上的：遠期 43 筆 +0.71%（t 1.1），現行區間 356 筆 +0.87%（t 3.4），差 t −0.3；停損率 44% 對 30%。
2. **加了遠期才多出來的（當天現行沒有訊號）比較弱**：全部 71 筆 −0.15%，扣滑價 −0.36%；平盤以上的 47 筆扣滑價 +0.02%，等於白做。沒過「扣滑價是正的、t 約 3」，所以維持只畫出來參考、不出訊號。
   那 43 筆拆開看（使用者問「0.71 看起來不差，為什麼不做」，另外算的）：扣滑價 +0.49%，中位數 +0.23%，賺錢的 53%；拿掉賺最多的 3 筆（+7.3～+8.4%）剩 −0.06%；上半年 20 筆 −0.60%、下半年 23 筆 +1.44%。現行 356 筆兩段都賺（+0.54%、+0.84%），拿掉同比例賺最多的剩 +0.10%。
3. 資料只有 2025-12-10 以後（要先有 250 天歷史），一年左右、又是同一段行情，要往後累積才看得出來。

"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t = report(collect(dt.date.fromisoformat(a.end)))
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(HEAD + t)
    sys.stdout.reconfigure(encoding="utf-8")
    print(t)


if __name__ == "__main__":
    main()

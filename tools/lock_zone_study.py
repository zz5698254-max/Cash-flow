"""鎖漲停的一字 K 把區間轉折數灌水（使用者 12/24：2395 的 839 是新高，哪來的 21 次）。
二攻訊號（永豐兩年、名單 A、昨漲 ≥3%、非套牢，同現行）依「觸發的那個區」分組：去掉重複的一字 K 之後真正有幾個轉折。成本 2 折。
  python tools/lock_zone_study.py
"""
from __future__ import annotations

import datetime as dt
import os
import sys
from bisect import bisect_left, bisect_right
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import sj_backtest as S  # noqa: E402
import user_lines_backtest as U  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool_mobile as M  # noqa: E402

FEE = 0.001425 * 0.2


class Zones(L._Zones):
    """轉折數 n 後面多帶「真正的次數」：n + 真/10000（區間位置、順序和原本一樣）。"""

    def __init__(self, days):
        super().__init__(days)
        flat = [b for d in days for b in d]
        ix = {id(b): i for i, b in enumerate(flat)}
        c = S.collapse_flat(flat)
        self.t = [(ix[id(c[i])], p) for i, p, _ in I.series_pivots(c, 2)]
        self.tx = [i for i, _ in self.t]

    def pick(self, a, b, width, extra, min_count):
        z = super().pick(a, b, width, extra, min_count)
        if not z:
            return z
        ps = sorted(p for _, p in self.t[bisect_left(self.tx, self.start[a] + 2):bisect_left(self.tx, self.start[b] - 2)])
        return [(x, y, n + (bisect_right(ps, y) - bisect_left(ps, x)) / 10000) for x, y, n in z]


def fn(c, zs):
    h = c.hist
    if h[-1].close / h[-2].close - 1 < .03 or L.ZT.trapped(L.ZT.overhead(h)) or len(c.bars) < 3:
        return {}
    e = S.second_entry(c, zs)
    t = T.trade(c, e) if e else None
    if not t:
        return {}
    hit = M.second_signal(c.bars, c.prev_close, [z[:3] for z in zs])[0]
    lo, hi = hit[2]
    n = next(z[2] for z in zs if z[0] == lo and z[1] == hi)
    p, x = t["entry"], t["exit"]
    return {"same": hit[0] + 1 == t["i_e"], "n": int(n), "true": round((n - int(n)) * 10000), "ret": (p - x - FEE * (p + x) - .0015 * p) / p, "stop": t["why"] == "stop"}


def one(job):
    L._Zones = Zones
    return [(r["day"], r["prev"], r["r"]) for r in L.collect_one(job) if r["r"]]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    by: dict = {}
    for d, s in S.load_universe(f"{S.ROOT}/data/universe/pit_lists.csv", "A"):
        by.setdefault(s, set()).add(d)
    p = lambda s: (f"{S.ROOT}/data/raw/sj5m/{s}_5m_sj.json", f"{S.ROOT}/data/raw/daily5y/{s}_1d_5y.json")   # noqa: E731
    todo = [(*p(s), s, dt.date(2026, 12, 23), ds, fn) for s, ds in sorted(by.items()) if all(map(os.path.exists, p(s)))]
    with Pool(2) as pool:
        rows = [r for x in pool.imap_unordered(one, todo, chunksize=4) for r in x]
    print("訊號", len(rows), "；兩種算法進場同一根", sum(r[2]["same"] for r in rows))
    G = (("全部", lambda r: True), ("原本 ≥21（★）", lambda r: r["n"] >= 21), ("　真的 ≥21", lambda r: r["true"] >= 21), ("　原本 ≥21、其實 <21", lambda r: r["n"] >= 21 > r["true"]),
         ("原本 <21", lambda r: r["n"] < 21), ("灌水 ≥3 次", lambda r: r["n"] - r["true"] >= 3), ("真的 <4 次（假的區）", lambda r: r["true"] < 4), ("真的 4～9", lambda r: 4 <= r["true"] < 10),
         ("真的 10～20", lambda r: 10 <= r["true"] < 21))
    for nm, lo in (("昨漲 ≥3%", .03), ("昨天漲停", .095)):
        print(f"\n### {nm}\n\n| 觸發的區 | 筆數 | 每筆（2 折） | t | 停損率 |\n|---|---|---|---|---|")
        for g, f in G:
            v = [(d, r["ret"], r["stop"]) for d, q, r in rows if q >= lo and f(r)]
            if len(v) > 1:
                m, t = U.stat([x[:2] for x in v])
                print(f"| {g} | {len(v)} | {m:+.2%} | {t:.1f} | {sum(x[2] for x in v) / len(v):.0%} |")


if __name__ == "__main__":
    main()

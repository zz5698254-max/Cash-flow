"""高週轉名單「從第一天算起第幾天」做二攻，哪一段期望值高（使用者 12/24：1～3／4～6／7～10／11 天以上）。

名單＝當時全市場週轉率前 100 且量 ≥5,000 張（pit_lists.csv 名單 A，每天收盤後就知道，沒有偷看）。
第 N 天算的是「前一個收盤日」：第 1 天＝那天收盤第一次上榜，隔天進場。
算法（看結果以前定好）：主要＝掉出名單 ≤5 個交易日算同一波，N＝從第一天起的交易日數；
對照＝連續不中斷、掉出 ≤10 天、同一波裡只數上榜的天數。名單檔開頭那幾天看不到更早有沒有上榜：N 不到 11 的就不算。
母體同現行：≥50 元、非套牢、昨漲 ≥3%（strong_study.py 的快取，永豐兩年）；11:00 前二攻、13:20 出。成本 2 折 0.207%（另列不打折 0.435%）。
  python tools/list_age_study.py [--out 報告.md]
"""
from __future__ import annotations

import argparse
import os
import pickle
import sys
from bisect import bisect_left

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import review_rules_study as R  # noqa: E402
from sj_backtest import ROOT, load_universe  # noqa: E402

BINS = ((1, 3), (4, 6), (7, 10), (11, 9999))
MODES = (("掉出 ≤5 天算同一波（主要）", 5, False), ("連續不中斷", 0, False), ("掉出 ≤10 天算同一波", 10, False), ("掉出 ≤5 天，只數上榜的天數", 5, True))
FULL, TAX = .001425, .0015


def ages(on: list, gap: int, count: bool = False) -> dict:
    """on＝某檔上榜的交易日序號（由小到大，0＝名單檔第一天）→ {序號: (第幾天, 起點可不可靠)}。"""
    out, start, n, prev = {}, 0, 0, None
    for i in on:
        if prev is None or i - prev - 1 > gap:
            start, n = i, 0
        n += 1
        out[i] = (n if count else i - start + 1, start > gap)
        prev = i
    return out


def cheap(ret: float, k: float = .2) -> float:
    """不打折的淨報酬 → 手續費 k 折的淨報酬。"""
    x = (1 - FULL - TAX - ret) / (1 + FULL)
    return 1 - x - FULL * k * (1 + x) - TAX


def lab(b: tuple) -> str:
    return f"{b[0]} 天以上" if b[1] > 999 else f"第 {b[0]} 天" if b[0] == b[1] else f"第 {b[0]}～{b[1]} 天"


def attach(rows: list, uni: set) -> list:
    days = sorted({d for d, _ in uni})
    ix = {d: i for i, d in enumerate(days)}
    by: dict = {}
    for d, s in uni:
        by.setdefault(s, []).append(ix[d])
    A = [{s: ages(sorted(v), g, c) for s, v in by.items()} for _, g, c in MODES]
    out = []
    for r in rows:
        if r["trap"]:
            continue
        i = bisect_left(days, r["day"]) - 1                                       # 進場前一個收盤日
        a = [m[r["sym"]].get(i) for m in A]
        if not all(a):                                                             # 個股日 K 缺一天（2025-08-01，6 筆）：對不上名單就剔除
            continue
        x = {"day": r["day"], "sym": r["sym"], "prev": r["prev"], "age": [n if ok or n >= 11 else None for n, ok in a], "blind": cheap(r["r"]["blind"])}
        if "second" in r["r"]:
            x.update(second=cheap(r["r"]["second"]), full=r["r"]["second"], stop=r["r"]["_"])
        out.append(x)
    return out


def pts(rs: list, k: str = "second") -> list:
    return [(r["day"], r[k]) for r in rs if k in r]


def table(rs: list, m: int, bins=BINS, mid=None) -> list[str]:
    ok = [r for r in rs if r["age"][m] is not None]
    o = ["| 上榜第幾天 | 筆數 | 每筆淨（2 折） | t | 勝率 | 停損率 | 不打折 | 前半 | 後半 | 和其他天的差（t） | 對照：09:05 盲空（t） |", "|---" * 11 + "|"]
    for b in (None, *bins):
        g = [r for r in ok if b is None or b[0] <= r["age"][m] <= b[1]]
        p = pts(g)
        if len(p) < 5:
            continue
        s, bl = R.stat(p), R.stat(pts(g, "blind"))
        h = [R.stat([x for x in p if (x[0] < mid) == w]) for w in (True, False)]
        d = R.diff_t(p, pts([r for r in ok if not b[0] <= r["age"][m] <= b[1]])) if b else None
        o.append(f"| {lab(b) if b else '全部'} | {s[0]} | {s[1]:+.2%} | {s[2]:.1f} | {s[3]:.0%} | {sum(r['stop'] for r in g if 'stop' in r) / s[0]:.0%} | {R.stat(pts(g, 'full'))[1]:+.2%} | "
                 + " | ".join(f"{x[1]:+.2%}（{x[0]}）" for x in h) + f" | {f'{d[0]:+.2%}（{d[1]:.1f}）' if d else '—'} | {bl[1]:+.2%}（{bl[2]:.1f}） |")
    return o + [""]


def report(rows: list) -> str:
    base = [r for r in rows if r["prev"] >= .03]
    ds = sorted(r["day"] for r in base if "second" in r)
    mid = ds[len(ds) // 2]
    o = [f"期間 {ds[0]}～{ds[-1]}，前後半以 {mid} 為界；昨漲 ≥3% 的二攻 {len(ds)} 筆，起點看不到而剔除 {sum(r['age'][0] is None for r in base if 'second' in r)} 筆（主要算法）。", ""]
    o += [f"### 主要：{MODES[0][0]}，昨漲 ≥3%", ""] + table(base, 0, mid=mid)
    o += ["### 每一天拆開", ""] + table(base, 0, tuple((k, k) for k in range(1, 11)) + ((11, 15), (16, 20), (21, 9999)), mid)
    o += ["### 第 4～6 天直接比第 1～3 天，昨漲 ≥3%", "", "| 算法 | 差 | t |", "|---|---|---|"]
    for i, (nm, _, _) in enumerate(MODES):
        d = R.diff_t(*(pts([r for r in base if r["age"][i] and lo <= r["age"][i] <= hi]) for lo, hi in ((4, 6), (1, 3))))
        o.append(f"| {nm} | {d[0]:+.2%} | {d[1]:.1f} |")
    o.append("")
    for i, (nm, _, _) in enumerate(MODES[1:], 1):
        o += [f"### 對照算法：{nm}，昨漲 ≥3%", ""] + table(base, i, mid=mid)
    for nm, lo, hi in (("昨天漲停", .095, 9), ("昨漲 5～9.5%", .05, .095), ("昨漲 3～5%", .03, .05), ("昨漲不到 3%（現行不做）", -9, .03)):
        o += [f"### 主要算法，{nm}", ""] + table([r for r in rows if lo <= r["prev"] < hi], 0, mid=mid)
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default=f"{ROOT}/data/raw/strong_rows.pkl")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    with open(a.cache, "rb") as f:
        rows = pickle.load(f)
    t = report(attach(rows, load_universe(f"{ROOT}/data/universe/pit_lists.csv", "A")))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(t + "\n")
    print(t)


if __name__ == "__main__":
    main()

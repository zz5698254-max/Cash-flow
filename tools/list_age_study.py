"""高週轉名單「從第一天算起第幾天」做二攻，哪一段期望值高（使用者 12/24：1～3／4～6／7～10／11 天以上）。

名單＝當時全市場週轉率前 100 且量 ≥5,000 張（pit_lists.csv 名單 A，每天收盤後就知道，沒有偷看）。
第 N 天算的是「前一個收盤日」：第 1 天＝那天收盤第一次上榜，隔天進場。
算法（看結果以前定好）：主要＝掉出名單 ≤5 個交易日算同一波，N＝從第一天起的交易日數；
對照＝連續不中斷、掉出 ≤10 天、同一波裡只數上榜的天數。名單檔開頭那幾天看不到更早有沒有上榜：N 不到 11 的就不算。
母體同現行：≥50 元、非套牢、昨漲 ≥3%（strong_study.py 的快取，永豐兩年）；11:00 前二攻、13:20 出。成本 2 折 0.207%（另列不打折 0.435%）。
  python tools/list_age_study.py [--out 報告.md]

往前延長（使用者 12/24：資料不夠就多抓）：history_ext.py 抓的 2020-04～2024-12，寫這段時還沒看過任何結果。
要考的假設（來自最近兩年，先定死）：(1) 第 4～6 天比其他天好；(2) 第 1～3 天比其他天差。主要算法、昨漲 ≥3%、二攻、2 折成本。
舊資料只有 20 天區間（最近兩年比過：每筆一樣）；兩段合併時最近兩年也只用 20 天區間，同一把尺。
  python tools/list_age_study.py --old --cache data/raw/nightly/hist/age_rows.pkl --out 報告.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pickle
import sys
from bisect import bisect_left
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import history_ext as H  # noqa: E402
import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import review_rules_study as R  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
from market_data import load  # noqa: E402
from sj_backtest import ROOT, load_universe, second_entry  # noqa: E402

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


# ---------- 往前延長 ----------
def day20(c, zs) -> dict:
    """只用 20 天區間的二攻。"""
    if len(c.bars) < 3 or c.hist[-1].close / c.hist[-2].close - 1 < .03:
        return {}
    o = {"blind": Z.net_ret(c.bars[1].open, c.bars[-1].close, -1)}
    z = [x for x in zs if x[3] != "長期"]
    e = second_entry(c, z) if z else None
    t = T.trade(c, e) if e else None
    if t:
        o.update(second=t["ret"], _=t["why"] == "stop")
    return o


def enough(full: list, cal: dict, d, back: int = H.BACK) -> bool:
    """舊資料是一段一段抓的：d 之前 20 個完整交易日都要落在 back 個交易日以內，不然 20 天區間會混到更早的資料。"""
    k = bisect_left(full, d)
    return k >= 20 and cal[d] - cal[full[k - 20]] <= back


def usable(bars: list, uds: set, cal: dict) -> set:
    """名單日裡，隔天有分 K、而且前 20 個完整交易日夠近的。"""
    ses: dict = {}
    for b in bars:
        m = I.minute_of(b)
        if 0 <= m < I.CONT_END:
            x = ses.setdefault(b.time(8).date(), [0, 0, 1e9])
            x[0], x[1], x[2] = max(x[0], m), max(x[1], b.high), min(x[2], b.low)
    full = sorted(d for d, (m, h, lo) in ses.items() if m >= I.CONT_END - 10 and h != lo)
    inv = {i: d for d, i in cal.items()}
    return {u for u in uds if cal.get(u) is not None and inv.get(cal[u] + 1) in ses and enough(full, cal, inv[cal[u] + 1])}


def one(job: tuple) -> list:
    path, dpath, sym, end, uds, cal = job
    if cal:
        uds = usable(load(path), uds, cal)
    if not uds:
        return []
    return [{k: r[k] for k in ("day", "sym", "prev", "trap", "r")} for r in L.collect_one((path, dpath, sym, end, uds, day20)) if r["r"]]


def todo(old: bool) -> list:
    """每檔一件工作：(分 K, 日 K, 代號, 最後一天, 名單日, 交易日序號或 None)。"""
    a, b, u, end = ((f"{ROOT}/data/raw/sj5m_old", H.DAILY, H.LISTS, H.END) if old else
                    (f"{ROOT}/data/raw/sj5m", f"{ROOT}/data/raw/daily5y", f"{ROOT}/data/universe/pit_lists.csv", dt.date(2026, 12, 18)))
    cal = {d: i for i, (d, _) in enumerate(H.U.load_days(H.FIRST, dt.date(2025, 1, 2)))} if old else None
    by: dict = {}
    for d, s in load_universe(u, "A"):
        by.setdefault(s, set()).add(d)
    return [(f"{a}/{s}_5m_sj.json", f"{b}/{s}_1d_5y.json", s, end, ds, cal) for s, ds in sorted(by.items())
            if os.path.exists(f"{a}/{s}_5m_sj.json") and os.path.exists(f"{b}/{s}_1d_5y.json")]


def collect(old: bool, jobs: int = 2) -> list:
    with Pool(jobs) as p:
        return [r for x in p.imap_unordered(one, todo(old), chunksize=4) for r in x]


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
    ap.add_argument("--old", action="store_true", help="2020-04～2024-12 的舊資料，另外和最近兩年合併")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    new = load_universe(f"{ROOT}/data/universe/pit_lists.csv", "A")
    if a.old:
        old = load_universe(H.LISTS, "A")
        if not os.path.exists(a.cache):
            r0 = collect(True), collect(False)
            with open(a.cache, "wb") as f:
                pickle.dump(r0, f)
        with open(a.cache, "rb") as f:
            r0 = pickle.load(f)
        x, y = attach([r for r in r0[0] if r["day"] >= H.START], old), attach(r0[1], new)
        t = "## 考題：2020-04～2024-12（沒看過的資料）\n\n" + report(x) + "\n## 最近兩年（同樣只用 20 天區間）\n\n" + report(y) + "\n## 兩段合併\n\n" + report(x + y)
    else:
        with open(a.cache, "rb") as f:
            t = report(attach(pickle.load(f), new))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(t + "\n")
    print(t)


if __name__ == "__main__":
    main()

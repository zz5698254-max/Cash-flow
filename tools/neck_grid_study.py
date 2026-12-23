"""每檔自己的等差線：大週期兩條頸線 → 在中間找最貼合 15 分 K 轉折的等分（使用者 12/23 的說法）。

使用者：區間不該每檔共用一個比例；區間是精確的一個點，再延伸去互動；先從大週期 K 抓兩條頸線，再細抓中間怎麼切；
線要經過頸線（不一定是最高最低，而是 15 分 K 碰觸最多次的地方），就算遷就等差也不能離太遠。
量化（看結果以前就定好；只用前一天以前的資料）：
  ADR＝這檔 20 天平均日振幅（價格）；線的半寬 tol＝0.08 ADR（至少 1 檔）：每檔自己的尺，沒有共用的百分比。
  大週期頸線：前 250 天 60 分 K 轉折，±tol 內個數最多的價位；昨收上方、下方 3 ADR 內各挑一條（各要 ≥5 個、相距 ≥1 ADR）。
              上方沒有（創高）就在下方挑相距 ≥1 ADR 的兩條，等差往上延伸。
  等差級數：兩條頸線之間切 k 等分，每格 0.25～1 ADR；挑「前 60 天 15 分 K 轉折落在線 ±tol 的比例，比隨機多最多」的 k（z 分數）。
  有頸線支持的線：±tol 裡 15 分 K 轉折的密度，至少是這段範圍平均的 1.5 倍（「不能離太遠」）。
對照：同樣級距但整組平移 1/4、1/2、3/4 格（線如果真的有意義，平移後應該變差）；最不貼合的 k。
  另外獨立的一組：每條線移到 ±1/4 格內 15 分 K 轉折最密的地方（snap，不硬守等差）。
檢定 A（線準不準）：當天第一次從下面碰到線，先回頭 0.25 ADR 還是先穿過 0.25 ADR。
檢定 B（進場）：二攻 RH＋RN、13:20 那根收盤出、成本 0.435%；區間＝線 ±tol（點），或相鄰兩條線之間（格）。
檢定 D（追查 A）：每次碰線記離昨收幾個 ADR、是不是開盤第一根，分組比較；等差線、平移的線各分「有支持／沒支持」，
  分得出是「剛好在等差上」有用，還是「轉折密」有用。再加「線上直接掛空單」：11:00 前第一次漲到線就成交（跳空過線的不做），
  停損＝線＋0.25 或 0.5 ADR，13:20 那根收盤出；一檔一天只做最先碰到的一條。
用法：python tools/neck_grid_study.py --out <報告>    # 沒有快取約 2～3 分鐘（data/raw/neck_rows.pkl、neck_touch.pkl）
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import os
import pickle
import sys
from bisect import bisect_left, bisect_right
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import review_rules_study as R  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402
import zone_width_study as W  # noqa: E402

TOL, SPAN, STEP = .08, 3.0, (.25, 1.0)


def cnt(ps: list, a: float, b: float) -> int:
    return bisect_right(ps, b) - bisect_left(ps, a)


def best(ps: list, lo: float, hi: float, tol: float) -> tuple[int, float] | None:
    """[lo, hi] 裡 ±tol 內轉折最多的價位（候選＝轉折價本身；同分取那一團的中間）。"""
    c = [(cnt(ps, p - tol, p + tol), p) for p in ps[bisect_left(ps, lo):bisect_right(ps, hi)]]
    if not c:
        return None
    m = max(n for n, _ in c)
    same = [p for n, p in c if n == m]
    return m, same[len(same) // 2]


def necks(p60: list, pc: float, adr: float) -> tuple[float, float, str] | None:
    tol = TOL * adr
    up, dn = best(p60, pc, pc + SPAN * adr, tol), best(p60, pc - SPAN * adr, pc, tol)
    if not dn or dn[0] < 5:
        return None
    if up and up[0] >= 5:
        if up[1] - dn[1] < adr:                                                  # 太近：下方那條改往下找
            dn = best(p60, pc - SPAN * adr, up[1] - adr, tol)
        return (dn[1], up[1], "夾住") if dn and dn[0] >= 5 else None
    c = [x for x in (best(p60, pc - SPAN * adr, dn[1] - adr, tol), best(p60, dn[1] + adr, pc, tol)) if x and x[0] >= 5]
    if not c:
        return None
    a, b = sorted((dn[1], max(c)[1]))
    return a, b, "創高"


def fit(p15: list, a: float, b: float, adr: float) -> list[tuple[float, int]]:
    """[(z 分數, k)]，由貼合到不貼合。只算兩條頸線以內、扣掉頸線本身那兩團（每個 k 都有，沒有鑑別力）。"""
    tol, out = TOL * adr, []
    n = cnt(p15, a + tol, b - tol)
    for k in range(2, int((b - a) / (STEP[0] * adr)) + 1):
        s = (b - a) / k
        if s > STEP[1] * adr or n < 10:
            continue
        hit = sum(cnt(p15, a + i * s - tol, a + i * s + tol) for i in range(1, k))
        q = min(.99, (k - 1) * 2 * tol / (b - a - 2 * tol))
        out.append(((hit - n * q) / math.sqrt(n * q * (1 - q)), k))
    return sorted(out, reverse=True)


def lines(a: float, step: float, pc: float, adr: float, shift: float = 0) -> list[float]:
    i0, i1 = math.ceil((pc - SPAN * adr - a) / step), math.floor((pc + SPAN * adr - a) / step)
    return [a + (i + shift) * step for i in range(i0, i1 + 1)]


def touch(bars: list, pc: float, x: float, adr: float, tol: float) -> int | None:
    """第一次從下面碰到線：1＝先回頭 0.25 ADR、0＝先穿過；同一根兩邊都到算穿過；沒碰到或沒結果＝None。"""
    d, on = .25 * adr, False
    for i, b in enumerate(bars):
        ref = bars[i - 1].close if i else pc
        new = not on and ref < x - tol <= b.high
        if not on and not new:
            continue
        on = True
        if b.high >= x + d:
            return 0
        if not new and b.low <= x - d:
            return 1
    return None


def plan(p60: list, p15: list, pc: float, adr: float) -> dict | None:
    nk = necks(p60, pc, adr)
    f = nk and fit(p15, nk[0], nk[1], adr)
    if not f:
        return None
    a, b, how = nk
    s, tol = (b - a) / f[0][1], max(TOL * adr, I.tick(pc))
    ls = lines(a, s, pc, adr)
    lo, hi = ls[0] - s / 2, ls[-1] + s / 2
    dens = cnt(p15, lo, hi) / (hi - lo) * 2 * tol
    sup = [x for x in ls if cnt(p15, x - tol, x + tol) >= max(3, 1.5 * dens)]
    sn = sorted({(best(p15, x - s / 4, x + s / 4, tol) or (0, x))[1] for x in ls})
    w = (b - a) / f[-1][1]
    return {"a": a, "b": b, "how": how, "k": f[0][1], "z": f[0][0], "step": s, "tol": tol, "need": max(3, 1.5 * dens),
            "sets": {"best": ls, "sup": sup, "nosup": [x for x in ls if x not in sup], "snap": sn,
                     "sh25": lines(a, s, pc, adr, .25), "sh50": lines(a, s, pc, adr, .5), "sh75": lines(a, s, pc, adr, .75),
                     **({"worst": lines(a, w, pc, adr)} if len(f) > 1 else {})}}


def limit_short(bars: list, pc: float, ls: list, stop_d: float) -> tuple | None:
    """線上掛空單：11:00 前第一根漲到線的 5 分 K，成交在線（取整檔）；開盤就在線上方的那條不做。成交那根也算停損。"""
    for i, b in enumerate(bars):
        if I.minute_of(b) >= 120:
            return None
        ref = bars[i - 1].close if i else pc
        hit = [x for x in ls if ref < x and b.open < x and b.high > x]
        if hit:
            x = I.ceil_tick(min(hit))
            if b.high <= x:                                                      # 要穿過才算排得到
                continue
            st = I.ceil_tick(x + stop_d)
            if b.high >= st:
                return x, Z.net_ret(x, st + I.tick(st), -1), True
            if i + 1 >= len(bars):
                return None
            px, _, why = Z.run_exit(bars, i + 1, -1, st, None, "hold")
            return x, Z.net_ret(x, px, -1), why == "stop"
    return None


def day2(c, zs) -> dict:
    """檢定 D：每次碰線的（組, 有沒有支持, 結果, 離昨收幾個 ADR, 是不是第一根），和線上掛空單。"""
    h = c.hist
    try:
        if h[-1].close / h[-2].close - 1 < .03 or ZT.trapped(ZT.overhead(h)) or len(c.bars) < 3 or "long" not in W.REC:
            return {}
        pc = c.prev_close
        adr = sum((x.high - x.low) / x.close for x in h[-20:]) / 20 * pc
        s, _, b = W.REC["short"]
        z, a2, b2 = W.REC["long"]
        p15 = s.prices(max(0, b - 60), b)
        p = plan(z.prices(a2, b2), p15, pc, adr)
        if not p:
            return {}
        tol, t, lim = p["tol"], [], {}
        for g, ks in (("grid", ["best"]), ("shift", ["sh25", "sh50", "sh75"])):
            for k in ks:
                by = {True: [], False: []}
                for x in p["sets"][k]:
                    by[cnt(p15, x - tol, x + tol) >= p["need"]].append(x)
                for w, ls in by.items():
                    for x in ls:
                        o = touch(c.bars, pc, x, adr, tol)
                        if o is not None:
                            t.append((g, w, o, (x - pc) / adr, c.bars[0].high >= x - tol))
                    for d in (.25, .5):
                        y = limit_short(c.bars, pc, ls, d * adr)
                        if y:
                            lim.setdefault((g, w, d), []).append(y[1:])
        return {"t": t, "lim": lim, "adr": adr / pc}
    finally:
        W.REC.pop("long", None)


def pack(c, zs) -> dict | None:
    e = B.second_entry(c, zs)
    t = T.trade(c, e) if e else None
    return t and {"ret": t["ret"], "stop": t["why"] == "stop", "risk": t["stop"] / t["entry"] - 1, "i": t["i_sig"]}


def day(c, zs) -> dict:
    h = c.hist
    try:
        if h[-1].close / h[-2].close - 1 < .03 or ZT.trapped(ZT.overhead(h)) or len(c.bars) < 3 or "long" not in W.REC:
            return {}
        pc = c.prev_close
        adr = sum((x.high - x.low) / x.close for x in h[-20:]) / 20 * pc
        s, _, b = W.REC["short"]
        z, a2, b2 = W.REC["long"]
        p = plan(z.prices(a2, b2), s.prices(max(0, b - 60), b), pc, adr)
        out: dict = {"now": pack(c, zs), "adr": adr / pc, "ok": p is not None}
        if p:
            tol = p["tol"]
            out.update({k: p[k] for k in ("how", "k", "z")}, step=p["step"] / pc)
            for k, ls in p["sets"].items():
                out["t_" + k] = [r for x in ls if (r := touch(c.bars, pc, x, adr, tol)) is not None]
                out["p_" + k] = pack(c, [(x - tol, x + tol, 9, "線") for x in ls])
            out["t_neck"] = [r for x in (p["a"], p["b"]) if (r := touch(c.bars, pc, x, adr, tol)) is not None]
            for k in ("best", "sh50", "snap"):
                ls = p["sets"][k]
                out["c_" + k] = pack(c, [(x, y, 9, "格") for x, y in zip(ls, ls[1:])])
        return out
    finally:
        W.REC.pop("long", None)


def one(job):
    L._Zones = W.Rec
    W.REC.clear()
    return [{k: r[k] for k in ("day", "sym", "prev", "r")} for r in L.collect_one(job) if r["r"]]


def collect(end: dt.date, jobs: int = 2, only: set | None = None, fn=day) -> list:
    by: dict = {}
    for d, s in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"):
        if not only or s in only:
            by.setdefault(s, set()).add(d)
    p = lambda s: (f"{B.ROOT}/data/raw/sj5m/{s}_5m_sj.json", f"{B.ROOT}/data/raw/daily5y/{s}_1d_5y.json")   # noqa: E731
    todo = [(*p(s), s, end, ds, fn) for s, ds in sorted(by.items()) if all(map(os.path.exists, p(s)))]
    with Pool(jobs) as pool:
        rs = [r for x in pool.imap_unordered(one, todo, chunksize=4) for r in x]
    return sorted(rs, key=lambda r: (r["day"], r["sym"]))


NM = {"best": "**兩頸線＋最貼合的等分**", "sup": "　其中有頸線支持的線", "nosup": "　其中沒有支持的線", "snap": "每條線移到附近轉折最密處（不硬守等差）", "neck": "　只看那兩條大週期頸線",
      "sh": "對照：整組平移 1/4、1/2、3/4 格", "worst": "對照：最不貼合的等分", "now": "現行密集區（1.7%）"}
MID = dt.date(2026, 1, 1)


def med(v):
    return sorted(v)[len(v) // 2] if v else 0


def touches(rows: list, k: str) -> list:
    ks = ["sh25", "sh50", "sh75"] if k == "sh" else [k]
    return [(r["day"], float(x)) for r in rows for q in ks for x in r["r"].get("t_" + q, [])]


def trades(rows: list, k: str) -> list:
    ks = ["p_sh25", "p_sh50", "p_sh75"] if k == "p_sh" else [k]
    return [(r["day"], r["r"][q]) for r in rows for q in ks if r["r"].get(q)]


def hold_tab(rows: list) -> list[str]:
    base = touches(rows, "sh")
    o = ["| 線 | 碰到次數 | 先回頭（擋住） | 和平移對照的差（t） | 2025 年差 | 2026 年差 |", "|---" * 6 + "|"]
    for k in ("best", "neck", "sup", "nosup", "snap", "worst", "sh"):
        x = touches(rows, k)
        if len(x) < 20:
            continue
        d = [R.diff_t([y for y in x if f(y[0])], [y for y in base if f(y[0])]) for f in (lambda q: True, lambda q: q < MID, lambda q: q >= MID)]
        o.append(f"| {NM[k]} | {len(x)} | {sum(v for _, v in x) / len(x):.1%} | " + ("— | — | — |" if k == "sh" else f"{d[0][0]:+.1%}（{d[0][1]:.1f}） | {d[1][0]:+.1%} | {d[2][0]:+.1%} |"))
    return o + [""]


def trade_tab(rows: list) -> list[str]:
    o = ["| 區間 | 每筆淨 | 2025 年 | 2026 年 | 被停損 | 停損距離中位數 |", "|---" * 6 + "|"]
    for k, nm in [("now", NM["now"])] + [("p_" + k, "點：" + NM[k].strip("　")) for k in ("best", "sup", "nosup", "snap", "sh", "worst")] + \
            [("c_best", "格：相鄰兩條線之間"), ("c_snap", "格：移到轉折最密處的線之間"), ("c_sh50", "格：對照，平移半格")]:
        x = trades(rows, k)
        if len(x) < 20:
            continue
        s = [R.stat([(d, t["ret"]) for d, t in x if f(d)]) for f in (lambda q: True, lambda q: q < MID, lambda q: q >= MID)]
        o.append(f"| {nm} | {R.fmt(s[0])} | {s[1][1]:+.2%} | {s[2][1]:+.2%} | {sum(t['stop'] for _, t in x) / len(x):.0%} | {med([t['risk'] for _, t in x]):.1%} |")
    return o + [""]


def deep(rows: list) -> list[str]:
    al = [(r["day"], r["prev"], *x) for r in rows for x in r["r"]["t"]]
    o = ["## D. 追查：是等差有用，還是轉折密有用", "", "| 碰到的線 | 等差線・有支持 | 平移的線・有支持 | 等差線・沒支持 | 平移的線・沒支持 | 有支持 − 沒支持（t，兩種線合計） |", "|---" * 6 + "|"]
    dist = lambda a, b: (lambda x: a <= x[5] < b)                                # noqa: E731
    fs = [("全部", lambda x: True), ("2025 年", lambda x: x[0] < MID), ("2026 年", lambda x: x[0] >= MID), ("離昨收不到 0.25 ADR", dist(0, .25)), ("0.25～0.5 ADR", dist(.25, .5)), ("0.5～1 ADR", dist(.5, 1)),
          ("1 ADR 以上", dist(1, 9)), ("昨收以下的線（開低再漲上來）", dist(-9, 0)), ("盤中才碰到（不是開盤第一根）", lambda x: not x[6]), ("昨天漲停的", lambda x: x[1] >= .095)]
    for nm, f in fs:
        g = {(a, b): [(x[0], float(x[4])) for x in al if f(x) and x[2] == a and x[3] == b] for a in ("grid", "shift") for b in (True, False)}
        if min(map(len, g.values())) < 20:
            continue
        c = lambda k: f"{sum(v for _, v in g[k]) / len(g[k]):.1%}（{len(g[k])}）"    # noqa: E731,B023
        d = R.diff_t(g["grid", True] + g["shift", True], g["grid", False] + g["shift", False])
        o.append(f"| {nm} | {c(('grid', True))} | {c(('shift', True))} | {c(('grid', False))} | {c(('shift', False))} | {d[0]:+.1%}（{d[1]:.1f}） |")
    o += ["", "### 線上直接掛空單", "", f"0.25 ADR 的中位數是股價的 {med([r['r']['adr'] for r in rows]) / 4:.1%}。", "", "| 線 | 停損 | 每筆淨 | 2025 年 | 2026 年 | 被停損 |", "|---" * 6 + "|"]
    for a, b, nm in (("grid", True, "等差線・有支持"), ("shift", True, "平移的線・有支持"), ("grid", False, "等差線・沒支持"), ("shift", False, "平移的線・沒支持")):
        for d in (.25, .5):
            x = [(r["day"], *y) for r in rows for y in r["r"]["lim"].get((a, b, d), [])]
            s = [R.stat([(q[0], q[1]) for q in x if f(q[0])]) for f in (lambda q: True, lambda q: q < MID, lambda q: q >= MID)]
            o.append(f"| {nm} | {d} ADR | {R.fmt(s[0])} | {s[1][1]:+.2%} | {s[2][1]:+.2%} | {sum(q[2] for q in x) / len(x):.0%} |")
    return o + [""]


CONCLUSION = ("**結論（2026-12-23）**：\n"
              "1. 每檔的級距確實不同（中間八成 1.3%～4.5%），共用 1.7% 沒有根據，這點使用者說得對。\n"
              "2. 等差本身沒有額外作用：線落在 15 分 K 轉折密集處，等差線擋住 59.1%、隨便平移的線 58.2%，幾乎一樣；沒落在密集處的都約 52%。\n"
              "3. 密集 vs 不密集表面差 7%（t 6.6），但大半和位置有關：昨收以下的線只差 1.4%，盤中才碰到的線 −0.6%；昨收以上的線差 3～9%。\n"
              "4. 換不成獲利：用線做二攻約 +0.01%（同一批現行密集區 +0.08%，t 0.9），線上直接掛空單 −0.19%～−0.62%。正式畫法不改。\n"
              "5. 限制：這是程式版的「兩條頸線＋等分」，不等於使用者肉眼畫的；6,777 個股票日裡有 2,944 個畫不出兩條頸線，沒測到。")


def report(rows: list) -> str:
    ok = [r for r in rows if r["r"]["ok"]]
    lim = [r for r in ok if r["prev"] >= .095]
    st = sorted(r["r"]["step"] for r in ok)
    o = ["# 每檔自己的等差線：大週期兩條頸線＋最貼合的等分", "", f"期間 {rows[0]['day']}～{rows[-1]['day']}，{len(rows)} 個股票日，畫得出兩條頸線的 {len(ok)}（創高、上方沒頸線的 {sum(r['r']['how'] == '創高' for r in ok)}）。規則見 `tools/neck_grid_study.py` 開頭；t 以日期分群。",
         f"選出來的級距占股價：中位數 {med(st):.1%}，中間八成 {st[len(st) // 10]:.1%}～{st[len(st) * 9 // 10]:.1%}（以前每檔都是 1.7%）。", "", CONCLUSION, "",
         "## A. 線準不準：從下面碰到以後先回頭還是先穿過", ""] + hold_tab(ok)
    z = [r for r in ok if r["r"]["z"] >= 3]
    o += [f"### 只看貼合度高的（z ≥3，{len(z)} 個股票日）", ""] + hold_tab(z)
    o += ["## B. 拿來做二攻（同一批股票日）", ""] + trade_tab(ok) + ["### 貼合度高的（z ≥3）", ""] + trade_tab(z) + ["### 昨天漲停的", ""] + trade_tab(lim)
    o += ["## C. 現行訊號出現時，附近有沒有有支持的等差線也出訊號", "", "| | 每筆淨 |", "|---|---|"]
    g = [[(r["day"], r["r"]["now"]["ret"]) for r in ok if r["r"]["now"] and bool(r["r"]["p_sup"] and r["r"]["p_sup"]["i"] <= r["r"]["now"]["i"]) == w] for w in (True, False)]
    d = R.diff_t(*g)
    return "\n".join(o + [f"| 也有 | {R.fmt(R.stat(g[0]))} |", f"| 沒有 | {R.fmt(R.stat(g[1]))} |", "", f"差 {d[0]:+.2%}（t {d[1]:.1f}）"]) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--cache", default=f"{B.ROOT}/data/raw/neck_rows.pkl")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if not os.path.exists(a.cache):
        rows = collect(dt.date.fromisoformat(a.end))
        with open(a.cache, "wb") as f:
            pickle.dump(rows, f)
    with open(a.cache, "rb") as f:
        rows = pickle.load(f)
    c2 = a.cache.replace("neck_rows", "neck_touch")
    if not os.path.exists(c2):
        with open(c2 + ".tmp", "wb") as f:
            pickle.dump(collect(dt.date.fromisoformat(a.end), fn=day2), f)
        os.replace(c2 + ".tmp", c2)
    with open(c2, "rb") as f:
        t = report(rows) + "\n" + "\n".join(deep(pickle.load(f)))
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

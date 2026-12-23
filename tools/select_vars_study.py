"""選股／進場變數：量的變化、和大盤的強弱差、進場前有沒有大量（使用者 12/23）。

母體＝名單 A＋昨收 ≥50 元＋非套牢＋昨漲 ≥3%；二攻、盲空、成本都和正式版相同。
變數和切法在看結果以前就定好：每個變數照大小分 5 等份（漲停組筆數少，分 3 份），比最高份和最低份；
期間切成前半（找）、後半（驗）。合成分數只用前半挑變數和方向，後半才算數。
盤中大盤：Yahoo 只有 60 天的大盤 5 分 K，改用市值最大的 60 檔（市值加權，含台積電）5 分 K 合成；報告裡附和加權指數日漲跌的對帳。
用法：python tools/select_vars_study.py --cache data/raw/vars_rows.pkl --out <報告>    # 沒有快取約 4 分鐘
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import pickle
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import review_rules_study as R  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
from market_data import load as _load  # noqa: E402

SJ, DY = f"{B.ROOT}/data/raw/sj5m", f"{B.ROOT}/data/raw/daily5y"
_VOL: dict = {}                                                                  # 日期 → 前 20 天每個時段的平均量（每檔換一次）


# ---------- 盤中大盤 ----------
def _closes(sym: str) -> tuple:
    out: dict = {}
    for b in _load(f"{SJ}/{sym}_5m_sj.json"):
        m = I.minute_of(b)
        if 0 <= m <= I.CONT_END:
            out.setdefault(b.time(8).date(), {})[m // 5] = b.close
    return sym, out


def blend(cl: dict, shares: dict) -> dict:
    """{日期: [每個 5 分 K 收盤時，市值加權、相對昨收的漲跌]}。某檔某根沒成交就沿用前一個價。"""
    num: dict = {}
    for s, days in cl.items():
        prev = None
        for d in sorted(days):
            if prev:
                w, p = prev * shares[s], prev
                n = num.setdefault(d, [[0.0, 0.0] for _ in range(54)])
                for k in range(54):
                    p = days[d].get(k, p)
                    n[k][0] += w * (p / prev - 1)
                    n[k][1] += w
            prev = days[d][max(days[d])]
    return {d: [a / b for a, b in n] for d, n in num.items()}


def market(top: int = 60, jobs: int = 2) -> dict:
    with open(f"{B.ROOT}/data/tw_profiles.json", encoding="utf-8") as f:
        pf = json.load(f)
    cap = {s: v["shares"] * _load(f"{DY}/{s}_1d_5y.json")[-1].close for s, v in pf.items()
           if v.get("shares") and os.path.exists(f"{SJ}/{s}_5m_sj.json") and os.path.exists(f"{DY}/{s}_1d_5y.json")}
    syms = sorted(cap, key=lambda s: -cap[s])[:top]
    with Pool(jobs) as p:
        cl = dict(p.imap_unordered(_closes, syms))
    return blend(cl, {s: pf[s]["shares"] for s in syms})


# ---------- 每個股票日 ----------
def big(bars: list, prof: dict, i: int, n: int) -> tuple:
    """到第 i 根（含）為止，n 根一組（1＝5 分 K、3＝15 分 K，要收完）的量 ÷ 前 20 天同時段平均：
    （整天到現在最大的倍數, 那一組是不是紅的, 最近 30 分鐘最大的倍數）。"""
    g = []
    for k in range(0, i + 2 - n, n):
        x = bars[k:k + n]
        base = sum(prof.get(I.minute_of(b), 0) for b in x)
        if base > 0:
            g.append((sum(b.volume for b in x) / base, x[-1].close >= x[0].open, k + n - 1))
    if not g:
        return None, None, None
    m = max(g)
    late = [a for a, _, e in g if e > i - 6]
    return m[0], m[1], max(late) if late else None


def day(c, zs) -> dict:
    h, bars, prof = c.hist, c.bars, _VOL.get(c.day)
    if not prof or len(bars) < 20:
        return {}
    v = [b.volume for b in h]
    out: dict = {"blind": Z.net_ret(bars[1].open, bars[-1].close, -1), "pd": h[-1].time(8).date(),
                 "vr20": v[-1] / (sum(v[-21:-1]) / 20) if sum(v[-21:-1]) else None, "vr1": v[-1] / v[-2] if v[-2] else None,
                 "gap": bars[0].open / c.prev_close - 1}
    e = B.second_entry(c, zs)
    t = T.trade(c, e) if e else None
    if t:
        i = t["i_sig"]
        cum = sum(prof.get(I.minute_of(b), 0) for b in bars[:i + 1])
        m5, red5, l5 = big(bars, prof, i, 1)
        m15, red15, _ = big(bars, prof, i, 3)
        avg = sum(b.volume for b in bars[:i]) / i if i else 0
        out.update(second=t["ret"], stop=t["why"] == "stop", slot=I.minute_of(bars[i]) // 5, p=bars[i].close / c.prev_close - 1,
                   cum=sum(b.volume for b in bars[:i + 1]) / cum if cum else None, m5=m5, red5=red5, l5=l5, m15=m15, red15=red15,
                   sig=bars[i].volume / avg if avg else None)
    return out


def one(job: tuple) -> list:
    raw = _load(job[0])
    L.load = lambda p: raw if p == job[0] else _load(p)
    _VOL.clear()
    days: dict = {}
    for b in raw:
        m = I.minute_of(b)
        if 0 <= m < I.CONT_END:
            days.setdefault(b.time(8).date(), {})[m] = b.volume
    ds = sorted(days)
    for k in range(20, len(ds)):
        acc: dict = {}
        for d in ds[k - 20:k]:
            for m, x in days[d].items():
                acc[m] = acc.get(m, 0) + x / 20
        _VOL[ds[k]] = acc
    return L.collect_one(job)


def collect(end: dt.date, jobs: int = 2) -> list:
    by: dict = {}
    for d, s in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"):
        by.setdefault(s, set()).add(d)
    todo = [(f"{SJ}/{s}_5m_sj.json", f"{DY}/{s}_1d_5y.json", s, end, ds, day) for s, ds in sorted(by.items())
            if os.path.exists(f"{SJ}/{s}_5m_sj.json") and os.path.exists(f"{DY}/{s}_1d_5y.json")]
    with Pool(jobs) as p:
        return [r for x in p.imap_unordered(one, todo, chunksize=4) for r in x if r["r"] and r["prev"] >= .03 and not r["trap"]]


def flat(rows: list, mk: dict, tw: list) -> list:
    """每筆攤平，加上大盤：my＝昨天大盤、ry＝昨天強弱差、mo＝大盤開盤、mn＝進場點大盤、rn＝進場點強弱差、mt＝大盤從開盤第一根到現在。"""
    ti = {b.time(8).date(): k for k, b in enumerate(tw)}
    out = []
    for r in rows:
        x = dict(r["r"], day=r["day"], sym=r["sym"], prev=r["prev"])
        k, m = ti.get(x["pd"]), mk.get(r["day"])
        x["my"] = tw[k].close / tw[k - 1].close - 1 if k else None
        x["ry"] = x["prev"] - x["my"] if k else None
        x["mo"] = m[0] if m else None
        if "second" in x and m:
            x["mn"], x["mt"] = m[x["slot"]], m[x["slot"]] - m[0]
            x["rn"] = x["p"] - x["mn"]
        out.append(x)
    return sorted(out, key=lambda x: (x["day"], x["sym"]))


PRE = [("vr20", "昨天量 ÷ 前 20 日均量", "x"), ("vr1", "昨天量 ÷ 前天量", "x"), ("prev", "昨天個股漲幅（對照）", "%"), ("my", "昨天大盤漲跌", "%"), ("ry", "昨天強弱差（個股−大盤）", "%"), ("mo", "大盤第一根 5 分 K 收盤漲跌", "%")]
ENT = [("mn", "進場點大盤漲跌", "%"), ("mt", "大盤從第一根到進場點的變化", "%"), ("p", "進場點個股漲跌（對照）", "%"), ("rn", "進場點強弱差（個股−大盤）", "%"),
       ("cum", "開盤到進場的累計量 ÷ 前 20 天同時段", "x"), ("m5", "進場前最大一根 5 分 K 量 ÷ 同時段均量", "x"), ("l5", "進場前 30 分鐘內最大一根 5 分 K（同上）", "x"),
       ("m15", "進場前最大一根 15 分 K 量 ÷ 同時段均量", "x"), ("sig", "訊號那根量 ÷ 當天前面每根平均", "x")]


def cuts(xs: list, n: int) -> list:
    v = sorted(xs)
    return [v[len(v) * k // n] for k in range(1, n)]


def bin_of(x: float, cs: list) -> int:
    return sum(x >= c for c in cs)


def q(rows: list, k: str, y: str, n: int, mid) -> dict | None:
    rs = [r for r in rows if r.get(k) is not None and y in r]
    if len(rs) < n * 20:
        return None
    cs = cuts([r[k] for r in rs], n)
    g = [[] for _ in range(n)]
    for r in rs:
        g[bin_of(r[k], cs)].append(r)
    pt = lambda x, f=lambda r: True: [(r["day"], r[y]) for r in x if f(r)]       # noqa: E731
    d = R.diff_t(pt(g[-1]), pt(g[0]))
    a, b = (R.diff_t(pt(g[-1], f), pt(g[0], f)) for f in (lambda r: r["day"] < mid, lambda r: r["day"] >= mid))
    return {"cs": cs, "g": [R.stat(pt(x)) for x in g], "d": d, "a": a, "b": b}


def tab(rows: list, vs: list, y: str, n: int, mid) -> list[str]:
    o = ["| 變數 | " + " | ".join(["最低份"] + [f"第 {i} 份" for i in range(2, n)] + ["最高份"]) + " | 最高−最低（t） | 前半（t） | 後半（t） |", "|---" * (n + 4) + "|"]
    for k, nm, u in vs:
        z = q(rows, k, y, n, mid)
        if not z:
            continue
        f = (lambda x: f"{x:+.1%}") if u == "%" else (lambda x: f"{x:.1f} 倍")
        lab = [f"<{f(z['cs'][0])}"] + [f"~{f(c)}" for c in z["cs"][1:]] + [f"≥{f(z['cs'][-1])}"]
        o.append(f"| {nm} | " + " | ".join(f"{l_}：{s[1]:+.2%}" for l_, s in zip(lab, z["g"])) + " | " + " | ".join(f"{z[w][0]:+.2%}（{z[w][1]:.1f}）" for w in ("d", "a", "b")) + " |")
    return o + [""]


def yesno(rows: list, mid) -> list[str]:
    """使用者問的「有沒有大量」：固定門檻。"""
    o = ["| 進場前有沒有大量 | 有：每筆淨 | 沒有：每筆淨 | 差（t） | 前半（t） | 後半（t） |", "|---" * 6 + "|"]
    fs = [(f"有一根 5 分 K ≥ 同時段均量 {k} 倍", lambda r, k=k: r["m5"] is not None and r["m5"] >= k) for k in (3, 5, 10)]
    fs += [(f"有一根 15 分 K ≥ 同時段均量 {k} 倍", lambda r, k=k: r["m15"] is not None and r["m15"] >= k) for k in (3, 5, 10)]
    fs += [("最大量那根 5 分 K 是紅的（≥3 倍才算）", lambda r: r["m5"] is not None and r["m5"] >= 3 and r["red5"]), ("最大量那根 5 分 K 是黑的（≥3 倍才算）", lambda r: r["m5"] is not None and r["m5"] >= 3 and not r["red5"])]
    s = [r for r in rows if "second" in r]
    for nm, f in fs:
        a, b = [(r["day"], r["second"]) for r in s if f(r)], [(r["day"], r["second"]) for r in s if not f(r)]
        d = [R.diff_t([x for x in a if g(x)], [x for x in b if g(x)]) for g in (lambda x: True, lambda x: x[0] < mid, lambda x: x[0] >= mid)]
        o.append(f"| {nm} | {R.fmt(R.stat(a))} | {R.fmt(R.stat(b))} | " + " | ".join(f"{x[0]:+.2%}（{x[1]:.1f}）" for x in d) + " |")
    return o + [""]


def score(rows: list, vs: list, y: str, mid, tmin: float = 1.5) -> list[str]:
    """前半挑 |t| ≥ tmin 的變數（用前半的分界），每個在好的那 2/5 加 1 分、壞的那 2/5 扣 1 分；後半驗證。"""
    tr = [r for r in rows if y in r and r["day"] < mid]
    te = [r for r in rows if y in r and r["day"] >= mid]
    use = []
    for k, nm, _ in vs:
        rs = [r for r in tr if r.get(k) is not None]
        cs = cuts([r[k] for r in rs], 5)
        g = [[(r["day"], r[y]) for r in rs if bin_of(r[k], cs) == b] for b in (0, 4)]
        t = R.diff_t(g[1], g[0])[1]
        if abs(t) >= tmin:
            use.append((k, nm, cs, 1 if t > 0 else -1))
    if not use:
        return [f"前半沒有任何變數的 t 絕對值到 {tmin}，湊不出分數。", ""]
    pts = lambda r: sum(s * ({0: -1, 1: -1, 3: 1, 4: 1}.get(bin_of(r[k], cs), 0)) for k, _, cs, s in use if r.get(k) is not None)   # noqa: E731
    o = ["前半挑到：" + "、".join(f"{nm}（{'高' if s > 0 else '低'}的好）" for _, nm, _, s in use) + "。", "", "| 分數 | 前半（挑變數用，不算數） | **後半（驗證）** |", "|---|---|---|"]
    for nm, f in (("＞0", lambda p: p > 0), ("0", lambda p: p == 0), ("＜0", lambda p: p < 0)):
        o.append(f"| {nm} | " + " | ".join(R.fmt(R.stat([(r["day"], r[y]) for r in x if f(pts(r))])) for x in (tr, te)) + " |")
    a, b = [(r["day"], r[y]) for r in te if pts(r) > 0], [(r["day"], r[y]) for r in te if pts(r) < 0]
    if min(len(a), len(b)) > 9:
        d = R.diff_t(a, b)
        o += ["", f"後半：高分減低分 {d[0]:+.2%}（t {d[1]:.1f}）"]
    return o + [""]


CONCLUSION = ("**結論（2026-12-23）**：15 個變數沒有一個過門檻（最大 t 1.8）。進場前有沒有 5／15 分 K 大量，沒有差別。比較像線索的是進場點強弱差：個股相對大盤還強時空（+0.34%）比已經弱於大盤時（−0.09%）好，t 1.8，"
              "但 2025 年只有 +0.03%。盲空前半挑出來的「昨量不要太大、昨天比大盤強」，到 2026 年驗證只剩 +0.11%（t 0.4）。不加進選股條件。合成大盤只是近似（和加權指數相關 0.94）。")


def report(rows: list, mk: dict, tw: list) -> str:
    ds = sorted({r["day"] for r in rows})
    mid = dt.date(2026, 1, 1)
    s, lim = [r for r in rows if "second" in r], [r for r in rows if r["prev"] >= .095]
    ti = {b.time(8).date(): k for k, b in enumerate(tw)}
    pr = [(mk[d][53], tw[ti[d]].close / tw[ti[d] - 1].close - 1) for d in mk if ti.get(d)]
    mx, my_ = (sum(p[i] for p in pr) / len(pr) for i in (0, 1))
    cor = sum((a - mx) * (b - my_) for a, b in pr) / math.sqrt(sum((a - mx) ** 2 for a, _ in pr) * sum((b - my_) ** 2 for _, b in pr))
    nv = len(PRE) + len(ENT)
    o = ["# 選股加上量、大盤強弱差、進場前大量", "", f"期間 {ds[0]}～{ds[-1]}，{len(rows)} 個股票日、二攻 {len(s)} 筆。規則見 `tools/select_vars_study.py` 開頭；t 以日期分群；前半＝2025 年底以前，後半＝2026 年。",
         f"一次看 {nv} 個變數，單一個要 t 絕對值約 3、而且前後半同方向才算數。", f"合成大盤和加權指數的日漲跌對帳：{len(pr)} 天，相關 {cor:.3f}，平均差 {sum(abs(a - b) for a, b in pr) / len(pr):.2%}。", "", CONCLUSION, "",
         "## ① 二攻：開盤前就知道的（選股）", ""] + tab(s, PRE, "second", 5, mid)
    o += ["## ② 二攻：進場那一刻才知道的", ""] + tab(s, ENT, "second", 5, mid) + ["### 進場前有沒有大量（固定門檻）", ""] + yesno(rows, mid)
    o += ["## ③ 二攻：只看昨天漲停的（分 3 份）", ""] + tab([r for r in lim if "second" in r], PRE + ENT, "second", 3, mid)
    o += ["## ④ 09:05 盲空：開盤前就知道的（筆數多，比較看得出選股好壞）", "", "全部：", ""] + tab(rows, PRE, "blind", 5, mid) + ["昨天漲停的：", ""] + tab(lim, PRE, "blind", 5, mid)
    o += ["## ⑤ 合成分數：前半挑變數，後半驗證", "", "二攻：", ""] + score(rows, PRE + ENT, "second", mid) + ["09:05 盲空：", ""] + score(rows, PRE, "blind", mid)
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--cache", default=f"{B.ROOT}/data/raw/vars_rows.pkl")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if not os.path.exists(a.cache):
        d = (market(), collect(dt.date.fromisoformat(a.end)))
        with open(a.cache, "wb") as f:
            pickle.dump(d, f)
    with open(a.cache, "rb") as f:
        mk, rows = pickle.load(f)
    tw = _load(f"{DY}/^TWII_1d_5y.json")
    t = report(flat(rows, mk, tw), mk, tw)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

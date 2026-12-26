"""2020-04～2024-12 沒看過的資料，驗前兩批理由的三條＋第三批的一條（門檻 12/24 寫死在 review_batch2_study.py、review_batch3.py 檔頭，這裡只照做）。

① 在四條均線下面或空頭排列才做（yours）：比不符合的差；② 開盤比大盤強 2% 以上：比其他好；③ 昨漲 5% 以上、今天已吐回一半：比其他差。t 絕對值 ≥2.4。
④ 還在 40 均上面的，比掉到 40 均下面一段的好，t ≥2.4；最多跌多少一併列。
母體同 list_age_study.py --old：名單 A、≥50 元、非套牢、昨漲 ≥3%、11:00 前二攻、13:20 出，只有 20 天區間；成本 2 折。
另外列每一年和昨漲分組的二攻本身，只看、不判（事前沒寫）。
  python tools/old_check.py --out <報告>              # 舊資料
  python tools/old_check.py --recent                  # 同一段程式跑最近兩年（扣掉排查過的），看程式對不對
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import history_ext as H  # noqa: E402
import intraday as I  # noqa: E402
import list_age_study as A  # noqa: E402
import long_second_study as L  # noqa: E402
import review_batch2_study as Q  # noqa: E402
import review_batch3 as T3  # noqa: E402
import review_rules_study as R  # noqa: E402
import sample_review as S  # noqa: E402
from market_data import fetch, load as _load  # noqa: E402

RULE = {nm: fn for nm, _, fn in Q.RULES}
TESTS = (("① 在四均下面或空頭排列才做", Q.yours, -1, 2.4),                        # 名稱、條件、事先說的方向、門檻
         ("② 開盤比大盤強 2% 以上", RULE["開盤比大盤強 2% 以上"], 1, 2.4),
         ("③ 昨漲 5% 以上、今天已吐回一半", RULE["昨漲 5% 以上，今天已吐回一半"], -1, 2.4))


def detail(c, zs) -> dict:
    z = [x for x in zs if x[3] != "長期"]
    return S.day_detail(c, z) if z and c.hist[-1].close / c.hist[-2].close - 1 >= .03 else {}


def one(job: tuple) -> dict:
    path, dpath, sym, end, uds, cal = job
    raw = _load(path)
    uds = A.usable(raw, uds, cal) if cal else uds
    if not uds:
        return {}
    L.load = lambda p: raw if p == path else _load(p)                            # 同一個檔不要讀兩次
    pre, cl, cur = {}, [], None
    for b in raw:
        if 0 <= I.minute_of(b) < I.CONT_END:
            d = b.time(8).date()
            if d != cur:
                pre[d], cur = cl[-45:], d
            cl.append(b.close)
    out = {}
    for r in L.collect_one((path, dpath, sym, end, uds, detail)):
        if r["r"] and not r["trap"]:
            v = r["r"]
            v.update(k=v["k"][-70:], pre=pre.get(r["day"], []), day=r["day"], sym=sym, chg=r["prev"], gap=r["gap"], ret=v["second"])
            out[S.sid(r["day"], sym)] = v
    return out


def build(old: bool, jobs: int = 2) -> dict:
    D: dict = {}
    with Pool(jobs) as p:
        for d in p.imap_unordered(one, A.todo(old), chunksize=4):
            D.update(d)
    tw = _load(fetch("^TWII", "10y", "1d", H.HIST))
    m0 = {b.time(8).date(): b.open / a.close - 1 for a, b in zip(tw, tw[1:])}
    for v in D.values():
        v["m0"] = m0.get(v["day"])
    return D


def verdict(d: float, t: float, sign: int, need: float) -> str:
    return "通過" if d * sign > 0 and abs(t) >= need else "沒過（方向相反）" if d * sign <= 0 else "沒過（方向對、t 不夠）"


def pt(vs) -> list:
    return [(v["day"], A.cheap(v["ret"])) for v in vs]


def line(nm: str, x: list, y: list, sign: int, need: float, mid) -> str:
    d, hs = R.diff_t(pt(x), pt(y)), []
    for w in (lambda v: v["day"] < mid, lambda v: v["day"] >= mid):
        hs.append(f"{R.diff_t(pt(filter(w, x)), pt(filter(w, y)))[0]:+.2%}")
    return f"| {nm} | {R.fmt(R.stat(pt(x)))} | {R.fmt(R.stat(pt(y)))} | {d[0]:+.2%}（{d[1]:.1f}） | {hs[0]} | {hs[1]} | {verdict(*d, sign, need)} |"


def report(D: dict) -> str:
    vs = sorted(D.values(), key=lambda v: (v["day"], v["sym"]))
    F = {id(v): Q.feats(v) for v in vs}
    mid = vs[len(vs) // 2]["day"]
    o = [f"期間 {vs[0]['day']}～{vs[-1]['day']}，前後半以 {mid} 為界；二攻 {len(vs)} 筆，沒有大盤開盤的 {sum(v['m0'] is None for v in vs)} 筆。", "",
         "| 條件 | 符合 | 不符合 | 差（t） | 前半差 | 後半差 | 照事先門檻 |", "|---" * 7 + "|"]
    for nm, fn, sign, need in TESTS:
        hit = {id(v) for v in vs if fn(v, F[id(v)])}
        o.append(line(nm, [v for v in vs if id(v) in hit], [v for v in vs if id(v) not in hit], sign, need, mid))
    G = [[v for v in vs if T3.place(v) == g] for g in range(3)]
    o += [line("④ 還在 40 均上面（不符合＝掉到下面一段）", G[2], G[0], 1, 2.4, mid), "",
          "| 位置 | 每筆（2 折） | 平均最多跌 | 跌 2.5% 以上 | 停損 |", "|---|---|---|---|---|"]
    for g in range(3):
        f = [T3.drop(v) for v in G[g]]
        o.append(f"| {T3.NAMES[g]} | {R.fmt(R.stat(pt(G[g])))} | {sum(f) / len(f):.2%} | {sum(x >= .025 for x in f) / len(f):.0%} | {sum(v['why'] == 'stop' for v in G[g]) / len(f):.0%} |")
    d = R.diff_t(*([(v["day"], T3.drop(v)) for v in G[g]] for g in (2, 0)))
    o += ["", f"最多跌多少，上面減下面一段：{d[0]:+.2%}（t {d[1]:.1f}）。", "", "| 只看、不判 | 每筆（2 折） | 每筆（不打折） |", "|---|---|---|"]
    ys = sorted({v["day"].year for v in vs})
    for nm, g in [("全部", vs)] + [(f"{y} 年", [v for v in vs if v["day"].year == y]) for y in ys] + [
            (n, [v for v in vs if a <= v["chg"] < b]) for n, a, b in (("昨漲 3～5%", .03, .05), ("昨漲 5～9.5%", .05, .095), ("昨天漲停", .095, 1))]:
        o.append(f"| {nm} | {R.fmt(R.stat(pt(g)))} | {sum(v['ret'] for v in g) / len(g):+.2%} |")
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recent", action="store_true")
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    cache = f"{H.HIST}/detail_{'recent' if a.recent else 'old'}.pkl"
    if a.rebuild or not os.path.exists(cache):
        D = build(not a.recent)
        with open(cache, "wb") as f:
            pickle.dump(D, f)
    with open(cache, "rb") as f:
        D = pickle.load(f)
    if a.recent:
        with open(S.OUT, encoding="utf-8") as f:
            seen = {r["id"] for r in json.load(f) if r["b"] != 3}
        D = {k: v for k, v in D.items() if k not in seen}
    else:
        D = {k: v for k, v in D.items() if v["day"] >= H.START}
    t = report(D)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

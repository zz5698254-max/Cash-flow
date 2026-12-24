"""樣本排查第二批（使用者 12/24 寫完）：新理由多半是 5 分 K 均線和日 K 的型態，量化後拿「沒抽到的」二攻訊號驗證。

第一批的理由和做法見 review_rules_study.py；這裡加上均線（10／20／30／40，跨日連續）、日 K（到前一天為止）、和大盤開盤的比較。
兩批排查過的 120 筆都不進驗證。條件只對照使用者的標籤調過，看驗證成績以前就寫死。成本以手續費 2 折（來回約 0.207%）為主。
  python tools/review_batch2_study.py --build          # 先算細節，快取 data/raw/review_detail2.pkl（約 2 分鐘）
  python tools/review_batch2_study.py --labels         # 只看標籤和條件對不對得上，不印任何報酬
  python tools/review_batch2_study.py --out <報告>
  python tools/review_batch2_study.py --coach          # 更新排查頁的歷史成績 validation/review/coach.json（兩批的條件一起、2 折）

2020-04～2024-12 的資料抓完後要驗的三件事（12/24 看到舊資料以前寫死，不要改）：同樣的母體（昨漲 ≥3%、非套牢、名單 A、二攻）、2 折成本，
①「yours」符合的比不符合的差；②開盤比大盤強 2% 以上的比其他好；③昨漲 5% 以上、今天已吐回一半的比其他差。同方向而且 t 絕對值 ≥2.4 才算通過；沒過就丟掉。
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import list_age_study as A  # noqa: E402
import long_second_study as L  # noqa: E402
import ma_study as MA  # noqa: E402
import review_rules_study as R  # noqa: E402
import sample_review as S  # noqa: E402
import sj_backtest as B  # noqa: E402
from market_data import fetch, load as _load  # noqa: E402

CACHE = f"{B.ROOT}/data/raw/review_detail2.pkl"
REV2 = f"{B.ROOT}/validation/review/reviews_batch2.json"
NO_MA = 13                                                                       # 最早寫的 13 筆，頁面還沒有均線、量也畫錯


def _one(job: tuple) -> dict:
    sym, want, pv = job
    p5 = f"{B.ROOT}/data/raw/sj5m/{sym}_5m_sj.json"
    raw = _load(p5)
    L.load = lambda p: raw if p == p5 else _load(p)                              # 同一個檔不要讀兩次
    pre, cl, cur = {}, [], None
    for b in raw:
        if 0 <= I.minute_of(b) < I.CONT_END:
            d = b.time(8).date()
            if d != cur:
                pre[d], cur = cl[-45:], d
            cl.append(b.close)
    out = {}
    for r in L.collect_one((p5, f"{B.ROOT}/data/raw/daily5y/{sym}_1d_5y.json", sym, max(want), pv, S.day_detail)):
        if r["day"] in want and r["r"]:
            v = r["r"]
            v.update(k=v["k"][-70:], pre=pre.get(r["day"], []))
            out[S.sid(r["day"], sym)] = v
    return out


def build(pop: list, jobs: int = 2) -> dict:
    udays = sorted({d for d, _ in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A")})
    want: dict = {}
    for r in pop:
        want.setdefault(r["sym"], set()).add(r["day"])
    js = [(s, w, {max(x for x in udays if x < d) for d in w}) for s, w in sorted(want.items())]
    got: dict = {}
    with Pool(jobs) as p:
        for d in p.imap_unordered(_one, js, chunksize=4):
            got.update(d)
    tw = _load(fetch("^TWII", "5y", "1d", f"{B.ROOT}/data/raw/daily5y"))
    m0 = {b.time(8).date(): b.open / a.close - 1 for a, b in zip(tw, tw[1:])}
    out, miss = {}, []
    for r in pop:
        k = S.sid(r["day"], r["sym"])
        if k not in got or abs(got[k]["second"] - r["r"]["second"]) > 1e-9:      # 和回測同一筆才用
            miss.append(k)
            continue
        out[k] = {**got[k], "day": r["day"], "sym": r["sym"], "chg": r["prev"], "gap": r["gap"], "m0": m0.get(r["day"]), "ret": got[k]["second"]}
    print("和快取對不上、剔除：", miss)
    assert len(miss) <= 5
    return out


def feats(v: dict) -> dict:
    """第一批的量，再加均線、日 K、大盤。k 的一列＝開高低收量，到前一天為止。"""
    f = R.feats(v)
    i, bars, k = v["i"], v["d"][:v["i"] + 1], v["k"]
    p = bars[-1][4]
    c = [x[3] for x in k]
    m = MA.mas(v["pre"], [b[4] for b in bars])
    full = m[40][0] is not None
    n = 0
    while full and n <= i and MA.bear(m, i - n):
        n += 1
    d5, d10, d20 = (sum(c[-w:]) / w for w in (5, 10, 20))
    y, hi = k[-1], max(b[2] for b in bars)
    ph, ph1 = max(x[1] for x in k[-21:-1]), max(x[1] for x in k[-20:])           # 到前天／到昨天為止 20 天的最高
    f.update(bull5=full and MA.bull(m, i), bear5=full and MA.bear(m, i), below5=full and MA.below_all(m, p, i), nbear=n,
             strong=c[-1] > d5 > d10 > d20 and c[-1] / d20 - 1 >= .10, high20=c[-1] >= max(c[-20:]), brk=y[2] > k[-2][1] and c[-1] > ph,
             fake=(hi > ph1 and p < ph1) or (c[-1] > ph and p < ph), offh=max(x[1] for x in k[-60:]) / p - 1, tolim=v["pc"] * 1.1 / p - 1,
             pull=hi / bars[0][1] - 1, trapy=p < y[2], give=-f["vspc"] / v["chg"], vsm=v["gap"] - v["m0"] if v["m0"] is not None else 0,
             passed=sum(z[0] > p and z[1] < hi for z in v["z"]))
    return f


def reviews2() -> dict:
    with open(REV2, encoding="utf-8") as f:
        return {r["id"]: r for r in json.load(f)}


# 看驗證成績以前就定好；次數是第二批第一次寫的理由
RULES = [
    ("碰回區間又收在它下面，沒有卡在相連的區間裡", "做 相信區間（27 次）", R.RULES[0][2]),
    ("收在四條均線全部下面", "四均下（9 次）", lambda v, f: f["below5"]),
    ("四條空頭排列，排好還不到 1 小時", "四均空頭發散不久（5 次）", lambda v, f: 1 <= f["nbear"] <= 12),
    ("沒收在四條下面、也不是空頭排列", "四均線多頭中（8 次）", lambda v, f: not f["below5"] and not f["nbear"]),
    ("日 K 多頭排列、比 20 日均高 10% 以上", "日K強勢（7 次）", lambda v, f: f["strong"]),
    ("昨天收在 20 天最高", "近日無高點、日線剛跳空突破", lambda v, f: f["high20"]),
    ("衝過前高又跌回來（今天或昨天突破 20 天高，現在在它下面）", "日線假突破訊號（3 次）", lambda v, f: f["fake"]),
    ("離 60 天最高 10% 以上", "日線有空頭趨勢、日線承壓（3 次）", lambda v, f: f["offh"] >= .10),
    ("離漲停 3% 以內", "離漲停太近、漲停為什麼還要做（2 次）", lambda v, f: f["tolim"] <= .03),
    ("開盤後先拉 3% 以上才轉下", "離開盤有一定拉升（2 次）", lambda v, f: f["pull"] >= .03),
    ("從日高下來已經跌過 2 個以上區間", "快速跌兩區後反彈一區不難", lambda v, f: f["passed"] >= 2),
    ("開盤比大盤弱 2% 以上", "開太低但比大盤弱很多（2 次）", lambda v, f: f["vsm"] <= -.02),
    ("開盤比大盤強 2% 以上", "比大盤強", lambda v, f: f["vsm"] >= .02),
    ("現價低於昨天最低", "昨日全套牢", lambda v, f: f["trapy"]),
    ("昨漲 5% 以上，今天已吐回一半", "昨日漲停後回吐、已跌到漲停起點", lambda v, f: v["chg"] >= .05 and f["give"] >= .5),
]


def yours(v: dict, f: dict) -> bool:
    """第二批整體的選法寫成一條：在四條均線下面（或空頭排列）就做，不然不做；離漲停 3% 以內不做。"""
    return f["tolim"] > .03 and (f["below5"] or f["nbear"] > 0)


def first(r: dict) -> dict:
    return r.get("first", r)                                                     # 看結果以前的選擇


def labels(D: dict, V: dict) -> str:
    """條件和標籤對不對得上；不碰報酬。"""
    F = {k: feats(D[k]) for k in V if k in D}
    al = [(v, feats(v)) for v in D.values()]
    o = []
    for nm, say, fn in RULES:
        words = [w for w in say.split("（")[0].split("、")]
        lab = [k for k in F if any(w in x for w in words for x in first(V[k])["pros"] + first(V[k])["cons"] + V[k]["pros"] + V[k]["cons"])]
        o.append(f"{nm}｜{say}｜標籤 {len(lab)} 筆中符合 {sum(fn(D[k], F[k]) for k in lab)}｜全部訊號符合 {sum(fn(v, f) for v, f in al) / len(al):.0%}")
    late = sorted(F, key=lambda k: V[k]["at"])[NO_MA:]
    for nm, ks in (("全部", list(F)), ("看得到均線以後寫的", late)):
        gs = [k for k in ks if first(V[k])["d"] != "maybe"]
        g = sum(first(V[k])["d"] == "go" for k in gs)
        o.append(f"整體選法（{nm}）和會進／不進一致 {sum(yours(D[k], F[k]) == (first(V[k])['d'] == 'go') for k in gs)}/{len(gs)}；全猜會進是 {g}/{len(gs)}；符合的占全部訊號 {sum(yours(v, f) for v, f in al) / len(al):.0%}")
    return "\n".join(o)


def report(D: dict, V1: dict, V2: dict, seen: set) -> str:
    F = {k: feats(v) for k, v in D.items()}
    rest = [k for k in D if k not in seen]
    pt = lambda ks: [(D[k]["day"], A.cheap(D[k]["ret"])) for k in ks]            # noqa: E731
    full = lambda ks: f"{sum(D[k]['ret'] for k in ks) / len(ks):+.2%}" if ks else "—"      # noqa: E731
    mid = sorted(D[k]["day"] for k in rest)[len(rest) // 2]
    o = ["# 樣本排查第二批：你的理由有沒有用", "", "手續費 2 折（來回約 0.207%），t 以日期分群。「差」和成本幾乎無關；不打折（0.435%）大約每筆再少 0.23%。",
         f"驗證用兩批都沒抽到的 {len(rest)} 筆（{min(D[k]['day'] for k in rest)}～{max(D[k]['day'] for k in rest)}）；全部都做：{R.fmt(R.stat(pt(rest)))}，不打折 {full(rest)}。", "",
         "## 你的選擇（用看結果以前的第一次選擇）", "", "| | 第一批 | 第二批 | 兩批合計 |", "|---|---|---|---|"]
    G = {n: {g: [k for k in V if k in D and first(V[k])["d"] == g] for g in ("go", "maybe", "skip")} for n, V in (("1", V1), ("2", V2), ("12", {**V1, **V2}))}
    for g, nm in (("go", "會進"), ("maybe", "猶豫"), ("skip", "不進")):
        o.append(f"| {nm} | " + " | ".join(R.fmt(R.stat(pt(G[n][g]))) for n in ("1", "2", "12")) + " |")
    dd = {n: R.diff_t(pt(G[n]["go"]), pt(G[n]["skip"])) for n in G}
    o.append("| 會進減不進（t） | " + " | ".join(f"{dd[n][0]:+.2%}（{dd[n][1]:.1f}）" for n in ("1", "2", "12")) + " |")
    o += ["", "## 每個理由，拿沒抽到的訊號驗證", "", "| 條件（訊號那根就看得到） | 你的說法 | 符合時 | 不符合時 | 差（t） | 前半段差 | 後半段差 |", "|---" * 7 + "|"]
    for nm, say, fn in RULES + [("合起來：在均線下面（或空頭排列）才做、離漲停 3% 以內不做", "你第二批的整體選法", yours)]:
        hit = {k for k in rest if fn(D[k], F[k])}
        x, y = [k for k in rest if k in hit], [k for k in rest if k not in hit]
        d, hs = R.diff_t(pt(x), pt(y)), []
        for w in (lambda k: D[k]["day"] < mid, lambda k: D[k]["day"] >= mid):
            p, q = pt(filter(w, x)), pt(filter(w, y))
            hs.append(f"{R.diff_t(p, q)[0]:+.2%}" if len(p) > 9 else "太少")
        o.append(f"| {nm} | {say} | {R.fmt(R.stat(pt(x)))} | {R.fmt(R.stat(pt(y)))} | {d[0]:+.2%}（{d[1]:.1f}） | {hs[0]} | {hs[1]} |")
    o += ["", f"一次看了 {len(RULES) + 1} 條，單看一條要 t 絕對值約 3 才算數。", "", "## 依昨天漲跌再分（整體選法）", "", "| 昨天 | 像你會做的 | 像你會跳過的 | 差（t） |", "|---|---|---|---|"]
    for nm, a, b in (("+3～5%", .03, .05), ("+5～9.5%", .05, .095), ("漲停", .095, 1)):
        ks = [k for k in rest if a <= D[k]["chg"] < b]
        x, y = pt([k for k in ks if yours(D[k], F[k])]), pt([k for k in ks if not yours(D[k], F[k])])
        d = R.diff_t(x, y)
        o.append(f"| {nm} | {R.fmt(R.stat(x))} | {R.fmt(R.stat(y))} | {d[0]:+.2%}（{d[1]:.1f}） |")
    return "\n".join(o) + "\n"


def coach(D: dict, seen: set) -> dict:
    """排查頁揭曉後的對照：兩批的條件合在一起，每筆只留差別最大的 4 條。"""
    F = {k: feats(v) for k, v in D.items()}
    rest = [k for k in D if k not in seen]
    st = lambda ks: R.stat([(D[k]["day"], A.cheap(D[k]["ret"])) for k in ks])    # noqa: E731
    fns = [(nm, fn) for nm, _, fn in R.RULES + RULES[1:]]                        # 第二批第一條和第一批第一條相同
    rules = []
    for nm, fn in fns:
        x, y = st([k for k in rest if fn(D[k], F[k])]), st([k for k in rest if not fn(D[k], F[k])])
        rules.append({"t": nm, "n": x[0], "m": round(x[1], 5), "w": round(x[3], 3), "o": round(y[1], 5)})
    al = st(rest)
    big = lambda i: -abs(rules[i]["m"] - rules[i]["o"])                          # noqa: E731
    return {"all": {"n": al[0], "m": round(al[1], 5), "w": round(al[3], 3)}, "rules": rules,
            "hit": {k: sorted((i for i, (_, fn) in enumerate(fns) if fn(D[k], F[k])), key=big)[:4] for k in sorted(seen) if k in D}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--labels", action="store_true")
    ap.add_argument("--coach", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.build or not os.path.exists(CACHE):
        with open(f"{B.ROOT}/data/raw/strong_rows.pkl", "rb") as f:
            D = build(S.population(pickle.load(f)))
        with open(CACHE, "wb") as f:
            pickle.dump(D, f)
        print(len(D), "筆")
    with open(CACHE, "rb") as f:
        D = pickle.load(f)
    if a.labels:
        return print(labels(D, reviews2()))
    with open(S.OUT, encoding="utf-8") as f:
        seen = {r["id"] for r in json.load(f)}
    if a.coach:
        with open(f"{B.ROOT}/validation/review/coach.json", "w", encoding="utf-8", newline="\n") as f:
            json.dump(coach(D, seen), f, ensure_ascii=False, separators=(",", ":"))
        return print("coach.json 已更新")
    t = report(D, R.reviews(), reviews2(), seen)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

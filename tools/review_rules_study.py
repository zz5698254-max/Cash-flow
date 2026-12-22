"""把使用者在樣本排查頁寫的理由（validation/review/reviews_batch1.json）量化，拿「沒抽到的」二攻訊號驗證。

母體同 sample_review.population（昨漲 ≥3%、非套牢、名單 A、二攻）；排查過的 60 筆只用來定義條件，驗證時整批剔除。
條件只用訊號那根（含）以前看得到的東西；p＝訊號那根收盤（下一根開盤進場）。
  python tools/review_rules_study.py --build          # 先算每筆的細節，快取 data/raw/review_detail.pkl（約 2 分鐘）
  python tools/review_rules_study.py --out <報告>
"""
from __future__ import annotations

import argparse
import json
import math
import os
import pickle
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import long_second_study as L  # noqa: E402
import sample_review as S  # noqa: E402
import sj_backtest as B  # noqa: E402

CACHE = f"{B.ROOT}/data/raw/review_detail.pkl"
REV = f"{B.ROOT}/validation/review/reviews_batch1.json"


def _one(job):
    sym, want, pv = job
    out = {}
    for r in L.collect_one((f"{B.ROOT}/data/raw/sj5m/{sym}_5m_sj.json", f"{B.ROOT}/data/raw/daily5y/{sym}_1d_5y.json", sym, max(want), pv, S.day_detail)):
        if r["day"] in want and r["r"]:
            v = r["r"]
            v["k"] = v["k"][-25:]
            out[S.sid(r["day"], sym)] = v
    return out


def build(pop: list, jobs: int = 2) -> dict:
    udays = sorted({d for d, _ in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A")})
    want: dict = {}
    for r in pop:
        want.setdefault(r["sym"], set()).add(r["day"])
    js = [(s, w, {max(x for x in udays if x < d) for d in w}) for s, w in sorted(want.items())]
    out = {}
    with Pool(jobs) as p:
        for d in p.imap_unordered(_one, js, chunksize=4):
            out.update(d)
    rows = {S.sid(r["day"], r["sym"]): r for r in pop}
    miss = sorted(k for k in rows if k not in out or abs(out[k]["second"] - rows[k]["r"]["second"]) > 1e-9)
    print("和快取對不上、剔除：", miss)
    assert len(miss) <= 5
    out = {k: v for k, v in out.items() if k in rows and k not in miss}
    for k, v in out.items():
        assert abs(v["second"] - rows[k]["r"]["second"]) < 1e-9
        v.update(day=rows[k]["day"], sym=rows[k]["sym"], chg=rows[k]["prev"], gap=rows[k]["gap"], ret=v["second"])
    return out


def feats(v: dict) -> dict:
    """訊號那根收盤時看得到的量。距離都除以 p。"""
    i, bars, zs = v["i"], v["d"][:v["i"] + 1], sorted(v["z"])
    p = bars[-1][4]
    hi, lo = max(b[2] for b in bars), min(b[3] for b in bars)
    j = max(range(i + 1), key=lambda k: bars[k][2])                              # 最早創今天最高的那根
    h = bars[j]
    up = min((z[0] for z in zs if z[0] > p), default=None)
    dn = max((z[1] for z in zs if z[1] < p), default=None)
    inz = [z for z in zs if z[0] <= p <= z[1]]
    top = min((z[1] for z in zs if z[1] >= p), default=None)
    pair = [(a, b) for a, b in zip(zs, zs[1:]) if b[0] - a[1] <= .005 * p and a[0] <= p <= b[1]]
    return {"in": bool(inz), "up": up / p - 1 if up else 9, "dn": 1 - dn / p if dn else 9, "top": top / p - 1 if top else 9, "pair": bool(pair),
            "both": bool(up and dn and up / p - 1 <= .01 and 1 - dn / p <= .01),
            "ush": (h[2] - max(h[1], h[4])) / (h[2] - h[3]) if h[2] > h[3] else 0, "ushp": (h[2] - max(h[1], h[4])) / p, "age": i - j,
            "off": hi / p - 1, "rng": (hi - lo) / v["pc"], "fromlow": p / lo - 1, "vsopen": p / bars[0][1] - 1, "vspc": p / v["pc"] - 1,
            "stop": v["st"] / p - 1, "hit": v["ty"] == "碰回區間", "hh": hi > max(x[1] for x in v["k"][-1:])}


def stat(xs: list) -> tuple:
    """平均、以日期分群的 t、勝率。xs：[(day, ret)]"""
    n = len(xs)
    if n < 2:
        return n, (xs[0][1] if xs else 0), 0, 0
    m = sum(r for _, r in xs) / n
    g: dict = {}
    for d, r in xs:
        g[d] = g.get(d, 0) + r - m
    se = math.sqrt(sum(x * x for x in g.values())) / n
    return n, m, m / se if se else 0, sum(r > 0 for _, r in xs) / n


def diff_t(a: list, b: list) -> tuple:
    """兩組平均差和它的 t（同一天的一起算群）。"""
    ma, mb = (sum(r for _, r in x) / len(x) for x in (a, b))
    g: dict = {}
    for d, r in a:
        g[d] = g.get(d, 0) + (r - ma) / len(a)
    for d, r in b:
        g[d] = g.get(d, 0) - (r - mb) / len(b)
    return ma - mb, (ma - mb) / math.sqrt(sum(x * x for x in g.values()))


def reviews() -> dict:
    with open(REV, encoding="utf-8") as f:
        return {r["id"]: r for r in json.load(f)}


# 條件在看驗證結果以前就定好（只看過 59 筆的文字和形狀）；想做的在前、不想做的在後
RULES = [
    ("乾淨反壓：碰回區間又收在它下面，沒有卡在相連的區間裡", "做 相信區間", lambda v, f: f["hit"] and not (f["in"] and f["pair"])),
    ("上面有套牢：碰回區間、而且離日高已有 2% 以上", "區間壓力加上方日內套牢", lambda v, f: f["hit"] and not f["in"] and f["off"] >= .02),
    ("卡在相連區間：收在區間內，上或下有相距 0.5% 內的另一個", "區間內不太想做／下撐上壓", lambda v, f: f["in"] and f["pair"]),
    ("收在任何一個區間內", "區間內不太想做（寬鬆版）", lambda v, f: f["in"]),
    ("沒碰回區間就轉下", "看K棒非明顯二攻", lambda v, f: not f["hit"]),
    ("日高那根是長上影（占全長 40% 以上、1% 以上）", "日高為前面5分k的長上影線", lambda v, f: f["ush"] >= .4 and f["ushp"] >= .01 and f["age"] >= 1),
    ("昨天漲停、今天開低", "開低昨漲停", lambda v, f: v["chg"] >= .095 and v["gap"] < 0),
    ("日內偏多：比開盤高 2% 以上、離日高 2% 以內", "日內多頭趨勢已成", lambda v, f: f["vsopen"] >= .02 and f["off"] <= .02),
    ("離上方區間 1.5% 以上", "離上區間太遠 位置沒優勢", lambda v, f: 1.5e-2 <= f["up"]),
    ("離日高已跌 5% 以上", "離日高殺的很多了", lambda v, f: f["off"] >= .05),
    ("早盤急殺：9:35 以前就離日高 4% 以上", "早盤跌太快", lambda v, f: v["i"] <= 6 and f["off"] >= .04),
    ("緩跌：日高在 8 根以前、沒碰回區間", "緩跌盤 量化誤判", lambda v, f: f["age"] >= 8 and not f["hit"]),
    ("今天震幅已達 5%", "震幅太大需要收斂", lambda v, f: f["rng"] >= .05),
    ("比昨收低 6% 以上", "看起來在跌停板附近", lambda v, f: f["vspc"] <= -.06),
]


def yours(v: dict, f: dict) -> bool:
    """把使用者整體的選法寫成一條：乾淨反壓、而且不是日內偏多。"""
    return RULES[0][2](v, f) and not RULES[7][2](v, f)


def fmt(s: tuple) -> str:
    return f"{s[0]} 筆 {s[1]:+.2%}（t {s[2]:.1f}、勝 {s[3]:.0%}）" if s[0] else "0 筆"


def report(D: dict, V: dict, seen: set) -> str:
    F = {k: feats(v) for k, v in D.items()}
    rest = [k for k in D if k not in seen]
    pt = lambda ks: [(D[k]["day"], D[k]["ret"]) for k in ks]                      # noqa: E731
    days = sorted(D[k]["day"] for k in rest)
    mid = days[len(days) // 2]
    o = ["# 樣本排查第一批：你的理由有沒有用", "", f"排查過 {len(V)} 筆；驗證用沒抽到的 {len(rest)} 筆（{days[0]}～{days[-1]}），已扣成本 0.435%，t 以日期分群。", "",
         f"驗證母體全部都做：{fmt(stat(pt(rest)))}", "", "## 你的選擇（排查過的）", ""]
    G = {g: [k for k in V if k in D and V[k].get("first", V[k])["d"] == g] for g in ("go", "maybe", "skip")}
    for g, n in (("go", "會進"), ("maybe", "猶豫"), ("skip", "不進")):
        o.append(f"- {n}：{fmt(stat(pt(G[g])))}")
    d = diff_t(pt(G["go"]), pt(G["skip"]))
    o += [f"- 會進減不進：{d[0]:+.2%}（t {d[1]:.1f}）", "", "（用第一次的選擇；看過結果才改的不算。）", "", "## 每個理由，拿沒抽到的訊號驗證", "",
          "| 條件（訊號那根就看得到） | 你的說法 | 符合時 | 不符合時 | 差（t） | 前半段差 | 後半段差 |", "|---" * 7 + "|"]
    for nm, say, fn in RULES + [("合起來：乾淨反壓、而且不是日內偏多", "你的整體選法", yours)]:
        A, N = [k for k in rest if fn(D[k], F[k])], [k for k in rest if not fn(D[k], F[k])]
        d = diff_t(pt(A), pt(N))
        hs = []
        for w in (lambda k: D[k]["day"] < mid, lambda k: D[k]["day"] >= mid):
            x, y = pt(filter(w, A)), pt(filter(w, N))
            hs.append(f"{diff_t(x, y)[0]:+.2%}" if len(x) > 9 else "太少")
        o.append(f"| {nm} | {say} | {fmt(stat(pt(A)))} | {fmt(stat(pt(N)))} | {d[0]:+.2%}（{d[1]:.1f}） | {hs[0]} | {hs[1]} |")
    lab = [k for k in V if k in D and V[k].get("first", V[k])["d"] != "maybe"]
    hit = sum(yours(D[k], F[k]) == (V[k].get("first", V[k])["d"] == "go") for k in lab)
    o += ["", f"「合起來」那條和你會進／不進的選擇一致 {hit}/{len(lab)}。一次看了 {len(RULES) + 1} 條，單看一條要 t 絕對值約 3 才算數。", "", "## 依昨天漲跌再分", "", "| 昨天 | 合起來符合 | 不符合 |", "|---|---|---|"]
    for nm, a, b in (("+3～5%", .03, .05), ("+5～9.5%", .05, .095), ("漲停", .095, 1)):
        ks = [k for k in rest if a <= D[k]["chg"] < b]
        o.append(f"| {nm} | {fmt(stat(pt([k for k in ks if yours(D[k], F[k])])))} | {fmt(stat(pt([k for k in ks if not yours(D[k], F[k])])))} |")
    return "\n".join(o) + "\n"


def coach(D: dict, seen: set, ids: list) -> dict:
    """頁面揭曉後的對照：每筆符合哪些條件、那些條件在沒抽到的訊號裡的成績。"""
    F = {k: feats(v) for k, v in D.items()}
    rest = [k for k in D if k not in seen]
    rules = []
    for nm, _, fn in RULES:
        a, b = [k for k in rest if fn(D[k], F[k])], [k for k in rest if not fn(D[k], F[k])]
        x, y = stat([(D[k]["day"], D[k]["ret"]) for k in a]), stat([(D[k]["day"], D[k]["ret"]) for k in b])
        rules.append({"t": nm, "n": x[0], "m": round(x[1], 5), "w": round(x[3], 3), "o": round(y[1], 5)})
    al = stat([(D[k]["day"], D[k]["ret"]) for k in rest])
    return {"all": {"n": al[0], "m": round(al[1], 5), "w": round(al[3], 3)}, "rules": rules,
            "hit": {k: [i for i, (_, _, fn) in enumerate(RULES) if fn(D[k], F[k])] for k in ids if k in D}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--coach", action="store_true", help="更新頁面用的 validation/review/coach.json")
    a = ap.parse_args(argv)
    if a.build or not os.path.exists(CACHE):
        with open(f"{B.ROOT}/data/raw/strong_rows.pkl", "rb") as f:
            D = build(S.population(pickle.load(f)))
        with open(CACHE, "wb") as f:
            pickle.dump(D, f)
    with open(CACHE, "rb") as f:
        D = pickle.load(f)
    with open(S.OUT, encoding="utf-8") as f:
        smp = json.load(f)
    seen = {r["id"] for r in smp}
    if a.coach:
        with open(f"{B.ROOT}/validation/review/coach.json", "w", encoding="utf-8", newline="\n") as f:
            json.dump(coach(D, seen, sorted(seen)), f, ensure_ascii=False, separators=(",", ":"))
        return print("coach.json 已更新")
    seen1 = {r["id"] for r in smp if r["b"] == 1}
    t = report(D, reviews(), seen1)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

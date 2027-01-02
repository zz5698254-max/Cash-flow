"""整個族群今天排第幾強（使用者 2027-01-02：當日第二強）。lab_group 看的是「自己在族群裡排第幾」，這支看的是「自己那個族群在全部族群裡排第幾」。

兩種分法，都只用當時以前的資料：
  i＝官方產業別（現在的分類，合併上市、上櫃同名的；「其他」「電子工業」不算族群），至少 5 檔
  k＝自動分群：每個月初，用上個月底以前 60 個交易日扣掉大盤的漲跌，平均相關 ≥0.30 的併成一群（average linkage），至少 4 檔。比官方產業細，像記憶體、散熱
族群強弱＝群裡每檔對昨收漲跌的平均（永豐 5 分 K 每天都有的約 526 檔，2024-12 起）；昨天的族群排名用全市場日 K（2020 起，只有官方產業）

想法檔用法：import lab_sector as S；S.need("<版本>")；S.rank(c, "i") → (由強到弱第幾名, 由弱到強第幾名, 共幾群, 這群平均漲跌)，只給到 c.i 那根收完；S.yrank(c) 一樣但是看昨天

  python tools/lab_sector.py build          # 先有 lab_group.py bars；約 1 分鐘
  python tools/lab_sector.py show 2025-03   # 看那個月怎麼分群
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
import os
import pickle
import sys
from multiprocessing import Pool
from operator import mul

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lab as L  # noqa: E402
import lab_group as G  # noqa: E402

OUT = f"{G.OUT}/sector"
SAME, MIN, MINK = .30, {"i": 5, "k": 4}, 6
JOIN = {"其他電子類": "其他電子業", "數位雲端類": "數位雲端", "綠能環保類": "綠能環保", "化學生技醫療": "生技醫療業", "居家生活類": "居家生活"}
NOT = {"其他", "電子工業", "創新板股票", "創新版股票", None}


def version() -> str:
    with open(__file__, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()[:8]


def need(v: str) -> None:
    if v != version():
        raise SystemExit(f"lab_sector.py 改過了（現在 {version()}，想法檔要 {v}）")


def industry() -> dict:
    return {s: JOIN.get(x, x) for s, x in G.industries().items() if x not in NOT}


def merge(U: dict, same: float = SAME) -> list:
    """{代號: 單位向量} → 分群 [[代號, …]]，兩群之間的平均相關 ≥same 就併。"""
    K = sorted(U)
    n = len(K)
    M = [[0.] * n for _ in K]
    for a in range(n):
        x = U[K[a]]
        for b in range(a + 1, n):
            M[a][b] = M[b][a] = sum(map(mul, x, U[K[b]]))
    live, mem = set(range(n)), {a: [K[a]] for a in range(n)}

    def top(a: int) -> tuple:
        r = M[a]
        return max(((r[b], b) for b in live if b != a), default=(-1., -1))
    best = {a: top(a) for a in live}
    while len(live) > 1:
        a = max(live, key=lambda q: best[q][0])
        v, b = best[a]
        if v < same:
            break
        na, nb = len(mem[a]), len(mem[b])
        live.discard(b)
        del best[b]
        for q in live:
            if q != a:
                M[a][q] = M[q][a] = (na * M[a][q] + nb * M[b][q]) / (na + nb)
        mem[a] += mem.pop(b)
        for q in live:
            if q == a or best[q][1] in (a, b):
                best[q] = top(q)
            elif M[q][a] > best[q][0]:
                best[q] = (M[q][a], a)
    return [sorted(mem[a]) for a in live]


def order(mean: dict) -> dict:
    """{群: 平均} → {群: (由強到弱第幾名, 由弱到強第幾名, 共幾群, 平均)}"""
    z = sorted(mean, key=lambda g: (-mean[g], str(g)))
    return {g: (k + 1, len(z) - k, len(z), mean[g]) for k, g in enumerate(z)}


def table(ok: dict, grp: dict, least: int) -> list:
    """ok＝{代號: (昨收, lab_group 的分 K)}、grp＝{代號: 群} → 每根收完的 order；群不夠大、群數不夠就是空的"""
    T: dict = {}
    for s in ok:
        if grp.get(s) is not None:
            T.setdefault(grp[s], []).append(ok[s])
    T = {g: x for g, x in T.items() if len(x) >= least}
    if len(T) < MINK:
        return [{}] * G.SLOTS
    return [order({g: sum(b[1][i] / q - 1 for q, b in x) / len(x) for g, x in T.items()}) for i in range(G.SLOTS)]


def groups_of(job: tuple) -> tuple:
    m, U = job
    return m, {s: k for k, g in enumerate(x for x in merge(U) if len(x) >= MIN["k"]) for s in g}


def month(job: tuple) -> list:
    path, grp, ind, D = job
    with open(path, "rb") as f:
        B = pickle.load(f)
    out = []
    for d, X in B.items():
        with open(f"{L.ROOT}/data/raw/mkt_daily/{D[D.index(d.isoformat()) - 1]}.json", encoding="utf-8") as f:
            pc = {s: v[1] for s, v in json.load(f).items() if v[1]}
        ok = {s: (pc[s], b) for s, b in X.items() if s in pc and abs(b[0] / pc[s] - 1) <= .105}
        i = {s: ind.get(s.split(".")[0]) for s in ok}
        out.append((d, {"i": ({s: g for s, g in i.items() if g}, table(ok, i, MIN["i"])), "k": ({s: grp[s] for s in ok if s in grp}, table(ok, grp, MIN["k"]))}))
    return out


def build() -> None:
    days, C = G.market()
    R, m = G.returns(days, C)
    ind, paths = industry(), sorted(glob.glob(f"{G.OUT}/bars_*.pkl"))
    mins = {os.path.basename(p).split("_5m_")[0] for p in glob.glob(f"{L.ROOT}/data/raw/sj5m/*_5m_sj.json")}
    jobs = []
    for p in paths:
        k = os.path.basename(p)[5:-4]
        y, mo = map(int, k.split("-"))
        u = max(j for j, d in enumerate(days) if d < dt.date(y, mo, 1))         # 上個月底
        jobs.append((k, {s: v for s in mins if s in R and sum(q in C[s] for q in range(u - G.LOOK, u + 1)) >= G.LOOK - 3 and (v := G.unit(R[s], m, u))}))
    Y: dict = {g: {} for g in "ABC"}
    liq = {s: sorted(x) for s, x in C.items()}
    for u in range(21, len(days)):
        g = L.gate_of(days[u])
        if not g:
            continue
        T: dict = {}
        for s in liq:
            x, q = C[s], ind.get(s.split(".")[0])
            if q and u - 1 in x and u - 2 in x and sum(x[k][1] for k in range(u - 20, u) if k in x) / 20 >= G.MINV:
                T.setdefault(q, []).append(R[s][u - 1])
        T = {q: v for q, v in T.items() if len(v) >= MIN["i"]}
        Y[g][days[u]] = order({q: sum(v) / len(v) for q, v in T.items()}) if len(T) >= MINK else {}
    D = sorted(os.path.basename(p)[:10] for p in glob.glob(f"{L.ROOT}/data/raw/mkt_daily/20*.json") if os.path.getsize(p) > 50)
    O: dict = {g: {"v": version(), "x": {}, "y": Y[g], "ind": ind} for g in "ABC"}
    with Pool(L.JOBS) as p:
        K = dict(p.imap_unordered(groups_of, jobs))
        for x in p.imap_unordered(month, [(f"{G.OUT}/bars_{k}.pkl", K[k], ind, D) for k, _ in jobs]):
            for d, v in x:
                if (g := L.gate_of(d)):
                    O[g]["x"][d] = v
    os.makedirs(OUT, exist_ok=True)
    for g, x in O.items():
        with open(f"{OUT}/{g}.pkl", "wb") as f:
            pickle.dump(x, f, protocol=5)
        print(g, len(x["x"]), "天有盤中；昨天的", len(x["y"]), "天")
    with open(f"{OUT}/groups.pkl", "wb") as f:
        pickle.dump(K, f)


_D: dict = {}


def _load(day) -> dict:
    g = L.gate_of(day)
    if g not in _D:
        with open(f"{OUT}/{g}.pkl", "rb") as f:
            _D[g] = pickle.load(f)
        if _D[g]["v"] != version():
            raise SystemExit("先跑 python tools/lab_sector.py build")
    return _D[g]


def rank(c, kind: str) -> tuple | None:
    v = _load(c.day)["x"].get(c.day)
    if not v or c.i >= G.SLOTS:
        return None
    return v[kind][1][c.i].get(v[kind][0].get(c.sym))


def yrank(c) -> tuple | None:
    D = _load(c.day)
    return D["y"].get(c.day, {}).get(D["ind"].get(c.sym.split(".")[0]))


def show(m: str) -> None:
    with open(f"{OUT}/groups.pkl", "rb") as f:
        K = pickle.load(f)[m]
    with open(G.INFO, encoding="utf-8") as f:
        nm = {x["stock_id"]: x["stock_name"] for x in json.load(f)["data"]}
    T: dict = {}
    for s, g in K.items():
        T.setdefault(g, []).append(nm.get(s.split(".")[0], s))
    print(m, len(T), "群，共", len(K), "檔")
    for x in sorted(T.values(), key=len, reverse=True):
        print(f"  {len(x):3} 檔", "、".join(x[:12]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a == ["build"]:
        build()
    elif a[:1] == ["show"] and len(a) == 2:
        show(a[1])
    else:
        print(__doc__)

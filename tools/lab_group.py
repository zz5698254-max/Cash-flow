"""實驗室的族群強弱資料（使用者 2027-01-02：空族群第二弱、看族群強弱做主判斷）。lab.py 一次只看得到一檔，這支先把「同一天同族群其他股票」算好給想法檔查。

族群怎麼分（都只用當時已經知道的，不用概念股標籤：那是現在貼的，會偷看）
  c＝連動群：昨天以前 60 個交易日，扣掉全市場平均後的漲跌和它最像的 8 檔（相關 ≥0.3，不到 3 檔就沒有族群）。每天重算
  i＝官方產業別（FinMind TaiwanStockInfo，現在的分類；產業別很少變，但還是標一下）
兩份資料
  日：全市場（上市＋上櫃普通股，20 日平均成交值 ≥5,000 萬），2020 起每天都有 → 昨天的族群強弱
  盤中：永豐 5 分 K 每天都有的約 526 檔，**只有 2024-12 以後**；以前的分 K 只抓大漲股附近的日子，同族群有沒有資料本身就是偷看，所以一律沒有（at 回 None）
想法檔用法：import lab_group as G；G.need("<版本>")；f＝G.at(c)（只給到 c.i 這根收完為止的）→ None 或 dict；G.yday(c) → None 或 dict

  python tools/lab_group.py bars     # 1. 分 K 整理成每月一檔
  python tools/lab_group.py peers    # 2. 每天每檔的連動群＋昨天的族群強弱
  python tools/lab_group.py feats    # 3. 每根 K 的族群強弱
  python tools/lab_group.py show 2344.TW 2026-06-10   # 看一檔那天的族群
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
import math
import os
import pickle
import sys
from array import array
from multiprocessing import Pool
from operator import mul

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lab as L  # noqa: E402

OUT = f"{L.ROOT}/data/raw/nightly/lab_group"
INFO = f"{L.ROOT}/data/raw/nightly/stock_info.json"
SINCE, LOOK, K, MINC, MINN, MINV, SLOTS = dt.date(2024, 12, 1), 60, 8, .3, 3, 5e7, 43
F = ("n", "mean", "up3", "lock", "top", "topoff", "above", "below", "breadth", "weak", "fromopen", "last6", "gap")
"""族群其他檔（不含自己）：n 檔數、mean 平均漲跌（對昨收）、up3 漲 ≥3% 的檔數、lock 鎖在漲停的檔數、top 最強那檔漲跌、topoff 最強那檔離它今天高點、above 比自己強的檔數、below 比自己弱的檔數、
breadth 上漲的比例、weak 在自己均價以下的比例、fromopen 平均離開盤、last6 平均最近 30 分、gap 平均開盤跳空"""


def version() -> str:
    with open(__file__, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()[:8]


def need(v: str) -> None:
    if v != version():
        raise SystemExit(f"lab_group.py 改過了（現在 {version()}，想法檔要 {v}）")


# ---------- 1. 分 K ----------

def bars_one(path: str) -> tuple:
    """每天：(開盤, 收盤×43 根, 到目前最高×43, 收盤÷均價−1 ×43)；缺的那根沿用前一根。"""
    out = {}
    for d, q in L.sessions(path).items():
        if d < SINCE or not q or q[0][0] > 1:
            continue
        cl, hi, vw = array("f"), array("f"), array("f")
        by = {b[0]: b for b in q}
        h = pv = v = 0.
        last = q[0][1]
        for i in range(SLOTS):
            b = by.get(i)
            if b:
                last, h = b[4], max(h, b[2])
                v += b[5]
                pv += (b[2] + b[3] + b[4]) / 3 * b[5]
            cl.append(last)
            hi.append(h or last)
            vw.append(last / (pv / v) - 1 if v else 0.)
        out[d] = (q[0][1], cl, hi, vw)
    return os.path.basename(path).split("_5m_")[0], out


def bars() -> None:
    os.makedirs(OUT, exist_ok=True)
    M: dict = {}
    with Pool(L.JOBS) as p:
        for s, x in p.imap_unordered(bars_one, glob.glob(f"{L.ROOT}/data/raw/sj5m/*_5m_sj.json"), chunksize=8):
            for d, v in x.items():
                M.setdefault((d.year, d.month), {}).setdefault(d, {})[s] = v
    for (y, m), x in M.items():
        with open(f"{OUT}/bars_{y}-{m:02d}.pkl", "wb") as f:
            pickle.dump(x, f, protocol=5)
    print(len(M), "個月", sum(len(x) for x in M.values()), "天")


# ---------- 2. 連動群 ----------

def market() -> tuple:
    """(交易日, {代號: {第幾天: (收盤, 成交值)}})"""
    days, C = [], {}
    for p in sorted(glob.glob(f"{L.ROOT}/data/raw/mkt_daily/20*.json")):
        with open(p, encoding="utf-8") as f:
            x = json.load(f)
        if not x:
            continue
        k = len(days)
        days.append(dt.date.fromisoformat(os.path.basename(p)[:10]))
        for s, v in x.items():
            if v[1]:
                C.setdefault(s, {})[k] = (v[1], v[0] * v[1])
    return days, C


def returns(days: list, C: dict) -> tuple:
    """每檔每天的漲跌（除權息、減資那種超過 ±10.5% 的當 0），和全市場平均。"""
    R = {s: [(x[k][0] / x[k - 1][0] - 1 if k in x and k - 1 in x else 0.) for k in range(len(days))] for s, x in C.items()}
    for r in R.values():
        for k, v in enumerate(r):
            if abs(v) > .105:
                r[k] = 0.
    m = [0.] * len(days)
    for k in range(1, len(days)):
        z = [R[s][k] for s, x in C.items() if k in x and k - 1 in x]
        m[k] = sum(z) / len(z) if z else 0.
    return R, m


def unit(r: list, m: list, u: int) -> list | None:
    """第 u 天（含）往前 LOOK 天，扣大盤、長度 1。"""
    x = [a - b for a, b in zip(r[u - LOOK + 1:u + 1], m[u - LOOK + 1:u + 1])]
    a = sum(x) / LOOK
    x = [v - a for v in x]
    n = math.sqrt(sum(map(mul, x, x)))
    return [v / n for v in x] if n > 1e-9 else None


def near(a: list, U: dict, me: str) -> list:
    """最像的 K 檔 [(相關, 代號)]"""
    z = sorted(((sum(map(mul, a, b)), s) for s, b in U.items() if s != me), reverse=True)[:K]
    return [(round(c, 3), s) for c, s in z if c >= MINC]


def peers_part(job: tuple) -> list:
    todo, mins = job                                                            # [(日, u, [代號])]
    days, C = market()
    R, m = returns(days, C)
    out = []
    for d, u, syms in todo:
        if u < LOOK:
            continue
        liq = [s for s, x in C.items() if u in x and sum(x[k][1] for k in range(u - 19, u + 1) if k in x) / 20 >= MINV]
        U = {s: v for s in liq if (v := unit(R[s], m, u))}
        Um = {s: v for s, v in U.items() if s in mins} if d >= SINCE else {}
        for s in syms:
            a = U.get(s) or (unit(R[s], m, u) if s in R else None)
            if not a:
                continue
            g = near(a, U, s)
            r = {"day": d, "sym": s, "c": [x for _, x in near(a, Um, s)], "corr": g[0][0] if g else 0.}
            if len(g) >= MINN:
                P = [x for _, x in g]
                y = [R[x][u] for x in P]
                r["y"] = {"n": len(P), "corr": sum(c for c, _ in g) / len(g), "mean": sum(y) / len(y), "up3": sum(v >= .03 for v in y), "lock": sum(v >= .095 for v in y), "above": sum(v > R[s][u] for v in y),
                          "mean5": sum(sum(R[x][u - 4:u + 1]) for x in P) / len(P), "mean20": sum(sum(R[x][u - 19:u + 1]) for x in P) / len(P), "self5": sum(R[s][u - 4:u + 1]), "mkt": m[u],
                          "before": sum(R[x][u - 1] for x in P) / len(P)}
            out.append(r)
    return out


def sample() -> dict:
    """實驗室的股票日（只拿日期和代號）。"""
    S: dict = {}
    for g in "ABC":
        for k in range(L.JOBS):
            with open(f"{L.CACHE}/{g}{k}.pkl", "rb") as f:
                for r in pickle.load(f):
                    S.setdefault(r["day"], []).append(r["sym"])
    return S


def peers() -> None:
    S = sample()
    days = sorted(dt.date.fromisoformat(os.path.basename(p)[:10]) for p in glob.glob(f"{L.ROOT}/data/raw/mkt_daily/20*.json") if os.path.getsize(p) > 50)
    ix = {d: i for i, d in enumerate(days)}
    todo = [(d, ix[d] - 1, x) for d, x in sorted(S.items()) if d in ix]
    mins = {os.path.basename(p).split("_5m_")[0] for p in glob.glob(f"{L.ROOT}/data/raw/sj5m/*_5m_sj.json")}
    with Pool(L.JOBS) as p:
        X = [r for x in p.map(peers_part, [(todo[k::L.JOBS], mins) for k in range(L.JOBS)]) for r in x]
    with open(f"{OUT}/peers.pkl", "wb") as f:
        pickle.dump({(r["day"], r["sym"]): r for r in X}, f, protocol=5)
    print(len(X), "個股票日，有日族群", sum("y" in r for r in X), "；2024-12 以後", sum(r["day"] >= SINCE for r in X), "有盤中族群", sum(len(r["c"]) >= MINN for r in X))


# ---------- 3. 盤中 ----------

def industries() -> dict:
    """代號（不含 .TW）→ 產業別。同一檔有好幾個時，不要用太大的「電子工業」。"""
    with open(INFO, encoding="utf-8") as f:
        X = json.load(f)["data"]
    out: dict = {}
    for r in sorted(X, key=lambda r: r["date"]):
        if r["type"] in ("twse", "tpex") and (r["stock_id"] not in out or r["industry_category"] not in ("電子工業", "創新板股票", "創新版股票")):
            out[r["stock_id"]] = r["industry_category"]
    return out


def table(me: tuple, pc: float, P: list, L9: float = .0949) -> array:
    """me、P＝(開盤, 收盤, 最高, 離均價)、P 附昨收：[(昨收, 那檔)]。回傳 SLOTS×len(F) 的陣列；第 i 列只用到第 i 根為止。"""
    n, out = len(P), array("f")
    gap = sum(b[0] / q - 1 for q, b in P) / n
    for i in range(SLOTS):
        x = me[1][i] / pc - 1
        y = [b[1][i] / q - 1 for q, b in P]
        t = max(range(n), key=lambda j: y[j])
        b = P[t][1]
        out.extend((n, sum(y) / n, sum(v >= .03 for v in y), sum(v >= L9 for v in y), y[t], b[1][i] / b[2][i] - 1, sum(v > x + 1e-7 for v in y), sum(v < x - 1e-7 for v in y),
                    sum(v > 0 for v in y) / n, sum(b[3][i] < 0 for _, b in P) / n, sum(b[1][i] / b[0] - 1 for _, b in P) / n,
                    sum(b[1][i] / (b[1][i - 6] if i >= 6 else b[0]) - 1 for _, b in P) / n, gap))
    return out


def feats_part(month: str) -> list:
    with open(month, "rb") as f:
        B = pickle.load(f)
    with open(f"{OUT}/peers.pkl", "rb") as f:
        P = {k: r for k, r in pickle.load(f).items() if k[0] in B}
    D = sorted(os.path.basename(p)[:10] for p in glob.glob(f"{L.ROOT}/data/raw/mkt_daily/20*.json") if os.path.getsize(p) > 50)
    ind, out = industries(), []
    for d, X in B.items():
        u = D[D.index(d.isoformat()) - 1]
        with open(f"{L.ROOT}/data/raw/mkt_daily/{u}.json", encoding="utf-8") as f:
            pc = {s: v[1] for s, v in json.load(f).items() if v[1]}
        ok = {s: (pc[s], b) for s, b in X.items() if s in pc and abs(b[0] / pc[s] - 1) <= .105}
        G: dict = {}
        for s in ok:
            G.setdefault(ind.get(s.split(".")[0]), []).append(s)
        mk = [(sum(b[1][i] / q - 1 for q, b in ok.values()) / len(ok), sum(b[1][i] > q for q, b in ok.values()) / len(ok)) for i in range(SLOTS)]
        for (dd, s), r in P.items():
            if dd != d or s not in ok:
                continue
            c = [ok[x] for x in r["c"] if x in ok]
            g = [ok[x] for x in G.get(ind.get(s.split(".")[0]), []) if x != s]
            out.append((d, s, table(ok[s][1], ok[s][0], c) if len(c) >= MINN else None, table(ok[s][1], ok[s][0], g) if len(g) >= MINN else None, mk, r["c"]))
    return out


def feats() -> None:
    O: dict = {g: {"v": version(), "x": {}, "m": {}, "y": {}} for g in "ABC"}
    with Pool(L.JOBS) as p:
        for x in p.imap_unordered(feats_part, sorted(glob.glob(f"{OUT}/bars_*.pkl"))):
            for d, s, c, i, mk, _ in x:
                if (g := L.gate_of(d)):
                    O[g]["x"][d, s] = (c, i)
                    O[g]["m"][d] = mk
    with open(f"{OUT}/peers.pkl", "rb") as f:
        for k, r in pickle.load(f).items():
            if "y" in r:
                O[L.gate_of(k[0])]["y"][k] = r["y"]
    for g, x in O.items():
        with open(f"{OUT}/{g}.pkl", "wb") as f:
            pickle.dump(x, f, protocol=5)
        print(g, "盤中", len(x["x"]), "連動群有", sum(v[0] is not None for v in x["x"].values()), "產業有", sum(v[1] is not None for v in x["x"].values()), "昨天的", len(x["y"]))


# ---------- 給想法檔用 ----------

_D: dict = {}


def _load(day) -> dict:
    g = L.gate_of(day)
    if g not in _D:
        with open(f"{OUT}/{g}.pkl", "rb") as f:
            _D[g] = pickle.load(f)
        if _D[g]["v"] != version():
            raise SystemExit("族群資料是舊版程式算的，先跑 python tools/lab_group.py feats")
    return _D[g]


def at(c, kind: str = "c") -> dict | None:
    """現在這根收完為止的族群強弱；kind＝c 連動群、i 產業。多給 mkt＝526 檔平均漲跌、mktup＝上漲比例、rel＝自己−族群平均。"""
    D = _load(c.day)
    v = D["x"].get((c.day, c.sym))
    v = v and v[0 if kind == "c" else 1]
    if not v or c.i >= SLOTS:
        return None
    f = dict(zip(F, v[c.i * len(F):(c.i + 1) * len(F)]))
    f["mkt"], f["mktup"] = D["m"][c.day][c.i]
    f["rel"] = c.bars[-1][4] / c.pc - 1 - f["mean"]
    return f


def yday(c) -> dict | None:
    """昨天收盤為止的連動群強弱（全市場，2020 起都有）：n、corr 平均相關、mean 昨天平均漲跌、up3、lock 昨天漲停檔數、above 昨天比自己強的檔數、mean5／mean20 族群 5／20 日漲幅、self5 自己 5 日、mkt 昨天全市場平均、before 前天"""
    return _load(c.day)["y"].get((c.day, c.sym))


def show(s: str, d: str) -> None:
    with open(f"{OUT}/peers.pkl", "rb") as f:
        r = pickle.load(f).get((dt.date.fromisoformat(d), s))
    with open(INFO, encoding="utf-8") as f:
        nm = {x["stock_id"]: x["stock_name"] for x in json.load(f)["data"]}
    print(s, nm.get(s.split(".")[0]), d, r and [nm.get(x.split(".")[0], x) for x in r["c"]], r and r.get("y"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a[:1] == ["show"]:
        show(a[1], a[2])
    elif a and a[0] in ("bars", "peers", "feats"):
        globals()[a[0]]()
    else:
        print(__doc__)

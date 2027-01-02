"""族群打法第二批的掃描（訊號在 lab_group2.py）。**只看 A 樣本**；盤中族群 2024-12 才有，所以盤中那些的 A 只有 2024-12～2025-06。

看成績以前寫死的：
  對照＝同一天、同一根、同方向、同樣停損停利、昨天漲 ≥3% 與否也一樣的其他股票（一樣在能做的價格範圍，至少 3 檔）；差＝那筆減對照的平均，照日期分群算 t
  20 種（空 9＋多 8＋昨天的 3），所以 A 要：≥200 筆、扣成本和滑價平均 >0、t ≥2.81（0.05÷20）、贏對照 t ≥2
  過的寫成想法檔、正式跑 lab.py 的 A 和 B；最多 3 個，超過就挑贏對照 t 最大的。一個都沒過就不換數字重來
  rank 是把每天每檔照族群裡第幾強分開看，連動群和產業兩種分法，只描述
結果（2027-01-02）：20 種都沒過，沒有寫想法檔（knowledge/lab/notes.md 第 24 輪）

  python tools/lab_group2_scan.py events
  python tools/lab_group2_scan.py rank
"""
from __future__ import annotations

import os
import pickle
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lab as L  # noqa: E402
import lab_group as G  # noqa: E402
import lab_group2 as E  # noqa: E402

NEED = 2.81
TIMES = (2, 5, 11, 17, 23)


class At:
    """對照：在第 i 根收完進場。"""
    def __init__(self, i: int, side: int, short: bool):
        self.i, self.side = i, side
        if short:
            self.manage = lambda c, p: c.i >= p["i"] + E.WAIT

    def entry(self, c):
        return E.order(c, self.side) if c.i == self.i and E.room(c, self.side) else None


def shard(k: int) -> list:
    with open(f"{L.CACHE}/A{k}.pkl", "rb") as f:
        return [r for r in pickle.load(f) if not r["halt"]]


def part(k: int) -> list:
    out = []
    for r in shard(k):
        for nm in E.EVENTS:
            if r["day"] < G.SINCE and (nm not in E.DAILY or "今天" in nm) or nm in E.DAILY and r["chg"] < .03:
                continue
            x = E.idea(nm)
            if (t := L.play(r, x)):
                out.append({"nm": nm, "day": r["day"], "sym": r["sym"], "hot": r["chg"] >= .03, "i": x.i, "side": x.side, "r": t["r"], "g": t["g"], "why": t["why"], "lock": r["bars"][-1][4] >= L.M.below_tick(r["pc"] * 1.1 + 1e-6) - 1e-9})
    return out


def control(job: tuple) -> list:
    k, want = job                                                               # want＝{日: {(根, 方向, 30分)}}
    out = []
    for r in shard(k):
        for i, side, sh in want.get(r["day"], ()):
            if (t := L.play(r, At(i, side, sh))):
                out.append(((r["day"], i, side, sh, r["chg"] >= .03), r["sym"], t["r"]))
    return out


def match(X: list, C: list) -> list:
    """[(日, 那筆 − 對照平均)]"""
    D: dict = {}
    for k, s, r in C:
        D.setdefault(k, {})[s] = r
    hit: dict = {}
    for v in X:
        hit.setdefault((v["nm"], v["day"], v["i"]), set()).add(v["sym"])
    out = []
    for v in X:
        z = [r for s, r in D.get((v["day"], v["i"], v["side"], "30分" in v["nm"], v["hot"]), {}).items() if s not in hit[v["nm"], v["day"], v["i"]]]
        if len(z) >= 3:
            out.append((v["day"], v["r"] - sum(z) / len(z)))
    return out


def events() -> None:
    with Pool(L.JOBS) as p:
        X = [v for x in p.map(part, range(L.JOBS)) for v in x]
        want: dict = {}
        for v in X:
            want.setdefault(v["day"], set()).add((v["i"], v["side"], "30分" in v["nm"]))
        C = [v for x in p.map(control, [(k, want) for k in range(L.JOBS)]) for v in x]
    for nm in E.EVENTS:
        x = [v for v in X if v["nm"] == nm]
        if len(x) < 30:
            print(f"{nm}：{len(x)} 筆，太少")
            continue
        m, t = L.tstat([(v["day"], v["r"]) for v in x])
        z = match(x, C)
        d, dt = L.tstat(z) if len(z) > 1 else (0., 0.)
        ok = len(x) >= 200 and m > 0 and t >= NEED and dt >= 2
        print(f"{nm}：{len(x)} 筆 {m:+.2%} t {t:.1f}（不算成本 {sum(v['g'] for v in x) / len(x):+.2%}）｜贏對照 {d:+.2%} t {dt:.1f}（{len(z)} 筆有對照）｜停損 {sum(v['why'] in ('stop', 'stuck') for v in x) / len(x):.0%} 收漲停 {sum(v['lock'] for v in x) / len(x):.0%} {'過' if ok else '沒過'}")


def rank_part(k: int) -> list:
    out = []
    for r in shard(k):
        if r["day"] < G.SINCE:
            continue
        D = G._load(r["day"])["x"].get((r["day"], r["sym"]))
        if not D:
            continue
        for i in TIMES:
            T = {s: L.play(r, At(i, s, False)) for s in (-1, 1)}
            for kind, v in zip("ci", D):
                if v:
                    f = dict(zip(G.F, v[i * len(G.F):(i + 1) * len(G.F)]))
                    if f["n"] >= E.MINN:
                        out += [(kind, i, s, f["above"], f["below"], f["top"], r["day"], t["r"]) for s, t in T.items() if t]
    return out


def rank() -> None:
    with Pool(L.JOBS) as p:
        X = [v for x in p.map(rank_part, range(L.JOBS)) for v in x]
    R = (("最強", lambda a, b: a == 0), ("第二強", lambda a, b: a == 1), ("第三強", lambda a, b: a == 2), ("中間", lambda a, b: a > 2 and b > 1), ("第二弱", lambda a, b: a > 2 and b == 1), ("最弱", lambda a, b: a > 2 and b == 0))
    for kind, kn in (("c", "連動群"), ("i", "產業")):
        for s, sn in ((-1, "空（平盤～+6%）"), (1, "多（+8% 以下）")):
            for top, tn in ((-9, "全部"), (.03, "族群最強那檔漲 ≥3%")):
                print(f"\n== {kn} {sn} {tn}")
                for nm, f in R:
                    c = []
                    for i in TIMES:
                        x = [(v[6], v[7]) for v in X if v[0] == kind and v[1] == i and v[2] == s and v[5] >= top and f(v[3], v[4])]
                        m, t = L.tstat(x)
                        c.append(f"{9 + (i + 1) * 5 // 60:02d}:{(i + 1) * 5 % 60:02d} {len(x):4} 筆 {m:+.2%} t {t:4.1f}" if len(x) >= 30 else f"{len(x)} 筆 —")
                    print(f"  {nm:4}", "｜".join(c))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a[:1] in (["events"], ["rank"]):
        globals()[a[0]]()
    else:
        print(__doc__)

"""掃停損三步（lab_sweep）的掃描（使用者 2027-01-02「都測」）。**只看 A 樣本**，找到的寫成想法檔，用 B、C 驗。

看成績以前定好：
  做多、做空都看；前低／前高三種（s3、s6、y）；進場分走完第 1、2、3 步；出場三種：影片停損抱到 13:20、影片停損＋影片目標、停損放寬到半個平常日振幅抱到 13:20
  對照＝同一根、同樣昨漲 ≥3% 或不到、離平盤差不到 0.5%、同停損距離，隨便挑別的股票日進場（一筆配 2 個）。輸給或等於對照就表示三步沒有用
  第二批（看完第一批 s3、s6、y 才加，門檻一樣）：5 分 K 的小低點太小，停損只有 1.4%，可能都是雜訊；影片畫的是大波段 → d＝日 K 的前高前低、q3＝整套用 15 分 K
  做空只做平盤以上；一檔一天每一種只算第一次；最晚 12:25 那根收完的訊號
  寫成想法檔的：影片原版（做多、做空，不看成績都跑），加上掃描裡 A t ≥3、而且贏過對照（差 t ≥2）的最多 4 個
  B 只看 A t ≥3 而且贏過對照的；C 只看 A、B 滑 2 倍 t 都 ≥2 的

  python tools/lab_sweep_scan.py build | show
"""
from __future__ import annotations

import os
import pickle
import random
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lab as L  # noqa: E402
import lab_ind as I  # noqa: E402
import lab_mkt as K  # noqa: E402
import lab_sweep as W  # noqa: E402

OUT = f"{L.ROOT}/data/raw/nightly/lab_sweep_scan.pkl"
KINDS, MODES, MATCH = ("s3", "s6", "y", "d", "q3"), ("影片", "目標", "放寬"), .005


class At:
    def __init__(self, i, side, stop, target=None):
        self.i, self.s = i, (side, stop, target)

    def entry(self, c):
        return self.s if c.i == self.i else None


def stop_of(side: int, p: float, pc: float, st: float) -> float:
    """影片停損，至少離現價 0.5%，最遠平盤 ±8.5%（和 lab_ind.short 一樣）。"""
    return min(max(st, p * 1.005), pc * I.CAP) if side < 0 else max(min(st, p * .995), pc * (2 - I.CAP))


def adr(r: dict) -> float:
    return sum((x[1] - x[2]) / x[3] for x in r["d"]) / len(r["d"])


def part(k: int) -> tuple:
    with open(f"{L.CACHE}/A{k}.pkl", "rb") as f:
        D = [r for r in pickle.load(f) if not r["halt"]]
    with open(f"{L.CACHE}/base.pkl", "rb") as f:
        base = pickle.load(f)
    R = random.Random(20270102 + k)
    slot: dict = {}
    for m, r in enumerate(D):
        for q in r["bars"]:
            if q[0] < L.LAST:
                slot.setdefault((q[0], r["chg"] >= .03, int((q[4] / r["pc"] - 1) // MATCH)), []).append((m, q[4]))
    X, C, Z = [], [], []
    for r in D:
        A, at = adr(r), {q[0]: n for n, q in enumerate(r["bars"])}
        b = base.get((r["day"], r["sym"]))
        h = K.yday(type("c", (), {"day": r["day"]}))
        seen: dict = {}
        for side in (1, -1):
            for kind in KINDS:
                for i, step, e in W.day(r["y"], r["bars"], r["d"], side, kind):
                    if i not in at:                                             # 15 分 K 的最後一根 5 分 K 沒成交
                        continue
                    n, p = at[i], r["bars"][at[i]][4]
                    key = (side, kind, step)
                    if key in seen or i >= L.LAST or side < 0 and p < r["pc"] - 1e-9:
                        continue
                    st = stop_of(side, p, r["pc"], e["stop"])
                    wide = stop_of(side, p, r["pc"], p * (1 - side * A / 2))
                    if side * (p - st) <= 0:
                        continue
                    tp = e["target"] if e["target"] and side * (e["target"] - p) / p >= .005 else None
                    res = {}
                    for mode, s, t in (("影片", st, None), ("目標", st, tp), ("放寬", wide, None)):
                        if (v := L.play(r, At(i, side, s, t))):
                            res[mode] = (v["r"], v["g"], v["why"])
                    if len(res) < 3:
                        continue
                    seen[key] = 1
                    o = {"day": r["day"], "sym": r["sym"], "side": side, "kind": kind, "step": step, "i": i, "chg": r["chg"], "x": p / r["pc"] - 1, "adr": A, "tk": I.tickp(p), "turn": r["turn"], "risk": abs(st / p - 1), "tp": tp and abs(tp / p - 1),
                         "up": h and h["up"], "vw": p / I.vwap(r["bars"][:n + 1]) - 1, "base": b is not None and i < b[0] + 1, **{m: res[m] for m in MODES}}
                    X.append(o)
                    pool = slot.get((i, r["chg"] >= .03, int((p / r["pc"] - 1) // MATCH)), [])
                    for _ in range(2):
                        m, q = R.choice(pool) if pool else (None, 0)
                        if m is None or D[m]["day"] == r["day"] and D[m]["sym"] == r["sym"]:
                            continue
                        v = L.play(D[m], At(i, side, stop_of(side, q, D[m]["pc"], q * st / p)))
                        w = L.play(D[m], At(i, side, stop_of(side, q, D[m]["pc"], q * (1 - side * adr(D[m]) / 2))))
                        if v and w:
                            C.append({"day": D[m]["day"], "side": side, "kind": kind, "step": step, "chg": D[m]["chg"], "x": q / D[m]["pc"] - 1, "i": i, "tk": I.tickp(q), "影片": (v["r"],), "放寬": (w["r"],)})
        if b:                                                                   # 現行二攻：進場以前有沒有先衝過前高再掉回來
            g = {(kind, step) for kind in KINDS for i, step, _ in W.day(r["y"], r["bars"], r["d"], -1, kind) if i <= b[0]}
            Z.append({"day": r["day"], "sym": r["sym"], "r": b[2], "got": g})
    return X, C, Z


def build() -> None:
    with Pool(L.JOBS) as p:
        P = p.map(part, range(L.JOBS))
    with open(OUT, "wb") as f:
        pickle.dump([[v for x in P for v in x[j]] for j in range(3)], f)
    print([sum(len(x[j]) for x in P) for j in range(3)])


def diff(a: list, b: list, m: str) -> tuple:
    import heat_second_check as H
    return H.diff([(v["day"], v[m][0]) for v in a], [(v["day"], v[m][0]) for v in b])


def line(x: list, c: list | None = None, modes=MODES) -> str:
    if len(x) < 30:
        return f"{len(x):5} 筆 —"
    s = f"{len(x):5} 筆"
    for m in modes:
        a, t = L.tstat([(v["day"], v[m][0]) for v in x])
        s += f"｜{m} {a:+.2%} t {t:.1f}"
        if c and m != "目標" and len(c) >= 30:
            s += f"（贏對照 {diff(x, c, m)[0]:+.2%} t {diff(x, c, m)[1]:.1f}）"
    return s + f"｜停損 {sum(v['影片'][2] in ('stop', 'stuck') for v in x) / len(x):.0%} 風險 {sum(v['risk'] for v in x) / len(x):.1%}"


def show() -> None:
    with open(OUT, "rb") as f:
        X, C, Z = pickle.load(f)
    for side, nm in ((1, "做多"), (-1, "做空（平盤以上）")):
        for g, f in (("昨漲 ≥3%", lambda v: v["chg"] >= .03), ("昨漲 <3%（只有 2024-12～2025-06）", lambda v: v["chg"] < .03)):
            print(f"\n== {nm}，{g}")
            for kind in KINDS:
                for st in (1, 2, 3):
                    k = lambda v: v["side"] == side and v["kind"] == kind and v["step"] == st and f(v)
                    print(f"  {kind} 走完第 {st} 步 {line([v for v in X if k(v)], [v for v in C if k(v)])}")
    print("\n== 現行二攻（A）進場以前，有沒有先衝過前高再掉回來（第 1 步）")
    for kind in KINDS:
        a, b = ([(v["day"], v["r"]) for v in Z if ((kind, 1) in v["got"]) == w] for w in (True, False))
        import heat_second_check as H
        print(f"  {kind} 有 {len(a)} 筆 {L.tstat(a)[0]:+.2%}｜沒有 {len(b)} 筆 {L.tstat(b)[0]:+.2%}｜差 t {H.diff(a, b)[1]:.1f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    {"build": build, "show": show}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()

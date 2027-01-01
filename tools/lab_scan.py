"""指標大掃描（使用者 2027-01-02：放開手腳多試指標）。**只看 A 樣本**（A 本來就是拿來找規則的），找到的寫成想法檔，用沒掃過的 B、C 驗。

母體：昨漲 ≥3%、當下在平盤～+6%（lab_ind.safe）、空得到。每個時間點都「什麼都不看就空」，看各指標分 5 組之後差多少。
停損：H＝今天高點、W＝現價＋半個平常日振幅、C＝只在平盤 +8.5% 停損；都不超過 +8.5%，13:20 出。

  python tools/lab_scan.py build     # 算好 → data/raw/nightly/lab_scan.pkl
  python tools/lab_scan.py base      # 各時間點 × 停損的成績、碰漲停比例
  python tools/lab_scan.py rank 5 W  # 09:30、停損 W：每個指標最好／最差那一組
"""
from __future__ import annotations

import os
import pickle
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lab as L  # noqa: E402
import lab_ind as I  # noqa: E402

OUT = f"{L.ROOT}/data/raw/nightly/lab_scan.pkl"
SLOTS = (0, 2, 5, 8, 11, 17, 23, 35)
STOPS = "HWC"


def stop_of(c, k: str) -> float:
    return I.short(c, {"H": None, "W": I.px(c) * (1 + I.adr(c) / 2), "C": 9e9}[k])[1]


class One:
    """在第 i 根、用停損 k 進場的假想法，交給 lab.play 算，成交規則才一樣。"""
    def __init__(self, i, k):
        self.i, self.k, self.f = i, k, None

    def entry(self, c):
        if c.i != self.i or not I.safe(c):
            return None
        return -1, stop_of(c, self.k), None


def part(k: int) -> list:
    with open(f"{L.CACHE}/A{k}.pkl", "rb") as f:
        D = pickle.load(f)
    out = []
    for r in D:
        if r["chg"] < .03 or r["halt"]:
            continue
        for s in SLOTS:
            T = {j: L.play(r, One(s, j)) for j in STOPS}
            if not all(T.values()):
                continue
            c = L.Ctx()
            for a in ("day", "sym", "pc", "chg", "rank", "turn", "m0", "y", "d", "pre"):
                setattr(c, a, r[a])
            c.bars = [q for q in r["bars"] if q[0] <= s]
            c.i, c.base = s, None
            up = L.M.below_tick(r["pc"] * 1.1 + 1e-6)
            out.append({"day": r["day"], "sym": r["sym"], "s": s, "f": I.feats(c), **{j: (t["g"], t["r"], t["why"]) for j, t in T.items()},
                        "touch": any(q[2] >= up - 1e-9 for q in r["bars"] if q[0] > s), "lock": r["bars"][-1][4] >= up - 1e-9})
    return out


def build() -> None:
    with Pool(L.JOBS) as p:
        X = [v for x in p.map(part, range(L.JOBS)) for v in x]
    with open(OUT, "wb") as f:
        pickle.dump(X, f, protocol=5)
    print(len(X), "筆", len(X[0]["f"]), "個指標")


def load() -> list:
    with open(OUT, "rb") as f:
        return pickle.load(f)


def half(X: list) -> object:
    ds = sorted({x["day"] for x in X})
    return ds[len(ds) // 2]


def base() -> None:
    X = load()
    for s in SLOTS:
        x = [v for v in X if v["s"] == s]
        print(f"{9 + (s + 1) * 5 // 60:02d}:{(s + 1) * 5 % 60:02d} {len(x)} 筆 之後碰漲停 {sum(v['touch'] for v in x) / len(x):.1%} 收漲停 {sum(v['lock'] for v in x) / len(x):.1%} ｜ " + " ｜ ".join(
            f"{j} 毛 {sum(v[j][0] for v in x) / len(x):+.2%} 淨 {L.tstat([(v['day'], v[j][1]) for v in x])[0]:+.2%} t {L.tstat([(v['day'], v[j][1]) for v in x])[1]:.1f} 停損 {sum(v[j][2] != 'time' for v in x) / len(x):.0%}" for j in STOPS))


def rank(s: int, j: str, top: int = 24) -> None:
    X = [v for v in load() if v["s"] == s]
    mid = half(X)
    out = []
    for n in X[0]["f"]:
        Z = sorted(X, key=lambda v: v["f"][n])
        q = [Z[len(Z) * k // 5:len(Z) * (k + 1) // 5] for k in range(5)]
        m = [L.tstat([(v["day"], v[j][1]) for v in g]) for g in q]
        for e, ss in ((0, "低"), (4, "高")):
            hh = [sum(y) / max(1, len(y)) for y in ([v[j][1] for v in q[e] if (v["day"] < mid) == h] for h in (True, False))]
            cut = Z[len(Z) // 5]["f"][n] if e == 0 else Z[len(Z) * 4 // 5]["f"][n]
            out.append((m[e][1], f"{n} 最{ss} 1/5（{'<' if e == 0 else '≥'}{cut:.4g}）{m[e][0]:+.2%} t {m[e][1]:.1f} 前後半 {hh[0]:+.2%} {hh[1]:+.2%} ｜ 五組 " + " ".join(f"{a[0]:+.2%}" for a in m)))
    out.sort(reverse=True)
    for t, x in out[:top]:
        print(x)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a[:1] == ["build"]:
        build()
    elif a[:1] == ["base"]:
        base()
    elif a[:1] == ["rank"]:
        rank(int(a[1]), a[2], int(a[3]) if len(a) > 3 else 24)
    else:
        print(__doc__)

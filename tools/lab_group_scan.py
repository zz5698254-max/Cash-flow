"""族群強弱、當日已漲 3／5／7% 的掃描（使用者 2027-01-02）。**只看 A 樣本**，找到的寫成想法檔，用 B、C 驗。

  python tools/lab_group_scan.py build     # → data/raw/nightly/lab_group/scan.pkl
  python tools/lab_group_scan.py group     # 昨天／盤中族群強弱分組後，照時間點放空的成績
  python tools/lab_group_scan.py weakest [i]  # 族群裡由弱到強第幾名（i＝產業）
  python tools/lab_group_scan.py level     # 今天第一次漲到 3／5／7% 之後，和拉高後吐回來之後
"""
from __future__ import annotations

import os
import pickle
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lab as L  # noqa: E402
import lab_group as G  # noqa: E402
import lab_ind as I  # noqa: E402

OUT = f"{G.OUT}/scan.pkl"
SLOTS, LEVELS, BACK = (0, 2, 5, 8, 11, 17, 23), (.03, .05, .07), (.01, .02, .03)


class At:
    """在第 i 根收完進場的假想法，交給 lab.play 算，成交規則才一樣。side −1：停損＝現價＋半個平常日振幅（最遠 +8.5%）；side 1：對稱，最遠平盤 −8.5%。"""
    def __init__(self, i, side=-1):
        self.i, self.side = i, side

    def entry(self, c):
        if c.i != self.i:
            return None
        p = c.bars[-1][4]
        if self.side < 0:
            s = I.short(c, p * (1 + I.adr(c) / 2))
            return s if s[1] > p else None                                      # 已經在 +8.5% 以上，沒得停損
        return 1, max(p * (1 - I.adr(c) / 2), c.pc * .915), None


def ctx(r: dict, s: int) -> L.Ctx:
    c = L.Ctx()
    for a in ("day", "sym", "pc", "chg", "rank", "turn", "m0", "y", "d", "pre"):
        setattr(c, a, r[a])
    c.bars, c.i, c.base = [q for q in r["bars"] if q[0] <= s], s, None
    return c


def part(k: int) -> tuple:
    with open(f"{L.CACHE}/A{k}.pkl", "rb") as f:
        D = pickle.load(f)
    X, E = [], []
    for r in D:
        if r["halt"]:
            continue
        have = {q[0] for q in r["bars"]}
        up = L.M.below_tick(r["pc"] * 1.1 + 1e-6)
        lock = r["bars"][-1][4] >= up - 1e-9
        key = {"day": r["day"], "sym": r["sym"], "chg": r["chg"], "lock": lock}
        for s in SLOTS:
            if s not in have:
                continue
            c = ctx(r, s)
            p = I.px(c)
            if not c.pc <= p <= c.pc * I.NEAR:
                continue
            if (t := L.play(r, At(s))):
                X.append({**key, "s": s, "x": p / c.pc - 1, "adr": I.adr(c), "tk": I.tickp(p), "vw": p / I.vwap(c.bars) - 1, "hi": I.high(c) / c.pc - 1, "turn": c.turn, "r": t["r"], "g": t["g"], "why": t["why"],
                          "y": G.yday(c), "c": G.at(c), "i": G.at(c, "i")})
        B = r["bars"]
        for lv in LEVELS:                                                       # 第一次收在 lv 以上；之後從當時最高吐回 BACK
            j = next((n for n, q in enumerate(B) if q[4] >= r["pc"] * (1 + lv)), None)
            if j is None or B[j][0] > 41:
                continue
            todo = [("到", j)]
            hi = max(q[2] for q in B[:j + 1])
            left = set(BACK)
            for n in range(j + 1, len(B)):
                hi = max(hi, B[n][2])
                for b in sorted(left):
                    if B[n][4] <= hi - b * r["pc"]:
                        todo.append((f"吐{b:.0%}", n))
                        left.discard(b)
                if not left or B[n][0] > 41:
                    break
            for w, n in todo:
                s = B[n][0]
                if s > 41:
                    continue
                c = ctx(r, s)
                T = {sd: L.play(r, At(s, sd)) for sd in (-1, 1)}
                E.append({**key, "lv": lv, "w": w, "s": s, "s0": B[j][0], "x": I.px(c) / c.pc - 1, "hi": I.high(c) / c.pc - 1, "adr": I.adr(c), "tk": I.tickp(I.px(c)), "vw": I.px(c) / I.vwap(c.bars) - 1, "gap": B[0][1] / r["pc"] - 1,
                          "vr": B[j][5] / (sum(q[5] for q in B[:j + 1]) / (j + 1) or 1), "wick": I.wick(B[j]), "S": T[-1] and (T[-1]["r"], T[-1]["g"], T[-1]["why"]), "Lg": T[1] and (T[1]["r"], T[1]["g"], T[1]["why"]), "y": G.yday(c), "c": G.at(c)})
    return X, E


def build() -> None:
    with Pool(L.JOBS) as p:
        R = p.map(part, range(L.JOBS))
    with open(OUT, "wb") as f:
        pickle.dump(([v for x, _ in R for v in x], [v for _, e in R for v in e]), f, protocol=5)
    print(*(sum(len(r[k]) for r in R) for k in (0, 1)))


def load() -> tuple:
    with open(OUT, "rb") as f:
        return pickle.load(f)


def st(x: list, k: str = "r") -> str:
    """筆數、扣滑價平均、t、前後半"""
    if len(x) < 30:
        return f"{len(x):>5} 筆  —"
    f = (lambda v: v[k][0]) if k != "r" else (lambda v: v["r"])
    ds = sorted({v["day"] for v in x})
    mid = ds[len(ds) // 2]
    h = [[f(v) for v in x if (v["day"] < mid) == b] for b in (True, False)]
    m, t = L.tstat([(v["day"], f(v)) for v in x])
    return f"{len(x):>5} 筆 {m:+.2%} t {t:4.1f} 前後半 {sum(h[0]) / max(1, len(h[0])):+.2%} {sum(h[1]) / max(1, len(h[1])):+.2%} 收漲停 {sum(v['lock'] for v in x) / len(x):.0%}"


def cuts(x: list, key, n: int = 5) -> list:
    z = sorted(x, key=key)
    return [z[len(z) * k // n:len(z) * (k + 1) // n] for k in range(n)]


def group() -> None:
    X = [v for v in load()[0] if v["chg"] >= .03]
    for s in SLOTS:
        x = [v for v in X if v["s"] == s]
        print(f"\n===== {9 + (s + 1) * 5 // 60:02d}:{(s + 1) * 5 % 60:02d} 昨漲 ≥3%、平盤～+6% 隨便空 {st(x)}")
        y = [v for v in x if v["y"]]
        print(f"  有昨天族群資料 {st(y)}")
        for k in ("mean", "lock", "above", "mean5", "mean20", "before", "corr"):
            q = cuts(y, lambda v: v["y"][k])
            print(f"   昨{k:7}", " ".join(f"{L.tstat([(v['day'], v['r']) for v in g])[0]:+.2%}({g[0]['y'][k]:.3g}～)" for g in q), "高−低 t", f"{diff(q[4], q[0]):.1f}")
        q = cuts(y, lambda v: v["chg"] - v["y"]["mean"])
        print("   昨自己−族群", " ".join(f"{L.tstat([(v['day'], v['r']) for v in g])[0]:+.2%}" for g in q), "高−低 t", f"{diff(q[4], q[0]):.1f}")
        for kind in "ci":
            z = [v for v in x if v[kind]]
            if len(z) < 200:
                continue
            print(f"  盤中族群 {'連動群' if kind == 'c' else '產業'} {st(z)}")
            for k in ("mean", "up3", "lock", "top", "topoff", "above", "below", "breadth", "weak", "fromopen", "last6", "gap", "rel", "mkt", "mktup"):
                q = cuts(z, lambda v: v[kind][k])
                print(f"   {k:9}", " ".join(f"{L.tstat([(v['day'], v['r']) for v in g])[0]:+.2%}({g[0][kind][k]:.3g}～)" for g in q), "高−低 t", f"{diff(q[4], q[0]):.1f}")


def diff(a: list, b: list, k: str = "r") -> float:
    """兩組平均差的 t（以日期分群）"""
    f = (lambda v: v[k][0]) if k != "r" else (lambda v: v["r"])
    if len(a) < 30 or len(b) < 30:
        return 0.
    ma, mb = sum(map(f, a)) / len(a), sum(map(f, b)) / len(b)
    g: dict = {}
    for v in a:
        g[v["day"]] = g.get(v["day"], 0) + (f(v) - ma) / len(a)
    for v in b:
        g[v["day"]] = g.get(v["day"], 0) - (f(v) - mb) / len(b)
    se = sum(v * v for v in g.values()) ** .5
    return (ma - mb) / se if se else 0.


def weakest(kind: str = "c") -> None:
    """族群裡由弱到強第幾名（連自己算）。"""
    for nm, ok in (("昨漲 ≥3%", lambda v: v["chg"] >= .03), ("昨漲 <3%", lambda v: v["chg"] < .03)):
        for s in SLOTS:
            x = [v for v in load()[0] if v["s"] == s and v[kind] and ok(v)]
            print(f"\n{nm} {9 + (s + 1) * 5 // 60:02d}:{(s + 1) * 5 % 60:02d} 全部 {st(x)}")
            for a, b, t in ((0, 0, "最弱"), (1, 1, "第二弱"), (2, 2, "第三弱"), (3, 99, "其他")):
                print(f"   {t} {st([v for v in x if a <= v[kind]['below'] <= b and (b < 99 or v[kind]['above'] > 1)])}")
            print(f"   第二強 {st([v for v in x if v[kind]['above'] == 1])}\n   最強 {st([v for v in x if v[kind]['above'] == 0])}")


def level() -> None:
    E = load()[1]
    for nm, ok in (("昨漲 ≥3%", lambda v: v["chg"] >= .03), ("昨漲 <3%（2024-12 起）", lambda v: v["chg"] < .03)):
        for lv in LEVELS:
            for w in ("到", *(f"吐{b:.0%}" for b in BACK)):
                x = [v for v in E if v["lv"] == lv and v["w"] == w and ok(v)]
                print(f"\n== {nm} 收上 +{lv:.0%} 後「{w}」 {len(x)} 筆 收漲停 {sum(v['lock'] for v in x) / max(1, len(x)):.0%}")
                for t, f in (("全部", lambda v: True), ("09:30 前", lambda v: v["s"] <= 5), ("09:30～10:30", lambda v: 5 < v["s"] <= 17), ("10:30 後", lambda v: v["s"] > 17)):
                    z = [v for v in x if f(v)]
                    print(f"   {t:12} 空 {st([v for v in z if v['S']], 'S')} ｜ 多 {st([v for v in z if v['Lg']], 'Lg')}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a and a[0] in ("build", "group", "level"):
        globals()[a[0]]()
    elif a[:1] == ["weakest"]:
        weakest(*a[1:])
    else:
        print(__doc__)

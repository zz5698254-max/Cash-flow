"""早盤空單，盤中橫盤太平太久，12 點左右跌出一個下凹就先補，有沒有比抱到 13:20 好（使用者 12/30：12/29 佳能、12/30 新漢都這樣補）。

看成績以前寫死的（門檻照兩個例子的樣子定，不調）：
  有多平＝10:00～11:30 這 18 根 5 分 K 的最高減最低 ÷ 收盤 ÷ 前 20 天平均日振幅；用 2020～2024 的三分位切三份（佳能 0.14、新漢 0.17）
  下凹＝12:00～12:55 之間，第一根最低跌破前面 12 根（1 小時）最低的 5 分 K；補在那根收盤。沒出現就照舊抱到 13:20
  另外兩種補法：A 下凹之後等第一根收紅、收高過前一根收盤才補（補在回彈那根收盤）；B 不看走勢，12:00 直接補
  只算 12:00 還沒停損的；每筆拿「先補」減「抱到 13:20」（同一筆，滑價一樣、互相抵消），t 以日期分群
  要說先補比較好：最平那份的差是正的、t 約 3、2020～2024 和最近兩年同方向
  沒抽過的訊號、2 折、拿掉可能空不到的（margin_study.nox）、進場價在平盤以上（現在禁空中）。
  python tools/flat_exit_study.py --out validation/2026-12-30_橫盤太久先補.md
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import margin_study as G  # noqa: E402

I, T, R = G.I, G.T, G.R
S10, S1130, S12, S1255 = 12, 30, 36, 47                                          # 第幾根 5 分 K（09:00＝0）


def flat(d: list, adr: float) -> float | None:
    w = [b for b in d if S10 <= b[0] < S1130]
    return (max(b[2] for b in w) - min(b[3] for b in w)) / w[-1][4] / adr if len(w) >= 12 else None


def dip(d: list, x: int, stopped: bool) -> int | None:
    """第一根下凹是 d 的第幾個；要在出場以前（停損那根不算）。"""
    for i, b in enumerate(d):
        if b[0] > S1255 or i > x or (stopped and i == x):
            return None
        if b[0] >= S12 and i >= 12 and b[3] < min(q[3] for q in d[i - 12:i]) - 1e-9:
            return i
    return None


def turn(d: list, i: int, x: int, stopped: bool) -> int | None:
    """下凹之後第一根收紅、收高過前一根收盤的。"""
    for j in range(i + 1, x + (not stopped)):
        if d[j][4] > d[j][1] and d[j][4] > d[j - 1][4]:
            return j
    return None


def ret(px: float, ex: float) -> float:
    return (px - ex - .001425 * .2 * (px + ex) - .0015 * px) / px


def rec(v: dict) -> dict | None:
    d, x, stopped = v["d"], v["x"], v["why"] == "stop"
    at = next((i for i, b in enumerate(d) if b[0] >= S12), None)
    if at is None or x < at or v["e"] >= at:
        return None
    adr = sum((b[1] - b[2]) / b[3] for b in v["k"][-20:]) / 20
    f = flat(d, adr)
    if f is None:
        return None
    i = dip(d, x, stopped)
    j = turn(d, i, x, stopped) if i is not None else None
    px, hold = v["px"], v["r2"]
    return {"day": v["day"], "f": f, "hold": hold, "stop": stopped, "now": ret(px, d[at][1]), "dip": i is not None, "dipr": ret(px, d[i][4]) if i is not None else hold,
            "turnr": ret(px, d[j][4]) if j is not None else hold, "per": "old" if v["day"] <= T.H.END else "recent", "best": v["up"] and v["pos"] == 2 and not v["b"]["over"], "par": px >= v["pc"] - 1e-9}


def load() -> list:
    ok = {(p["day"], p["sym"]) for p in G.load()[0] if G.nox(p)}
    with open(T.S.OUT, encoding="utf-8") as f:
        seen = {r["id"] for r in json.load(f)}
    out = [rec(v) for v in T.F.held(seen).values() if (v["day"], v["sym"]) in ok]
    return [r for r in out if r and r["par"]]


def t1(g: list, k: str) -> str:
    """先補減抱到 13:20。"""
    if len(g) < 20:
        return "太少"
    s = R.stat([(r["day"], r[k] - r["hold"]) for r in g])
    return f"{s[1]:+.2%}（{s[2]:.1f}）"


def row(nm: str, g: list, k: str) -> str:
    if len(g) < 20:
        return f"| {nm} | {len(g)} 筆，太少 |" + " |" * 7
    m = lambda q: sum(r[q] for r in g) / len(g)                                  # noqa: E731
    sd = lambda q: statistics.pstdev([r[q] for r in g])                          # noqa: E731
    return (f"| {nm} | {len(g):,} | {m('hold'):+.2%} | {m(k):+.2%} | {t1(g, k)} | {t1([r for r in g if r['per'] == 'old'], k)} | {t1([r for r in g if r['per'] == 'recent'], k)} | "
            f"{sum(r[k] > r['hold'] + 1e-9 for r in g) / len(g):.0%} | {sd('hold'):.1%} → {sd(k):.1%} |")


HD = ["", "| | 筆數 | 抱到 13:20 | 先補 | 先補減抱著（t） | 2020～2024 | 最近兩年 | 先補比較好的比例 | 每筆起伏（標準差） |", "|---" * 9 + "|"]


def report(P: list) -> str:
    z = sorted(r["f"] for r in P if r["per"] == "old")
    a, b = z[len(z) // 3], z[len(z) * 2 // 3]
    grp = lambda S: [("最平的三分之一", [r for r in S if r["f"] <= a]), ("中間", [r for r in S if a < r["f"] <= b]), ("最會動的三分之一", [r for r in S if r["f"] > b]), ("全部", S)]   # noqa: E731
    o = [f"{min(r['day'] for r in P)}～{max(r['day'] for r in P)}，12:00 還沒停損、平盤以上的二攻空單 {len(P):,} 筆。三分位切在日振幅的 {a:.0%}、{b:.0%}（佳能 14%、新漢 17%）。"]
    for w, S in (("主打那組（上方區間＋還在 40 均上面）", [r for r in P if r["best"]]), ("平盤以上的全部二攻", P)):
        D = [r for r in S if r["dip"]]
        o += ["", f"## {w}", "", "### 有出現下凹的（12:00～12:55 跌破前 1 小時低點），補在那根收盤"] + HD + [row(n, g, "dipr") for n, g in grp(D)]
        o += ["", "### 有出現下凹的，等回彈一根才補"] + HD + [row(n, g, "turnr") for n, g in grp(D)]
        o += ["", "### 不看走勢，12:00 直接補"] + HD + [row(n, g, "now") for n, g in grp(S)]
        o += ["", "### 跟兩個例子一樣平的（看了上面才加的，只算線索）"] + HD
        for n, lo, hi in (("≤20%（像佳能、新漢）", 0, .20), ("20～25%", .20, .25), ("25～34%", .25, a)):
            g = [r for r in S if lo < r["f"] <= hi]
            o += [row(f"{n}：下凹就補", [r for r in g if r["dip"]], "dipr"), row(f"{n}：12:00 直接補", g, "now")]
        N = [r for r in S if not r["dip"]]
        o += ["", "沒出現下凹、只能抱到 13:20 的：" + "；".join(f"{n} {len(g)} 筆 {sum(r['hold'] for r in g) / max(1, len(g)):+.2%}" for n, g in grp(N))]
    return "\n".join(o) + "\n"


HEAD = """# 橫盤太久，12 點左右的下凹先補

產生：`python tools/flat_exit_study.py --out validation/2026-12-30_橫盤太久先補.md`

## 結論（12/30）

1. **沒有回測依據，平均少賺**：主打那組、早盤最平的三分之一，下凹就補 +1.46%，同一批抱到 13:20 是 +1.69%（差 −0.23%，t −2.3，兩段時間同方向），10 次有 6 次抱著比較好或一樣。
2. **「越平越該先補」不成立**：最平、中間、最會動的三份，先補都少賺 0.20%～0.26%，和平不平無關。
3. **跟佳能、新漢一樣平的（日振幅 20% 以下）很少見**：平盤以上全部二攻只有 33 筆有下凹，先補 +1.15%、抱著 +1.24%，差 −0.09%（t −0.5），分不出來。佳能（14%）排在最平的 0.2%、新漢（17%）排在 1%。
4. 等回彈一根才補（−0.29%，t −4.5）、12:00 直接補（−0.48%，t −7.2）更差。要先補的話，補在下凹是三種裡最不虧的。
5. 先補的好處是起伏小：每筆標準差 2.5% → 1.8%。
6. 平的而且沒出現下凹的，抱到 13:20 幾乎白做（主打 72 筆 +0.09%，全部 136 筆 −0.08%）：可以想的是「太平又跌不下去」，不是「跌出下凹」。只是看到的現象，沒另外驗證。

"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t = report(load())
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(HEAD + t)
    sys.stdout.reconfigure(encoding="utf-8")
    print(t)


if __name__ == "__main__":
    main()

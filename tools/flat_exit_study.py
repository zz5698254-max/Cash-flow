"""早盤空單，盤中橫盤太平太久，12 點左右跌出一個下凹就先補，有沒有比抱到 13:20 好（使用者 12/30：12/29 佳能、12/30 新漢都這樣補）。

看成績以前寫死的（門檻照兩個例子的樣子定，不調）：
  有多平＝10:00～11:30 這 18 根 5 分 K 的最高減最低 ÷ 收盤 ÷ 前 20 天平均日振幅；用 2020～2024 的三分位切三份（佳能 0.14、新漢 0.17）
  下凹＝12:00～12:55 之間，第一根最低跌破前面 12 根（1 小時）最低的 5 分 K；補在那根收盤。沒出現就照舊抱到 13:20
  另外兩種補法：A 下凹之後等第一根收紅、收高過前一根收盤才補（補在回彈那根收盤）；B 不看走勢，12:00 直接補
  只算 12:00 還沒停損的；每筆拿「先補」減「抱到 13:20」（同一筆，滑價一樣、互相抵消），t 以日期分群
  要說先補比較好：最平那份的差是正的、t 約 3、2020～2024 和最近兩年同方向
  第二部分（使用者更正：不是早盤平，是早盤先出高、空進去，之後平很久），也是看成績以前寫死的：
    出高＝進場以前的最高比昨收高 ≥0.3 個日振幅，而且到 12:00 都沒再過那個高（佳能 0.52、新漢 0.34）
    平多久＝從最高那根的下一根到 12:00，高低差一直 ≤0.25 個日振幅的最長一段有幾根（佳能約 2 小時 0.23、新漢約 2 小時 0.17）；≥18 根（1.5 小時）算平很久
    下凹、補法、比較方式同上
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


HIGH, BOX, LONG = .30, .25, 18


def early(d: list, e: int, pc: float, adr: float) -> tuple[bool, int]:
    """(進場前有沒有出高而且到 12:00 都沒再過, 出高以後到 12:00 最長的一段橫盤有幾根)。e＝進場那根是 d 的第幾個。"""
    h = max(range(e + 1), key=lambda i: (d[i][2], i))
    aft = [b for b in d[h + 1:] if b[0] < S12]
    ok = d[h][2] / pc - 1 >= HIGH * adr and all(b[2] <= d[h][2] + 1e-9 for b in aft)
    best = i = 0
    for j in range(len(aft)):
        while max(b[2] for b in aft[i:j + 1]) - min(b[3] for b in aft[i:j + 1]) > BOX * adr * pc + 1e-9:
            i += 1
            if i > j:
                break
        best = max(best, j + 1 - i)
    return ok, best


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
    hi, n = early(d, v["e"], v["pc"], adr)
    return {"day": v["day"], "hi": hi, "n": n, "f": f, "hold": hold, "stop": stopped, "now": ret(px, d[at][1]), "dip": i is not None, "dipr": ret(px, d[i][4]) if i is not None else hold,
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
    o = ["# 第一部分：只看 10:00～11:30 平不平（量錯題目，當對照）", "", f"{min(r['day'] for r in P)}～{max(r['day'] for r in P)}，12:00 還沒停損、平盤以上的二攻空單 {len(P):,} 筆。三分位切在日振幅的 {a:.0%}、{b:.0%}（佳能 14%、新漢 17%）。"]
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


def report2(P: list) -> str:
    def grp(S):
        H = [r for r in S if r["hi"]]
        return [("出高後平 ≥2 小時", [r for r in H if r["n"] >= 24]), ("出高後平 1.5～2 小時", [r for r in H if LONG <= r["n"] < 24]), ("**出高後平 ≥1.5 小時（合計）**", [r for r in H if r["n"] >= LONG]),
                ("出高後平 1～1.5 小時", [r for r in H if 12 <= r["n"] < LONG]), ("出高後沒平到 1 小時", [r for r in H if r["n"] < 12]), ("沒有出高", [r for r in S if not r["hi"]])]
    o = ["", "# 第二部分：早盤先出高、空進去，之後平很久（使用者的意思）"]
    for w, S in (("主打那組", [r for r in P if r["best"]]), ("平盤以上的全部二攻", P)):
        for t, k, D in (("下凹就補", "dipr", [r for r in S if r["dip"]]), ("有下凹的，等回彈一根才補", "turnr", [r for r in S if r["dip"]]), ("不看走勢，12:00 直接補", "now", S)):
            o += ["", f"### {w}：{t}"] + HD + [row(n, g, k) for n, g in grp(D)]
        o += ["", "沒出現下凹、抱到 13:20 的：" + "；".join(f"{n} {len(g)} 筆 {sum(r['hold'] for r in g) / max(1, len(g)):+.2%}" for n, g in grp([r for r in S if not r["dip"]]))]
    return "\n".join(o) + "\n"


HEAD = """# 早盤出高、空進去之後平很久，12 點左右的下凹先補

產生：`python tools/flat_exit_study.py --out validation/2026-12-30_橫盤太久先補.md`

## 結論（12/30，照使用者的更正重寫）

使用者的意思是「早盤先出高、空進去，之後平很久」，不是早盤特別平。第一次只量 10:00～11:30 平不平，題目量錯了；第二部分才是照他的講法量的，佳能（12/29）、新漢（12/30）兩檔都抓得到（出高後各平 27、25 根，下凹都在 12:00 那根）。

1. **還是沒有「先補比較好」的依據，但也沒有明顯比較差**：主打那組，出高後平 1.5 小時以上又跌出下凹的 118 筆，先補 +1.52%、抱到 13:20 +1.66%，差 −0.14%（t −1.2），分不出來；先補比較好的只有 36%。平 2 小時以上的 41 筆差 −0.17%（t −1.0）。
2. **「平太久，後面剩不多」方向對**：先補少賺的，平 1.5 小時以上 0.14%、1～1.5 小時 0.21%、沒平到 1 小時 0.41%（t −3.0）。會動的單不要先補；平很久的先補代價小，但沒有變成好處。
3. 等回彈一根才補 −0.18%（t −1.9）、12:00 直接補 −0.43%（t −4.6），都比補在下凹差。
4. 起伏變小：每筆標準差 1.8% → 1.5%。
5. 出高後平很久、到 12:55 都沒跌出下凹的，抱到 13:20 幾乎白做（主打 45 筆 +0.13%、全部 86 筆 −0.09%，還沒扣滑價）。順帶看到的，沒另外驗證，不能當規則。

第一部分（只看 10:00～11:30 平不平）留著當對照：三份都是先補少賺 0.20%～0.26%，t −1.7～−2.3。

"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    P = load()
    t = report(P) + report2(P)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(HEAD + t)
    sys.stdout.reconfigure(encoding="utf-8")
    print(t)


if __name__ == "__main__":
    main()

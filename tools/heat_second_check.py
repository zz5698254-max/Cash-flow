"""現行二攻（主打那組、平盤以上、空得到的）在「昨天大盤冷」之後有沒有比較好：拿 2023-07 以後驗一次（使用者 2027-01-02 同意）。

看成績以前寫死，看完不改、不換切點、不換分組：
  冷＝昨天全市場（成交值 ≥2,000 萬的普通股）上漲的不到一半（lab_mkt 的 up < .5），其他＝熱。找規則那段（A）116 筆 +0.60% 比 340 筆 −0.01%，差 t 1.5
  資料＝lab 的 base.pkl（現行策略主打那組，扣 2 折手續費、稅、進出各滑半檔）；B＝2023-07～2024-11＋2025-07～2025-12，C＝2026
  算「有用」要四條都過：① B 冷的比熱的好 ② C 冷的比熱的好 ③ B＋C 合起來，差的 t（同一天的算一群）≥2 ④ B＋C 冷的平均 >0、t ≥2
  「熱的不要做」另外要 B＋C 熱的平均 ≤0，不然最多只能排先後
  四條沒全過＝這個條件對現行二攻不用，不再拿同一批資料換切點試；全過＝往後追蹤，照樣先問使用者才改看盤頁

  python tools/heat_second_check.py
"""
from __future__ import annotations

import json
import math
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lab as L  # noqa: E402
import lab_mkt as K  # noqa: E402

CUT = .5


def diff(a: list, b: list) -> tuple:
    """兩組 [(日, 報酬)] 的平均差和以日期分群的 t。"""
    ma, mb = (sum(v for _, v in x) / len(x) for x in (a, b))
    g: dict = {}
    for x, m, s in ((a, ma, 1), (b, mb, -1)):
        for d, v in x:
            g[d] = g.get(d, 0) + s * (v - m) / len(x)
    se = math.sqrt(sum(v * v for v in g.values()))
    return ma - mb, (ma - mb) / se if se else 0.


def verdict(B: tuple, C: tuple) -> dict:
    """B、C 各是 (冷, 熱)。"""
    cold, hot = B[0] + C[0], B[1] + C[1]
    m, t = L.tstat(cold)
    r = {"B 冷的比較好": diff(*B)[0] > 0, "C 冷的比較好": diff(*C)[0] > 0, "差 t≥2": diff(cold, hot)[1] >= 2, "冷的平均>0、t≥2": m > 0 and t >= 2}
    return {**r, "有用": all(r.values()), "熱的可以不做": all(r.values()) and L.tstat(hot)[0] <= 0}


def split(base: dict, heat: dict, gate: str) -> tuple:
    out: tuple = ([], [])
    for (d, _), v in sorted(base.items()):
        h = heat.get(d.isoformat())
        if L.gate_of(d) == gate and h:
            out[h["up"] >= CUT].append((d, v[2]))
    return out


def line(x: list) -> str:
    m, t = L.tstat(x)
    s = sorted(v for _, v in x)
    k = len(s) - max(1, len(s) // 20)
    return f"{len(x)} 筆 {m:+.2%}（t {t:.1f}）中位 {s[len(s) // 2]:+.2%} 賺的 {sum(v > 0 for v in s) / len(s):.0%} 去掉最好 5% {sum(s[:k]) / k:+.2%}"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    with open(f"{L.CACHE}/base.pkl", "rb") as f:
        base = pickle.load(f)
    with open(K.OUT, encoding="utf-8") as f:
        M = json.load(f)
    if M["v"] != K.version():
        raise SystemExit("先跑 python tools/lab_mkt.py build")
    S = {g: split(base, M["x"], g) for g in "ABC"}
    S["B＋C"] = (S["B"][0] + S["C"][0], S["B"][1] + S["C"][1])
    for g, (c, h) in S.items():
        d, t = diff(c, h)
        print(f"{g}\n  冷 {line(c)}\n  熱 {line(h)}\n  差 {d:+.2%}（t {t:.1f}）")
    for y in range(2020, 2027):
        c, h = ([v for g in "ABC" for v in S[g][k] if v[0].year == y] for k in (0, 1))
        if c and h:
            print(y, f"冷 {len(c)} 筆 {L.tstat(c)[0]:+.2%}｜熱 {len(h)} 筆 {L.tstat(h)[0]:+.2%}")
    print(verdict(S["B"], S["C"]))


if __name__ == "__main__":
    main()

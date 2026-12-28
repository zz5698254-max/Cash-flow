"""近 5 日的日 K 型態，哪一種做空期望值比較高（使用者 12/28）。

使用者的直覺：「前面有出高，後來不管有收的比影線低，或當日價位低於影線，機會會更大一點」＝上面有人套牢。
看成績以前寫死的：
  出高影線  近 5 天裡某一根的最高價是它往前 20 天的最高，而且留上影線（上影線＞全長 1/3、≥ 股價 1%，和以前的上影線研究同一個門檻；紅黑都算）
  影線下面  A 那根之後，昨天收在影線下面（影線底＝那根開收較高的一邊）；B 當日價位在影線下面（二攻＝訊號那根收盤，盲空＝開盤）；A 或 B 任一個就算使用者說的
  直覺成立  二攻：影線下面的減其他的，差 >0、t ≥2，而且 2020～2024 和最近兩年同方向
另外列 14 種近 5 日型態（SHAPES），先用 2020～2024 找，t ≥2 的才拿最近兩年驗，同方向而且兩段合起來 t 約 3 才算數。
三種樣本：二攻全部、二攻主打那組（上方區間＋還在 40 均上面）、09:05 盲空（收漲停的隔天開盤才補）。都用沒抽過的訊號、2 折成本、沒算滑價，t 以日期分群。
  python tools/five_day_study.py --out validation/2026-12-28_近5日日K型態.md
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import review_rules_study as R  # noqa: E402
import two_bar_study as T  # noqa: E402


def shadow(b: tuple) -> bool:
    u = b[1] - max(b[0], b[3])
    return b[1] > b[2] and u > (b[1] - b[2]) / 3 and u >= .01 * b[3]


def peaks(k: list) -> list:
    """近 5 天的出高影線：(幾天前，1＝昨天；影線底；最高)。"""
    return [(j, max(k[-j][0], k[-j][3]), k[-j][1]) for j in range(1, 6) if shadow(k[-j]) and k[-j][1] >= max(x[1] for x in k[-j - 20:len(k) - j + 1]) - 1e-9]


def below(v: dict) -> tuple:
    """(A 昨天收在影線下面, B 當日價位在影線下面, 有沒有出高影線)。"""
    ps, c = peaks(v["k"]), v["k"][-1][3]
    return any(j > 1 and c < lo for j, lo, _ in ps), any(v["p"] < lo for _, lo, _ in ps), bool(ps)


def shape(v: dict) -> dict:
    k, a = v["k"][-6:], v["f"]["adr"]
    o, h, lo, c = zip(*[x[:4] for x in k[-5:]])
    c0, pc = k[0][3], c[-1]
    age = max(range(5), key=lambda i: (h[i], i))                                 # 同價取最近的
    chg = [y / x - 1 for x, y in zip((c0, *c), c)]
    return {"age": 5 - age, "off": (max(h) / pc - 1) / a, "chg": chg, "rng4": (max(h[:4]) / min(lo[:4]) - 1) / a, "o": o, "h": h, "lo": lo, "c": c, "adr": a, "b4": (c[3] / c0 - 1) / a}


SHAPES = [
    ("5 天最高在昨天", lambda s: s["age"] == 1),
    ("5 天最高在 2～3 天前", lambda s: s["age"] in (2, 3)),
    ("5 天最高在 4～5 天前", lambda s: s["age"] >= 4),
    ("昨收離 5 天最高 1 個日振幅以上", lambda s: s["off"] >= 1),
    ("昨收就在 5 天最高附近（0.25 個日振幅內）", lambda s: s["off"] <= .25),
    ("前 4 天橫盤（1.5 個日振幅內），昨天收過它的最高", lambda s: s["rng4"] <= 1.5 and s["c"][4] > max(s["h"][:4])),
    ("昨天一根收過前 4 天最高（不管有沒有橫盤）", lambda s: s["c"][4] > max(s["h"][:4])),
    ("前 4 天跌 1 個日振幅以上，昨天反彈", lambda s: s["b4"] <= -1),
    ("連漲 3 天以上", lambda s: all(x > 0 for x in s["chg"][-3:])),
    ("昨天留上影線", lambda s: shadow((s["o"][4], s["h"][4], s["lo"][4], s["c"][4]))),
    ("昨天跳空（最低高過前天最高）", lambda s: s["lo"][4] > s["h"][3]),
    ("前 4 天裡有長黑（一天跌 0.7 個日振幅以上）", lambda s: min(s["chg"][:4]) <= -.7 * s["adr"]),
    ("低點一天比一天高（連 4 天）", lambda s: all(x < y for x, y in zip(s["lo"], s["lo"][1:]))),
    ("前 4 天高點一天比一天低，昨天也沒過", lambda s: s["h"][0] > s["h"][1] > s["h"][2] > s["h"][3] and s["h"][4] < s["h"][0]),
]


def pts(g: list) -> list:
    return [(v["day"], v["r3"]) for v in g]


def cell(g: list) -> str:
    if len(g) < 20:
        return f"{len(g)} 筆"
    s = R.stat(pts(g))
    return f"{s[0]:,} 筆 {s[1]:+.2%}"


def diff(a: list, b: list) -> tuple | None:
    return R.diff_t(pts(a), pts(b)) if min(len(a), len(b)) >= 20 else None


def show(d: tuple | None) -> str:
    return "太少" if d is None else f"{d[0]:+.2%}（{d[1]:.1f}）"


def halves(a: list, b: list) -> tuple:
    return tuple(diff([v for v in a if v["per"] == p], [v for v in b if v["per"] == p]) for p in ("old", "recent"))


def hunch(nm: str, G: list) -> list:
    ab = {id(v): below(v) for v in G}
    hit = lambda v: ab[id(v)][0] or ab[id(v)][1]                                 # noqa: E731
    o = ["", f"### {nm}（{len(G):,} 筆，全部都做 {cell(G).split()[-1]}）", "", "| | 筆數、每筆 | 賠錢 | 停損 | 上去空間 | 下殺空間 |", "|---" * 6 + "|"]
    sets = [("影線下面（A 或 B）＝你說的", [v for v in G if hit(v)]), ("　A 昨天收在影線下面", [v for v in G if ab[id(v)][0]]), ("　B 當日價位在影線下面", [v for v in G if ab[id(v)][1]]),
            ("　只有 B（昨天那根，或收在影線裡、今天才掉下來）", [v for v in G if ab[id(v)][1] and not ab[id(v)][0]]),
            ("有出高影線，但價位在影線裡或上面", [v for v in G if ab[id(v)][2] and not hit(v)]), ("近 5 天沒有出高影線", [v for v in G if not ab[id(v)][2]])]
    for n, g in sets:
        o.append(f"| {n} | {cell(g)} | " + (f"{sum(v['r3'] < 0 for v in g) / len(g):.0%} | {'—' if not any(v['stop'] for v in G) else format(T.avg(g, 'stop'), '.0%')} | {T.avg(g, 'up'):.2%} | {T.avg(g, 'dn'):.2%} |" if len(g) > 19 else "| | | |"))
    o += ["", "| 差（t） | 兩段合計 | 2020～2024 | 最近兩年 |", "|---" * 4 + "|"]
    for n, a, b in (("影線下面減其他", sets[0][1], [v for v in G if not hit(v)]), ("A 減其他", sets[1][1], [v for v in G if not ab[id(v)][0]]), ("B 減其他", sets[2][1], [v for v in G if not ab[id(v)][1]]),
                    ("影線下面減「有影線、在裡面或上面」", sets[0][1], sets[4][1])):
        o.append(f"| {n} | {show(diff(a, b))} | " + " | ".join(map(show, halves(a, b))) + " |")
    return o


def library(sets: list) -> list:
    o = []
    for nm, G in sets:
        F = {id(v): shape(v) for v in G}
        o += ["", f"### {nm}（{len(G):,} 筆）", "", "| 型態 | 符合 | 不符合 | 2020～2024 差（t） | 最近兩年差（t） | 合計差（t） |", "|---" * 6 + "|"]
        for n, fn in SHAPES:
            a, b = [v for v in G if fn(F[id(v)])], [v for v in G if not fn(F[id(v)])]
            o.append(f"| {n} | {cell(a)} | {cell(b)} | " + " | ".join(map(show, (*halves(a, b), diff(a, b)))) + " |")
    return o


def early(v: dict, n: int = 5) -> bool:
    """近 n 天的最高點不在昨天：昨天的高沒過前面 n−1 天的高。"""
    return max(x[1] for x in v["k"][-n:-1]) > v["k"][-1][1]


def topped(v: dict) -> bool:
    """近 5 天最高的那根（不是昨天）有留上影線。"""
    h = max(x[1] for x in v["k"][-5:])
    return any(v["k"][-j][1] >= h - 1e-9 and shadow(v["k"][-j]) for j in range(2, 6))


def versus(nm: str, a: list, b: list) -> str:
    return f"| {nm} | {cell(a)} | {cell(b)} | " + " | ".join(map(show, (*halves(a, b), diff(a, b)))) + " |"


def apart(sets: list) -> list:
    """看了上面的表才拆的：是「高點在前面」還是「影線」的功勞、換天數會不會消失、是不是漲停或波動造成的。"""
    hd = ["", "| | 符合 | 不符合 | 2020～2024 差（t） | 最近兩年差（t） | 合計差（t） |", "|---" * 6 + "|"]
    o = ["", "## 拆開看（看了上面才切的，只算線索）", "", "高點在前面＝近 5 天的最高點不在昨天，也就是昨天反彈沒過前面的高。"] + hd
    for nm, G in sets:
        o.append(versus(f"{nm}：高點在前面（不符合＝昨天又創 5 天新高）", [v for v in G if early(v)], [v for v in G if not early(v)]))
        e = [v for v in G if early(v)]
        o.append(versus(f"{nm}：高點在前面裡，最高那根有上影線", [v for v in e if topped(v)], [v for v in e if not topped(v)]))
        o.append(versus(f"{nm}：高點在前面裡，出高影線而且收在下面", [v for v in e if below(v)[0]], [v for v in e if not below(v)[0]]))
    best = sets[1][1]
    o += ["", "主打那組，換條件看會不會消失："] + hd
    o += [versus(f"昨天的高沒過前 {n - 1} 天", [v for v in best if early(v, n)], [v for v in best if not early(v, n)]) for n in (3, 4, 5, 7, 10, 20)]
    chg = lambda v: v["k"][-1][3] / v["k"][-2][3] - 1                            # noqa: E731
    for nm, key, bins in (("昨漲", chg, ((.03, .05, "3～5%"), (.05, .095, "5～9.5%"), (.095, 9, "漲停"))), ("平常一天的振幅", lambda v: v["f"]["adr"], ((0, .055, "5.5% 以下"), (.055, .07, "5.5～7%"), (.07, 9, "7% 以上")))):
        for lo, hi, w in bins:
            g = [v for v in best if lo <= key(v) < hi]
            o.append(versus(f"{nm} {w}：高點在前面", [v for v in g if early(v)], [v for v in g if not early(v)]))
    o += ["", "| 主打那組 | 筆數、每筆 | 賠錢 | 停損 | 上去空間 | 下殺空間 | 拿掉最好的 5% |", "|---" * 7 + "|"]
    for nm, g in (("高點在前面", [v for v in best if early(v)]), ("昨天又創 5 天新高", [v for v in best if not early(v)])):
        z = sorted((v["r3"] for v in g), reverse=True)[len(g) // 20:]
        o.append(f"| {nm} | {cell(g)} | {sum(v['r3'] < 0 for v in g) / len(g):.0%} | {T.avg(g, 'stop'):.0%} | {T.avg(g, 'up'):.2%} | {T.avg(g, 'dn'):.2%} | {sum(z) / len(z):+.2%} |")
    ys = sorted({v["day"].year for v in best})
    o += ["", "| 主打那組，每年 | " + " | ".join(map(str, ys)) + " |", "|---" * (len(ys) + 1) + "|"]
    return o + [f"| {nm} | " + " | ".join(cell([v for v in best if v["day"].year == y and early(v) is w]) for y in ys) + " |" for nm, w in (("高點在前面", True), ("昨天又創 5 天新高", False))]


def report(P: list, Q: list) -> str:
    best = [v for v in Q if v["best"]]
    sets = [("二攻，全部", Q), ("二攻，上方區間＋還在 40 均上面", best), ("09:05 盲空", P)]
    o = ["# 近 5 日日 K 型態，哪一種做空比較好", "", __doc__.split("\n\n")[1].split("\n  python")[0], "", "## 結論（12/28）", "",
         "1. 照原話（A 或 B 任一個）沒過：二攻全部的差是 0（t 0.0），主打那組 +0.83%（t 2.0）但只有 82 筆，盲空反而是 −0.26%（t −2.3）。",
         "2. 前半句方向對：前面出高、後來收在影線下面（A），三種樣本、兩段時間都是正的，但合計最高只有 t 1.9。後半句沒有幫助：昨天才留影線（或昨天還收在影線裡）、今天才掉到下面的，二攻 564 筆只有 +0.13%。",
         "3. 有用的是「高點在前面」，不是影線：主打那組裡，近 5 天最高點不在昨天的 657 筆 +0.85%，昨天又創 5 天新高的 688 筆 +0.40%（t 2.6）。最高那根有沒有上影線沒差（+0.82% 對 +0.88%）。",
         "4. 14 種型態裡，主打那組 t 最高的就是這條；三種樣本、兩段時間 6 格全部同方向，主打那組 7 年有 6 年比較好（2025 年相反）。3～5 天都成立，拉長到 7 天以上就淡掉。",
         "5. 沒到事先說的 t 3，而且看了 14 種、三種樣本，只算線索。昨天又創新高的還是正的，拿來排先後可以，還不能當成不做的理由。",
         "6. 「昨天留上影線」對隔天做空不加分，三種樣本、兩段時間都略差（盲空 −0.21%，t −2.8）：剛留的影線不等於壓力。", "", "## 你的直覺：出高留影線，之後在影線下面"]
    for nm, G in sets:
        o += hunch(nm, G)
    return "\n".join(o + ["", "## 14 種近 5 日型態"] + library(sets) + apart(sets)) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t = report(T.blind()[0], T.second())
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    sys.stdout.reconfigure(encoding="utf-8")
    print(t)


if __name__ == "__main__":
    main()

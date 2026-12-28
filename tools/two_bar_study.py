"""日 K 連噴之後做空，是不是比較容易失敗；日 K 能不能估出「上去空間」和「下殺空間」（使用者 12/28）。

使用者的說法：「一根接著一根漲的，例如當日前已噴兩根＋15% 以上，通常做空失敗率很高」「日 K 至少能讓我估是否還有上去空間與下殺空間」。
看成績以前寫死的：
  連噴兩根  昨天、前天都收漲，兩天合計漲 15% 以上（使用者舉的例子）；另列合計不到 8%、8～12%、12～15%、15～18%、18% 以上（≈兩根漲停）看有沒有越噴越糟
  連漲一段  從這一波第一根收漲算起的累積漲幅 15% 以上（不限兩根）
  上去空間  離 60 天最高還有多遠（0＝已經在最高）；下殺空間  昨收比 5 日均線高多少；對照用平常一天的振幅（前 20 天平均）
兩種做空都看：
  ① 09:05 盲空抱到收盤、不停損：名單 A、≥50 元、非套牢、昨漲 ≥3% 的每一個股票日，不管有沒有訊號
  ② 二攻：四批排查都沒抽到的訊號，另外看上方區間＋還在 40 均上面那一組
失敗＝賠錢（扣 2 折成本後）；二攻另看停損率。上去／下殺＝①從開盤、②從進場價，到當天最高／最低，不管停損。
收漲停的買不回來，回測卻當成用收盤價補得到；另外算一個「收漲停就隔天開盤才補」的版本（看了第一版結果、發現收漲停的比例差很多以後加的，兩個版本都列）。
2020-04～2026-12，2 折成本、沒算滑價，t 以日期分群。使用者的說法算成立：連噴兩根的失敗率比其他高、t ≥2，而且每筆報酬也比較低。
  python tools/two_bar_study.py --out validation/2026-12-28_日K連噴兩根做空.md
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import history_ext as H  # noqa: E402
import intraday as I  # noqa: E402
import list_age_study as A  # noqa: E402
import review_batch3_study as Y  # noqa: E402
import review_batch4 as F  # noqa: E402
import review_rules_study as R  # noqa: E402
import sample_review as S  # noqa: E402
import sj_backtest as B  # noqa: E402
from market_data import load  # noqa: E402

BINS = (("不到 8%", -9, .08), ("8～12%", .08, .12), ("12～15%", .12, .15), ("15～18%", .15, .18), ("18% 以上", .18, 9))
ADRS = (("5% 以下", 0, .05), ("5～7%", .05, .07), ("7% 以上", .07, 9))


def at_limit(c: float, pc: float) -> bool:
    t = I.tick(pc * 1.1)
    return c >= int(pc * 1.1 / t + 1e-6) * t - 1e-6


def real(r2: float, nx: float | None) -> float:
    """收漲停、隔天開盤才補：nx＝隔天開盤比收盤高多少；沒鎖住是 None。"""
    return r2 if nx is None else r2 - nx * (1 - r2 - A.FULL * .4 - A.TAX)


def feats(k: list) -> dict:
    """k＝到前一天為止的日 K，一列＝開高低收…。"""
    c = [x[3] for x in k]
    n = 0
    while n + 1 < len(c) and c[-1 - n] > c[-2 - n]:
        n += 1
    m = k[-20:]
    return {"g2": c[-1] / c[-3] - 1, "two": n >= 2, "n": n, "run": c[-1] / c[-1 - n] - 1 if n else 0., "offh": max(x[1] for x in k[-60:]) / c[-1] - 1,
            "b5": c[-1] / (sum(c[-5:]) / 5) - 1, "adr": sum((x[1] - x[2]) / x[3] for x in m) / len(m)}


def spurt(f: dict) -> bool:
    return f["two"] and f["g2"] >= .15


def run15(f: dict) -> bool:
    return f["run"] >= .15


def _day(job: tuple) -> tuple:
    path, rows = job
    d = [b for b in load(path) if b.volume > 0]
    ix = {b.time(8).date(): i for i, b in enumerate(d)}
    out, bad = [], 0
    for r in rows:
        i = ix.get(r["day"])
        if i is None or i < 61 or abs(d[i - 1].close / d[i - 2].close - 1 - r["prev"]) > .002:      # Yahoo 日 K 和回測用的對不上就不算
            bad += 1
            continue
        b = d[i]
        nx = d[i + 1].open / b.close - 1 if at_limit(b.close, d[i - 1].close) and i + 1 < len(d) else None
        k = [(x.open, x.high, x.low, x.close) for x in d[i - 60:i]]
        out.append({"day": r["day"], "sym": r["sym"], "f": feats(k), "k": k[-26:], "p": b.open, "r2": A.cheap(r["r"]["blind"]), "r3": real(A.cheap(r["r"]["blind"]), nx),
                    "up": b.high / b.open - 1, "dn": 1 - b.low / b.open, "lock": b.close / d[i - 1].close - 1 >= .095, "stop": False, "per": r["per"]})
    return out, bad


def blind(jobs: int = 4) -> tuple:
    with open(f"{H.HIST}/age_rows.pkl", "rb") as f:
        rows = [{**r, "per": "old"} for r in pickle.load(f)[0] if r["day"] >= H.START]
    with open(f"{B.ROOT}/data/raw/strong_rows.pkl", "rb") as f:
        rows += [{**{k: r[k] for k in ("day", "sym", "prev", "trap", "r")}, "per": "recent"} for r in pickle.load(f)]
    by: dict = {}
    for r in rows:
        if r["prev"] >= .03 and not r["trap"] and "blind" in r["r"]:
            by.setdefault(f"{H.DAILY if r['per'] == 'old' else B.ROOT + '/data/raw/daily5y'}/{r['sym']}_1d_5y.json", []).append(r)
    with Pool(jobs) as p:
        x = list(p.imap_unordered(_day, sorted(by.items()), chunksize=16))
    return sorted((v for a, _ in x for v in a), key=lambda v: (v["day"], v["sym"])), sum(b for _, b in x)


def second() -> list:
    with open(S.OUT, encoding="utf-8") as f:
        seen = {r["id"] for r in json.load(f)}
    out, daily = [], {}
    for v in F.held(seen).values():
        bs = [b for b in v["d"][v["e"]:] if b[0] * 5 <= 260]
        old, nx = v["day"] <= H.END, None
        if v["why"] != "stop" and at_limit(bs[-1][4], v["pc"]):                   # 抱到 13:20 時鎖在漲停
            q = f"{H.DAILY if old else B.ROOT + '/data/raw/daily5y'}/{v['sym']}_1d_5y.json"
            if q not in daily:
                daily[q] = [b for b in load(q) if b.volume > 0]
            nx = next((b.open / a.close - 1 for a, b in zip(daily[q], daily[q][1:]) if a.time(8).date() == v["day"]), 0.)
        out.append({"day": v["day"], "sym": v["sym"], "f": feats(v["k"]), "k": v["k"][-26:], "p": v["b"]["p"], "r2": v["r2"], "r3": real(v["r2"], nx), "up": max(b[2] for b in bs) / v["px"] - 1, "dn": 1 - min(b[3] for b in bs) / v["px"],
                    "lock": v["d"][-1][4] / v["pc"] - 1 >= .095, "stop": v["why"] == "stop", "per": "old" if old else "recent", "pos": v["pos"], "upz": v["up"],
                    "best": v["up"] and v["pos"] == 2 and not v["b"]["over"]})
    return out


def avg(g: list, k: str) -> float:
    return sum(v[k] for v in g) / len(g)


def gap(a: list, b: list, fn) -> tuple:
    return R.diff_t([(v["day"], fn(v)) for v in a], [(v["day"], fn(v)) for v in b])


def row(nm: str, g: list, st: bool) -> str:
    if len(g) < 20:
        return f"| {nm} | {len(g)} 筆，太少 |" + " |" * (6 + st)
    s = R.stat(Y.pt(g))
    return f"| {nm} | {s[0]:,} | {1 - s[3]:.0%} | " + (f"{avg(g, 'stop'):.0%} | " if st else "") + f"{s[1]:+.2%}（{s[2]:.1f}） | {avg(g, 'up'):.2%} | {avg(g, 'dn'):.2%} | {avg(g, 'lock'):.1%} |"


def judge(nm: str, a: list, b: list, st: bool) -> str:
    c = [gap(a, b, fn) for fn in [lambda v: v["r2"] < 0] + ([lambda v: v["stop"]] if st else []) + [lambda v: v["r2"], lambda v: v["up"], lambda v: v["dn"], lambda v: v["lock"]]]
    h = [gap([v for v in a if v["per"] == p], [v for v in b if v["per"] == p], lambda v: v["r2"])[0] if sum(v["per"] == p for v in a) > 19 else None for p in ("old", "recent")]
    return f"| {nm} | " + " | ".join(f"{d:+.1%}（{t:.1f}）" if i <= st or i == len(c) - 1 else f"{d:+.2%}（{t:.1f}）" for i, (d, t) in enumerate(c)) + " | " + "／".join("太少" if x is None else f"{x:+.2%}" for x in h) + " |"


def section(nm: str, G: list, st: bool) -> list:
    hd = "| | 筆數 | 失敗率 | " + ("停損率 | " if st else "") + "每筆（t） | 上去空間 | 下殺空間 | 收漲停 |"
    a, b = [v for v in G if spurt(v["f"])], [v for v in G if not spurt(v["f"])]
    c, d = [v for v in G if run15(v["f"])], [v for v in G if not run15(v["f"])]
    o = ["", f"### {nm}（{len(G):,} 筆）", "", hd, "|---" * (7 + st) + "|", row("連噴兩根，合計 15% 以上", a, st), row("其他", b, st)]
    o += [row(f"連漲兩根，合計 {n}", [v for v in G if v["f"]["two"] and lo <= v["f"]["g2"] < hi], st) for n, lo, hi in BINS]
    o += [row("昨天才漲第一根", [v for v in G if not v["f"]["two"]], st), row("這一波累積漲 15% 以上（不限兩根）", c, st)]
    o += ["", "| 差多少（t） | 失敗率 | " + ("停損率 | " if st else "") + "每筆 | 上去空間 | 下殺空間 | 收漲停 | 每筆：舊／近兩年 |", "|---" * (7 + st) + "|"]
    return o + [judge(n, x, y, st) for n, x, y in (("連噴兩根減其他", a, b), ("這一波 15% 以上減其他", c, d)) if len(x) > 19]


def fifth(G: list, key) -> tuple:
    s = sorted(G, key=key)
    k = len(s) // 5
    return s[:k], s[-k:]


def rooms(nm: str, G: list) -> list:
    o = ["", f"### {nm}", "", "| 日 K 上看的東西 | 最少的 1/5 | 上去／下殺 | 最多的 1/5 | 上去／下殺 | 上去的差（t） | 下殺的差（t） | 用平常振幅除過：上去的差（t） | 下殺的差（t） | 每筆報酬的差（t） |", "|---" * 10 + "|"]
    for n, k in (("平常一天的振幅", "adr"), ("離 60 天最高多遠（上去空間）", "offh"), ("比 5 日均線高多少（下殺空間）", "b5"), ("前兩天合計漲幅", "g2")):
        a, b = fifth(G, lambda v: (v["f"][k], v["day"], v["sym"]))
        c = [gap(b, a, fn) for fn in (lambda v: v["up"], lambda v: v["dn"], lambda v: v["up"] / v["f"]["adr"], lambda v: v["dn"] / v["f"]["adr"], lambda v: v["r2"])]
        f = lambda g: f"{sum(v['f'][k] for v in g) / len(g):.1%} | {avg(g, 'up'):.2%}／{avg(g, 'dn'):.2%}"      # noqa: E731
        o.append(f"| {n} | {f(a)} | {f(b)} | " + " | ".join(f"{d:+.2%}（{t:.1f}）" if i in (0, 1, 4) else f"{d:+.2f} 倍（{t:.1f}）" for i, (d, t) in enumerate(c)) + " |")
    return o


def same_adr(nm: str, G: list, st: bool) -> list:
    """同樣的平常振幅裡再比，扣掉「本來就比較會動」的影響。"""
    o = ["", f"{nm}，同樣的平常振幅裡比（連噴兩根減其他）：", "", "| 平常一天的振幅 | 連噴兩根 | 其他 | 失敗率的差（t） | " + ("停損率的差（t） | " if st else "") + "每筆的差（t） |", "|---" * (5 + st) + "|"]
    for n, lo, hi in ADRS:
        g = [v for v in G if lo <= v["f"]["adr"] < hi]
        a, b = [v for v in g if spurt(v["f"])], [v for v in g if not spurt(v["f"])]
        if len(a) < 20:
            o.append(f"| {n} | {len(a)} 筆，太少 | {Y.cell(b)} | |" + " |" * (1 + st))
            continue
        c = [gap(a, b, fn) for fn in [lambda v: v["r2"] < 0] + ([lambda v: v["stop"]] if st else []) + [lambda v: v["r2"]]]
        o.append(f"| {n} | {Y.cell(a)} | {Y.cell(b)} | " + " | ".join(f"{d:+.1%}（{t:.1f}）" if i <= st else f"{d:+.2%}（{t:.1f}）" for i, (d, t) in enumerate(c)) + " |")
    return o


def tails(sets: list) -> list:
    """贏和輸各多大；收漲停隔天才補得到的話剩多少。"""
    o = ["", "## 收漲停就隔天開盤才補，還剩多少", "", "| | 筆數 | 賺的平均賺 | 賠的平均賠 | 賠 5% 以上 | 每筆（回測） | 每筆（鎖住隔天補） | 鎖住隔天補：舊／近兩年 |", "|---" * 8 + "|"]
    for nm, G in sets:
        for w, g in (("連噴兩根", [v for v in G if spurt(v["f"])]), ("其他", [v for v in G if not spurt(v["f"])])):
            a, b, z = [v["r3"] for v in g if v["r3"] > 0], [v["r3"] for v in g if v["r3"] <= 0], [(v["day"], v["r3"]) for v in g]
            h = [R.stat([(v["day"], v["r3"]) for v in g if v["per"] == p])[1] for p in ("old", "recent")]
            o.append(f"| {nm}・{w} | {len(g):,} | {sum(a) / len(a):+.2%} | {sum(b) / len(b):+.2%} | {sum(x <= -.05 for x in b) / len(g):.1%} | {avg(g, 'r2'):+.2%} | {R.stat(z)[1]:+.2%}（{R.stat(z)[2]:.1f}） | {h[0]:+.2%}／{h[1]:+.2%} |")
        a, b = [v for v in G if spurt(v["f"])], [v for v in G if not spurt(v["f"])]
        d = gap(a, b, lambda v: v["r3"])
        o.append(f"| {nm}・差（t） | | | | | {gap(a, b, lambda v: v['r2'])[0]:+.2%} | {d[0]:+.2%}（{d[1]:.1f}） | |")
    return o


def where(Q: list) -> list:
    """二攻：平常振幅 7% 以下、突然噴兩根的，落在哪一種位置（看了結果才切，只算線索）。"""
    o = ["", "## 平常一天振幅不到 7%、突然噴兩根的二攻（事後切的，只算線索）", "", "| 做在哪裡 | 連噴兩根 | 停損率 | 其他 | 停損率 | 每筆的差（t） |", "|---" * 6 + "|"]
    for nm, fn in (("全部", lambda v: True), ("上方區間＋還在 40 均上面", lambda v: v["best"]), ("上方區間，40 均附近或下面", lambda v: v["upz"] and v["pos"] < 2), ("下方區間", lambda v: not v["upz"])):
        g = [v for v in Q if v["f"]["adr"] < .07 and fn(v)]
        a, b = [v for v in g if spurt(v["f"])], [v for v in g if not spurt(v["f"])]
        d = gap(a, b, lambda v: v["r2"])
        o.append(f"| {nm} | {Y.cell(a)} | {avg(a, 'stop'):.0%} | {Y.cell(b)} | {avg(b, 'stop'):.0%} | {d[0]:+.2%}（{d[1]:.1f}） |")
    return o


def report(P: list, bad: int, Q: list) -> str:
    best, rest = ([v for v in Q if v["best"] is w] for w in (True, False))
    o = ["# 日 K 連噴兩根，做空是不是比較容易失敗", "", __doc__.split("\n\n")[1].split("\n  python")[0], "", "## 結論（12/28）", "",
         "1. 「連噴兩根後做空比較容易失敗」對一半。二攻的停損率 32% 對 23%（t 3.3）、賠 5% 以上的 3.3% 對 0.7%，失敗確實比較多、比較痛；但每筆報酬的差（−0.16%，t −0.9）還在運氣範圍內。",
         "2. 分界在做的位置。主打那組（上方區間＋還在 40 均上面）91 筆 +0.94%、停損率 26%，和其他的一樣，不必因為連噴跳過；這一組以外的 272 筆 −0.11%、停損率 34% 對 22%（t 3.9），每筆的差 −0.32%（t −1.5）。「以外」這一格是看了前兩格才補的，只算線索。",
         "3. 盲空：失敗率 44% 對 41%（t 2.9），收漲停 14.7% 對 8.2%（t 9.3）。回測每筆看起來比較好，但收漲停的改成隔天才補，優勢就不見了（+0.33% 對 +0.37%）。",
         "4. 日 K 估得出「會動多大」，估不出「往哪邊」：連噴、創高、離 5 日均線遠的，上去和下殺的空間一起變大，每筆報酬的差都沒過。",
         "5. 91 筆只有 81 天、集中在 2025～2026（57 筆），只能說沒有看到比較差，不能說連噴的比較好。",
         "6. 附帶看到：平常振幅最大的 1/5 比最小的 1/5，二攻每筆多 0.49%（t 3.4），主打那組多 0.48%（t 1.7）。原本只拿來當對照，不是事先要驗的，只算線索。", "", f"① 有 {bad} 個股票日的 Yahoo 日 K 和回測用的對不上，沒有算。", "", "## 連噴之後"]
    o += section("① 09:05 盲空，不停損", P, False) + section("② 二攻，全部", Q, True) + section("② 二攻，上方區間＋還在 40 均上面", best, True) + section("② 二攻，這一組以外的", rest, True)
    o += same_adr("① 盲空", P, False) + same_adr("② 二攻", Q, True)
    o += tails([("① 盲空", P), ("② 二攻", Q), ("② 上方＋40 均上面", best)]) + where(Q)
    o += ["", "## 日 K 估空間", "", "每列照日 K 上的那個量排序，拿最多的 1/5 減最少的 1/5。"] + rooms("① 09:05 盲空的股票日，從開盤算", P) + rooms("② 二攻，從進場價算", Q) + rooms("② 二攻，上方區間＋還在 40 均上面", best)
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t = report(*blind(), second())
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    sys.stdout.reconfigure(encoding="utf-8")
    print(t)


if __name__ == "__main__":
    main()

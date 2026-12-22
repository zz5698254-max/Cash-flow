"""二攻（5 分 K，RH＋RN、11:00 前、13:20 那根收盤出）依「昨日漲跌幅」分組的期望值（使用者 12/22）。

逐筆結果用 strong_study.py 的快取（名單 A＝當時全市場週轉率前 100 且量 ≥5,000 張、昨收 ≥50 元；二攻規則同 sj_backtest）。
用法：python tools/strong_study.py --cache data/raw/strong_rows.pkl --out <任意>   # 先有快取
      python tools/chg_bucket_study.py --out <報告>
"""
from __future__ import annotations

import argparse
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import vwap_study as V  # noqa: E402
from daily_zone_study import _half  # noqa: E402
from sj_backtest import ROOT  # noqa: E402

EDGES = (-1, -.095, -.07, -.05, -.03, -.02, -.01, 0, .01, .02, .03, .04, .05, .06, .07, .08, .095, 1)
WIDE = (-1, -.05, -.03, -.01, .01, .03, .05, .07, .095, 1)


def label(a: float, b: float) -> str:
    if a == -1:
        return "跌停附近（≤ −9.5%）" if b == -.095 else f"跌 {-b:.0%} 以上"
    if b == 1:
        return "漲停（≥ +9.5%）"
    f = lambda x: f"{x * 100:+g}%" if x else "0%"                                # noqa: E731
    return f"{f(a)}～{f(b)}"


def bucket(rows: list, a: float, b: float) -> list:
    return [r for r in rows if a <= r["prev"] < b]


def halves(rs: list) -> str:
    """有 10 筆以上的半年裡，幾個是正的。"""
    by: dict = {}
    for r in rs:
        if "second" in r["r"]:
            by.setdefault(_half(r["day"]), []).append(r["r"]["second"])
    m = [sum(v) / len(v) for v in by.values() if len(v) >= 10]
    return f"{sum(x > 0 for x in m)}/{len(m)}"


def table(groups: list) -> list[str]:
    o = ["| 昨日漲跌幅 | 股票日 | 二攻筆數 | 每筆淨（t） | 2026-09-20 以前 | 勝率 | 被停損 | 最差一筆 | 正的半年 | 對照：09:05 盲空（t） |", "|---" * 10 + "|"]
    for nm, rs in groups:
        s, b = V._stats(rs, "second"), V._stats(rs, "blind")
        w = [r["r"]["_"] for r in rs if "_" in r["r"]]
        o.append(f"| {nm} | {len(rs)} | {s[0]} | {s[1]} | {s[2]} | {s[3]} | {sum(w) / len(w) if w else 0:.0%} | {s[4]} | {halves(rs)} | {b[1]} |")
    return o + [""]


def report(rows: list) -> str:
    nt = [r for r in rows if not r["trap"]]
    days = [r["day"] for r in rows]
    cut = lambda rs, e: [(label(a, b), bucket(rs, a, b)) for a, b in zip(e, e[1:])]   # noqa: E731
    o = [f"期間 {min(days)}～{max(days)}，{len({r['sym'] for r in rows})} 檔，{len(rows)} 個股票日（排除套牢重後 {len(nt)}）。成本 0.435%。", ""]
    for nm, rs in (("排除套牢重（和現行名單一樣）", nt), ("不排除套牢重", rows), ("只看套牢重的", [r for r in rows if r["trap"]])):
        o += [f"**{nm}：粗分**", ""] + table([("全部", rs)] + cut(rs, WIDE))
    o += ["**排除套牢重：細分**", ""] + table(cut(nt, EDGES))
    o += ["**排除套牢重：門檻（漲幅至少多少）**", ""] + table([(f"≥ {x * 100:+g}%", bucket(nt, x, 1)) for x in (.01, .02, .03, .04, .05, .06, .07, .08, .095)])
    hs = sorted({_half(d) for d in days}, key=lambda x: (x[:4], x[4] != "上"))
    o += ["**排除套牢重：每半年（二攻每筆淨，t，筆數）**", "", "| 昨日漲跌幅 | " + " | ".join(hs) + " |", "|---" * (len(hs) + 1) + "|"]
    for nm, rs in cut(nt, WIDE):
        c = [V._stats([r for r in rs if _half(r["day"]) == h], "second") for h in hs]
        o.append(f"| {nm} | " + " | ".join(f"{s[1]}，{s[0]}" if s[1] != "—" else s[0] for s in c) + " |")
    lim = bucket(nt, .095, 1)
    o += ["", "**漲停再分**", ""] + table([("漲停鎖住（收最高）", [r for r in lim if r["ush"] == 0]), ("漲停沒鎖住", [r for r in lim if r["ush"] > 0])])
    ps = [I.cluster_mean_t(b)[1] for _, rs in cut(nt, EDGES) if (b := V_by(rs)) and sum(map(len, b.values())) >= 10]
    o += [f"細分共 {len(ps)} 組，t 絕對值 ≥2 的 {sum(abs(t) >= 2 for t in ps)} 組（純碰巧平均會有約 {len(ps) * .05:.1f} 組）。", ""]
    return "\n".join(o)


def V_by(rs: list) -> dict:
    by: dict = {}
    for r in rs:
        if "second" in r["r"]:
            by.setdefault(r["day"], []).append(r["r"]["second"])
    return by


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default=f"{ROOT}/data/raw/strong_rows.pkl")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    with open(a.cache, "rb") as f:
        rows = pickle.load(f)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(report(rows) + "\n")


if __name__ == "__main__":
    main()

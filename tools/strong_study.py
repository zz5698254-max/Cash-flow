"""強勢股（連續跳空、短線急漲、離均線遠、創新高、爆量）要不要排除（使用者 12/22，例：4540 全球傳動）。

條件都用前一天收盤以前的日 K：r5＝5 日漲幅、bias＝離 20 日均線、up_n＝連漲天數、vr＝量÷前 20 日均量、
gaps＝最近 3 天有幾天是「最低 > 前一天最高」的跳空、new＝昨收高過前 119 天的最高。
二攻規則和正式版相同（RH＋RN、11:00 前、13:20 出場）；選股＝名單 A＋≥50 元＋非套牢。
用法：python tools/strong_study.py --out <報告> [--cache data/raw/strong_rows.pkl]
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import sj_backtest as B  # noqa: E402
import vwap_study as V  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
from daily_zone_study import DESIGN_START, _half  # noqa: E402


def day_short(c, zs) -> dict:
    if len(c.bars) < 3:
        return {}
    out = {"blind": Z.net_ret(c.bars[1].open, c.bars[-1].close, -1)}
    e = B.second_entry(c, zs)
    t = T.trade(c, e) if e else None
    if t:
        out["second"] = t["ret"]
        out["_"] = t["why"] == "stop"
    return out


def gaps(r: dict) -> int:
    h = r["h"]
    return sum(h[k][2] > h[k - 1][1] for k in range(len(h) - 3, len(h)))


CONDS = [("5 日漲幅", [("<10%", lambda r: r["r5"] < .10), ("10～20%", lambda r: .10 <= r["r5"] < .20),
                    ("20～30%", lambda r: .20 <= r["r5"] < .30), ("≥30%", lambda r: r["r5"] >= .30)]),
         ("離 20 日均線", [("<10%", lambda r: r["bias"] < .10), ("10～20%", lambda r: .10 <= r["bias"] < .20),
                      ("20～30%", lambda r: .20 <= r["bias"] < .30), ("≥30%", lambda r: r["bias"] >= .30)]),
         ("最近 3 天跳空缺口", [("0 個", lambda r: gaps(r) == 0), ("1 個", lambda r: gaps(r) == 1), ("≥2 個", lambda r: gaps(r) >= 2)]),
         ("連漲天數", [("0～2 天", lambda r: r["up_n"] <= 2), ("3～4 天", lambda r: 3 <= r["up_n"] <= 4), ("≥5 天", lambda r: r["up_n"] >= 5)]),
         ("創 120 天新高", [("沒有", lambda r: not new(r)), ("有", lambda r: new(r))]),
         ("昨天爆量（÷20 日均量）", [("<2 倍", lambda r: r["vr"] < 2), ("2～4 倍", lambda r: 2 <= r["vr"] < 4), ("≥4 倍", lambda r: r["vr"] >= 4)])]


def new(r: dict) -> bool:
    return r["h"][-1][3] > r["top"]


def like4540(r: dict) -> bool:
    return r["r5"] >= .20 and r["bias"] >= .20 and gaps(r) >= 1


COMBO = [("像 4540：5 日漲 ≥20%＋離均線 ≥20%＋3 天內有跳空", like4540), ("其他（排除後剩下的）", lambda r: not like4540(r)),
         ("像 4540，而且昨天沒漲停", lambda r: like4540(r) and r["prev"] < .095),
         ("像 4540，而且昨天漲停", lambda r: like4540(r) and r["prev"] >= .095)]


def _table(rs: list, buckets: list) -> list[str]:
    o = []
    for nm, f in buckets:
        x = [r for r in rs if f(r)]
        s, b = V._stats(x, "second"), V._stats(x, "blind")
        w = [r["r"]["_"] for r in x if "_" in r["r"]]
        o.append(f"| {nm} | {len(x)} | {s[0]} | {sum(w) / len(w) if w else 0:.0%} | {s[1]} | {s[2]} | {s[4]} | {b[1]} | {b[2]} | {b[4]} |")
    return o


HEAD = ["| 條件 | 股票日 | 二攻筆數 | 被停損 | 二攻每筆淨（t） | 二攻 9/20 前 | 最差一筆 | 盲空（t） | 盲空 9/20 前 | 盲空最差 |",
        "|---|---|---|---|---|---|---|---|---|---|"]


def report(rows: list) -> str:
    rows = [r for r in rows if not r["trap"]]
    days = sorted({r["day"] for r in rows})
    o = ["#### 強勢股要不要排除（使用者 12/22）", "", f"期間 {days[0]}～{days[-1]}，{len({r['sym'] for r in rows})} 檔；名單 A＋≥50 元＋非套牢。", ""]
    sel = [("昨漲 ≥1%", [r for r in rows if r["prev"] >= .01]), ("昨漲 ≥9.5%（漲停）", [r for r in rows if r["prev"] >= .095]),
           ("昨漲 1～9.5%", [r for r in rows if .01 <= r["prev"] < .095])]
    for nm, rs in sel:
        o += [f"**{nm}**（{len(rs)} 個股票日）", ""] + HEAD + _table(rs, [("全部", lambda r: True)] + COMBO)
        for cn, bk in CONDS:
            o += _table(rs, [(f"{cn} {b}", f) for b, f in bk])
        o.append("")
    halves = sorted({_half(r["day"]) for r in rows}, key=lambda x: (x[:4], x[4] != "上"))
    rs = sel[0][1]
    o += ["**像 4540（昨漲 ≥1%）：每半年**", ""] + HEAD + _table([r for r in rs if like4540(r)], [(h, lambda r, h=h: _half(r["day"]) == h) for h in halves]) + [""]
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--cache")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cache and os.path.exists(a.cache):
        rows = pickle.load(open(a.cache, "rb"))
    else:
        rows = L.collect(f"{B.ROOT}/data/raw/sj5m", f"{B.ROOT}/data/raw/daily5y", dt.date.fromisoformat(a.end),
                         B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"), a.jobs, day_short)
        if a.cache:
            pickle.dump(rows, open(a.cache, "wb"))
    open(a.out, "w", encoding="utf-8").write(report(rows) + "\n")


if __name__ == "__main__":
    main()

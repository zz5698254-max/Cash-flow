"""二攻分型：區間內二攻（M 頭）、脫離後二攻沒過一攻高（RH）、下緣下二攻沒碰回區間（RN）分開算（使用者 12/21）。

規則全部照 zone_tactics.setup_second（11:00 前、停損＝碰進來以來最高或上緣取高＋1 檔、盤中碰到就出、
沒停損抱到最後一根收盤，zone_tactics.trade），和 sj_backtest 報告裡的「二攻 RH＋RN」「M 頭」同一套。
現行的二攻＝RH、RN 哪個先成立就做哪個；另外拆成「現行裡是 RH 成立的」「現行裡是 RN 成立的」。
選股＝當時的全市場名單（market_universe.py 的 pit_lists.csv）＋≥50 元＋非套牢。

用法：python tools/second_mode_study.py --out <報告>
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sj_backtest as B  # noqa: E402
import vwap_study as V  # noqa: E402
import zone_tactics as T  # noqa: E402
from daily_zone_study import _half  # noqa: E402
import zone_playbook as Z  # noqa: E402

RULES = (("M", "M 頭（區間內二攻）"), ("RH", "RH（脫離後二攻，沒過一攻高）"), ("RN", "RN（下緣下二攻，沒碰回區間）"),
         ("cur", "現行二攻（RH、RN 先成立的）"), ("curH", "　其中 RH 先成立"), ("curN", "　其中 RN 先成立"),
         ("all3", "M／RH／RN 哪個先成立就做"), ("blind", "對照：09:05 盲空"))


def day_modes(c, zs) -> dict:
    out = {}
    es = {m: T.setup_second(c, zs, m, 120) for m in ("M", "RH", "RN")}
    for m, e in es.items():
        t = T.trade(c, e) if e else None
        if t:
            out[m] = t["ret"]
    e = B._first(es["RH"], es["RN"])
    t = T.trade(c, e) if e else None
    if t:
        out["cur"] = t["ret"]
        out["curH" if e.setup == "S2H" else "curN"] = t["ret"]
    e = B._first(es["M"], es["RH"], es["RN"])
    t = T.trade(c, e) if e else None
    if t:
        out["all3"] = t["ret"]
    if len(c.bars) > 1:
        out["blind"] = Z.net_ret(c.bars[1].open, c.bars[-1].close, -1)
    return out


def report(rows: list, uni: str) -> str:
    days = sorted({r["day"] for r in rows})
    sel = [("全部（名單＋≥50 元＋非套牢）", rows), ("昨漲 ≥3%", [r for r in rows if r["prev"] >= 0.03]),
           ("昨漲 ≥3%＋昨天收最高", [r for r in rows if r["prev"] >= 0.03 and r["clv"] >= 0.95]),
           ("昨漲 ≥9.5%（漲停）", [r for r in rows if r["prev"] >= 0.095])]
    o = ["#### 二攻分型：M 頭／RH／RN（使用者 12/21）", "",
         f"期間 {days[0]}～{days[-1]}（{len(days)} 天），{len({r['sym'] for r in rows})} 檔；選股＝當時的全市場名單 A（{uni}）＋≥50 元＋非套牢。"
         "成本 0.435%；規則見 tools/second_mode_study.py 開頭（和 sj_backtest 的二攻、M 頭同一套）。", ""]
    for nm, rs in sel:
        o += [f"**{nm}**（{len(rs)} 個股票日）", "",
              "| 二攻型 | 筆數 | 每筆淨（t） | 樣本外（2026-09-20 以前） | 勝率 | 最差一筆 | 累積 | 最大回落 |",
              "|---|---|---|---|---|---|---|---|"]
        for k, lab in RULES:
            o.append(f"| {lab} | " + " | ".join(V._stats(rs, k)) + " |")
        o.append("")
    for nm, rs in (sel[3], sel[2]):
        halves = sorted({_half(r["day"]) for r in rs}, key=lambda x: (x[:4], x[4] != "上"))
        o += [f"**{nm}：每半年（每筆淨（t），筆數）**", "", "| 二攻型 | " + " | ".join(halves) + " |", "|---|" + "---|" * len(halves)]
        for k, lab in RULES:
            cells = []
            for h in halves:
                s = V._stats([r for r in rs if _half(r["day"]) == h], k)
                cells.append(f"{s[1]}，{s[0]}" if s[1] != "—" else s[0])
            o.append(f"| {lab} | " + " | ".join(cells) + " |")
        o.append("")
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sj", default=f"{B.ROOT}/data/raw/sj5m")
    ap.add_argument("--daily", default=f"{B.ROOT}/data/raw/daily5y")
    ap.add_argument("--universe", default=f"{B.ROOT}/data/universe/pit_lists.csv")
    ap.add_argument("--universe-key", default="A", choices=["A", "B"])
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    rows = V.collect(a.sj, a.daily, dt.date.fromisoformat(a.end), B.load_universe(a.universe, a.universe_key), day_modes)
    txt = report(rows, a.universe)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(txt + "\n")
        print(f"寫好了：{a.out}", file=sys.stderr)
    else:
        print(txt)


if __name__ == "__main__":
    main()

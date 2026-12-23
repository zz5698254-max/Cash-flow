"""9:30 以前改用 1 分 K 找二攻（RH＋RN），和 5 分 K 二攻比（使用者 12/23）。

區間、選股、二攻規則、停損（碰進來以來最高或上緣＋1 檔）、出場（13:25 前最後一根收盤）、成本 0.435% 都和正式版相同，只換找訊號的 K 棒週期；
訊號那根要在 9:30 以前收完，下一根同週期 K 棒開盤空。
1 分 K 來源：--m1 的資料夾，檔名 <代號>_1m_*.json（data/raw/2026-12-17/m1 是 Yahoo 的 11/25～12/17；永豐的兩年 1 分 K 還沒抓）。
用法：python tools/m1_early_study.py --m1 data/raw/2026-12-17/m1 --start 2026-11-25 --end 2026-12-17 --out <報告>
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import review_rules_study as R  # noqa: E402
import sj_backtest as B  # noqa: E402
import tick_entry as TE  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402

EARLY = 30


def keep(c, zs) -> dict:
    return {"c": c, "zs": zs}


def second(c, zs: list, n: int, last: int) -> dict | None:
    """n 分 K 的二攻；訊號那根要在開盤後 last 分鐘以前收完。"""
    e = B._first(*(T.setup_second(c, zs, m, last - n + 1) for m in ("RH", "RN")))
    t = T.trade(c, e) if e else None
    return t and {"ret": t["ret"], "stop": t["why"] == "stop", "at": I.minute_of(c.bars[t["i_sig"]]) + n, "px": t["entry"], "risk": t["stop"] / t["entry"] - 1}


def one_day(c, zs: list, m1: list) -> dict:
    out = {"m5_1100": second(c, zs, 5, 120), "m5_0930": second(c, zs, 5, EARLY),
           "blind": {"ret": Z.net_ret(c.bars[1].open, c.bars[-1].close, -1), "stop": False, "at": 5, "px": c.bars[1].open, "risk": 0}}
    for n in (1, 2, 3):
        x = I.DayCtx(c.day, m1 if n == 1 else I.resample_day(m1, n), c.prev_close)
        out[f"m{n}_0930"] = second(x, zs, n, EARLY)
    out["mix"] = out["m1_0930"] or out["m5_1100"]
    return out


NAMES = [("m1_0930", "**1 分 K 二攻，9:30 前**"), ("m2_0930", "2 分 K 二攻，9:30 前"), ("m3_0930", "3 分 K 二攻，9:30 前"), ("m5_0930", "5 分 K 二攻，9:30 前"),
         ("m5_1100", "5 分 K 二攻，11:00 前（現行）"), ("mix", "9:30 前用 1 分 K，沒有才用 5 分 K 找到 11:00"), ("blind", "對照：09:05 盲空、不停損")]


def table(rs: list) -> list[str]:
    o = ["| 做法 | 每筆淨 | 被停損 | 停損距離中位數 | 訊號時間中位數 | 最差一筆 |", "|---" * 6 + "|"]
    for k, nm in NAMES:
        x = [(r["day"], r["r"][k]) for r in rs if r["r"][k]]
        if not x:
            o.append(f"| {nm} | 0 筆 |" + " — |" * 4)
            continue
        med = lambda q: sorted(t[q] for _, t in x)[len(x) // 2]                  # noqa: E731
        o.append(f"| {nm} | {R.fmt(R.stat([(d, t['ret']) for d, t in x]))} | {sum(t['stop'] for _, t in x) / len(x):.0%} | {med('risk'):.1%} | "
                 f"{9 + med('at') // 60}:{med('at') % 60:02d} | {min(t['ret'] for _, t in x):+.1%} |")
    return o + [""]


def pairs(rs: list) -> list[str]:
    o = ["| 同一檔同一天，兩種都有訊號 | 1 分 K | 另一種 | 差（t） |", "|---|---|---|---|"]
    for k, nm in NAMES[3:5] + NAMES[6:]:
        x = [(r["day"], r["r"]["m1_0930"], r["r"][k]) for r in rs if r["r"]["m1_0930"] and r["r"][k]]
        d = R.stat([(a, p["ret"] - q["ret"]) for a, p, q in x])
        o.append(f"| {nm} | {R.fmt(R.stat([(a, p['ret']) for a, p, _ in x]))} | {R.fmt(R.stat([(a, q['ret']) for a, _, q in x]))} | {d[1]:+.2%}（{d[2]:.1f}） |")
    return o + [""]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--m1", default=f"{B.ROOT}/data/raw/2026-12-17/m1")
    ap.add_argument("--start", default="2026-11-25")
    ap.add_argument("--end", default="2026-12-17")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    d0, d1 = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    files: dict = {}
    for p in glob.glob(f"{a.m1}/*_1m_*.json"):
        files.setdefault(os.path.basename(p).split("_1m_")[0], []).append(p)
    uni = {(d, s) for d, s in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A") if d0 - dt.timedelta(days=12) <= d <= d1}
    rows = L.collect(f"{B.ROOT}/data/raw/sj5m", f"{B.ROOT}/data/raw/daily5y", d1, uni, 2, keep)
    rows = [r for r in rows if d0 <= r["day"] <= d1 and r["prev"] >= .03 and not r["trap"]]
    m1 = {s: TE.day_m1(files[s]) for s in {r["sym"] for r in rows} if s in files}
    use = []
    for r in rows:
        bs = m1.get(r["sym"], {}).get(r["day"], [])
        if len(bs) >= 200 and I.minute_of(bs[0]) <= 1:
            use.append(dict(r, r=one_day(r["r"]["c"], r["r"]["zs"], bs)))
    o = ["# 9:30 以前用 1 分 K 找二攻", "", f"期間 {d0}～{d1}；符合條件 {len(rows)} 個股票日，其中有 1 分 K 的 {len(use)} 個（{len({r['day'] for r in use})} 天、{len({r['sym'] for r in use})} 檔）。規則見 `tools/m1_early_study.py` 開頭；t 以日期分群。", "", "**樣本只有十幾天、幾十筆，任何一列都不能下結論；要等永豐兩年 1 分 K。**", ""]
    o += ["## 全部", ""] + table(use) + ["## 配對比較", ""] + pairs(use)
    o += ["## 只看昨天漲停的", ""] + table([r for r in use if r["prev"] >= .095])
    t = "\n".join(o)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

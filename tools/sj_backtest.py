"""§7.20：用永豐抓的兩年 5 分 K（tools/sj_fetch.py → data/raw/sj5m/）跑使用者原本的打法。

和 §7.18 的差別：區間完全照原本的畫法。
  20 天區間：前 20 天的 15 分 K，用 5 分 K 合成。
  長期區間：前 250 天的 60 分 K，也用 5 分 K 合成；資料不滿 250 天就用現有的。
  進場用真正的 5 分 K 訊號。
選股：每天照前一天收盤後的資料。標籤用 data/raw/daily5y 的日 K 和現在的股數算；品質＝昨收 ≥50、非嚴重套牢。
打法（都抱到收盤；停損＝碰進來以來最高或上緣＋1 檔，盤中碰到就出）：
  二攻    RH＋RN 哪個先到做哪個，11:00 前
  M       區間內二攻（M 頭），11:00 前
  Z       第一次收回下緣就空，10:00 前（最早的版本）
  盲空    09:05 開盤空、不停損（對照）
成本 0.435%。

  python3 tools/sj_backtest.py              # 報告
  python3 tools/sj_backtest.py --compare    # 先檢查：永豐 5 分 K 和 Yahoo 5 分 K（最近 60 天）對不對得起來
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import case_book as CB  # noqa: E402
import intraday as I  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402
import zone_playbook as Z  # noqa: E402
from daily_zone_study import DESIGN_START, _half, features  # noqa: E402
from market_data import load  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STRATS = ("second", "M", "Z", "blind")
SNAME = {"second": "二攻 RH＋RN", "M": "M 頭", "Z": "Z 第一次收回", "blind": "09:05 盲空"}


def _first(*es):
    es = [e for e in es if e is not None]
    return min(es, key=lambda e: e.i_sig) if es else None


def day_result(c, zs) -> dict:
    out = {}
    for k, e in (("second", _first(T.setup_second(c, zs, "RH", 120), T.setup_second(c, zs, "RN", 120))),
                 ("M", T.setup_second(c, zs, "M", 120)), ("Z", Z.setup_zone(c, zs, -1, last_min=60))):
        t = T.trade(c, e) if e else None
        if t:
            out[k] = (t["ret"], t["why"] == "stop")
    if len(c.bars) > 1:
        out["blind"] = (Z.net_ret(c.bars[1].open, c.bars[-1].close, -1), False)
    return out


def collect(sj_dir: str, daily_dir: str, end: dt.date) -> list[dict]:
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    ds = {f[:-11]: [b for b in load(os.path.join(daily_dir, f)) if b.time(8).date() <= end]
          for f in os.listdir(daily_dir) if f.endswith("_1d_5y.json")}
    tags = CB.tag_table(ds, {k: v.get("shares") for k, v in names.items()})
    rows = []
    for f in sorted(os.listdir(sj_dir)):
        if not f.endswith("_5m_sj.json"):
            continue
        sym = f[:-len("_5m_sj.json")]
        daily = ds.get(sym)
        if not daily:
            continue
        bars5 = [b for b in load(os.path.join(sj_dir, f)) if b.time(8).date() <= end]
        ctxs = I.build_ctxs(bars5, daily, None, min_last=I.CONT_END - 10)
        zm = I.daily_zones(ctxs)
        days60 = [I.resample_day(d, 60) for d in ZT.by_day(bars5)]
        dates60 = [d[0].time(8).date() for d in days60]
        didx = {b.time(8).date(): i for i, b in enumerate(daily)}
        for c in ctxs:
            i = didx.get(c.day)
            if c.day not in zm or i is None or i < 121 or not CB.tagged(tags, sym, daily, c.day):
                continue
            j = sum(1 for x in dates60 if x < c.day)
            pc = daily[i - 1].close
            zs = ZT.merge_zones(zm[c.day]["密集"], ZT.long_zones([b for d in days60[max(0, j - ZT.LONG_DAYS):j] for b in d], pc))
            h = daily[i - 120:i]
            row = {"day": c.day, "sym": sym, "prev": pc / daily[i - 2].close - 1, "gap": c.bars[0].open / pc - 1,
                   "q": h[-1].close >= 50 and not ZT.trapped(ZT.overhead(h)), "hist": j}
            row.update(features(daily, i))
            row["r"] = day_result(c, zs)
            rows.append(row)
    return rows


def _cell(rs: list, s: str) -> str:
    by: dict = {}
    for r in rs:
        if s in r["r"]:
            by.setdefault(r["day"], []).append(r["r"][s][0])
    n = sum(len(v) for v in by.values())
    if n < 10:
        return f"—（{n}）"
    mu, t, n, g = I.cluster_mean_t(by)
    return f"{mu:+.2%}（{t:.1f}，{n}）"


def report(rows: list) -> str:
    days = sorted({r["day"] for r in rows})
    AQ = [r for r in rows if r["q"]]
    sel = [("標籤＋品質（不限昨漲）", AQ), ("昨漲 ≥1%（現行名單）", [r for r in AQ if r["prev"] >= 0.01]),
           ("昨漲 ≥3%", [r for r in AQ if r["prev"] >= 0.03]),
           ("昨漲 ≥3%＋開高 ≥+2%", [r for r in AQ if r["prev"] >= 0.03 and r["gap"] >= 0.02]),
           ("昨漲 ≥3%＋開在 ±2% 內", [r for r in AQ if r["prev"] >= 0.03 and -0.02 <= r["gap"] < 0.02]),
           ("昨漲 ≥3%＋昨天收最高", [r for r in AQ if r["prev"] >= 0.03 and r["clv"] >= 0.95])]
    o = ["#### 永豐 5 分 K 兩年回測（使用者原本的打法）", "",
         f"期間 {days[0]}～{days[-1]}（{len(days)} 天），{len({r['sym'] for r in rows})} 檔；每格＝每筆淨（分群 t，筆數），成本 0.435%。", "",
         "| 選股 | 股票日 | " + " | ".join(SNAME[s] for s in STRATS) + " |", "|---|---|" + "---|" * len(STRATS)]
    for nm, rs in sel:
        o.append(f"| {nm} | {len(rs)} | " + " | ".join(_cell(rs, s) for s in STRATS) + " |")
    halves = sorted({_half(d) for d in days}, key=lambda x: (x[:4], x[4] != "上"))
    for nm, rs in sel[1:4]:
        o += ["", f"**{nm}：每半年**", "", "| 打法 | " + " | ".join(halves) + " | 樣本外（2026-09-20 以前） |",
              "|---|" + "---|" * (len(halves) + 1)]
        for s in STRATS:
            o.append(f"| {SNAME[s]} | " + " | ".join(_cell([r for r in rs if _half(r["day"]) == h], s) for h in halves)
                     + f" | {_cell([r for r in rs if r['day'] < DESIGN_START], s)} |")
    o += ["", "**昨漲幅度**（標籤＋品質）", "", "| 昨漲 | " + " | ".join(SNAME[s] for s in STRATS) + " |", "|---|" + "---|" * len(STRATS)]
    for nm, lo, hi in (("< 1%", -9, 0.01), ("1～3%", 0.01, 0.03), ("3～5%", 0.03, 0.05), ("5～9.5%", 0.05, 0.095), ("≥ 9.5%", 0.095, 9)):
        o.append(f"| {nm} | " + " | ".join(_cell([r for r in AQ if lo <= r["prev"] < hi], s) for s in STRATS) + " |")
    st = [r for r in AQ if r["prev"] >= 0.01 and "second" in r["r"]]
    if st:
        o.append(f"\n現行名單的二攻：被停損 {sum(r['r']['second'][1] for r in st) / len(st):.0%}。")
    return "\n".join(o)


def compare(sj_dir: str, yahoo_dir: str) -> str:
    """同一檔、同一天、同一根 5 分 K：開高低收一樣的比例、量的比值（看單位是股還是張）。"""
    same = tot = 0
    ratios = []
    for f in sorted(os.listdir(sj_dir)):
        if not f.endswith("_5m_sj.json"):
            continue
        sym = f[:-len("_5m_sj.json")]
        yp = os.path.join(yahoo_dir, f"{sym}_5m_60d.json")
        if not os.path.exists(yp):
            continue
        y = {b.ts: b for b in load(yp)}
        for b in load(os.path.join(sj_dir, f)):
            x = y.get(b.ts)
            if x is None or I.minute_of(b) >= I.CONT_END - 5:
                continue
            tot += 1
            same += all(abs(p - q) < 1e-6 for p, q in ((b.open, x.open), (b.high, x.high), (b.low, x.low), (b.close, x.close)))
            if x.volume > 0:
                ratios.append(b.volume / x.volume)
    if not tot:
        return "沒有重疊的 K 棒（永豐資料要包含最近 60 天，Yahoo 資料在 data/raw/nightly）"
    ratios.sort()
    return (f"重疊 {tot} 根 5 分 K（不含 13:20 以後）：開高低收完全一樣 {same / tot:.1%}；"
            f"量的比值（永豐÷Yahoo）中位數 {ratios[len(ratios) // 2]:.3g}（≈1 同單位；≈0.001 表示永豐用張、Yahoo 用股）")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sj", default=f"{ROOT}/data/raw/sj5m")
    ap.add_argument("--daily", default=f"{ROOT}/data/raw/daily5y")
    ap.add_argument("--yahoo", default=f"{ROOT}/data/raw/nightly")
    ap.add_argument("--end", default="2026-12-17")
    ap.add_argument("--compare", action="store_true")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    if a.compare:
        print(compare(a.sj, a.yahoo))
        return
    print(report(collect(a.sj, a.daily, dt.date.fromisoformat(a.end))))


if __name__ == "__main__":
    main()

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

區間畫法比較（使用者 12/18 問：他的區間首尾相接、等差，我們的密集區有間隙）：
  A  密集區（現行）：20 天＋長期，有間隙
  B  連續等差格：錨＝昨收 ±10% 內轉折數最多的密集區下緣，每格＝昨收×1.7%，首尾相接鋪滿 ±10%（沒有間隙）
  C  等差格裡的「牆」：和密集區重疊 ≥ 半格的格子
  D  等差格裡的「真空」：其他格子（就是間隙）
  三種打法（二攻、M、Z）每種畫法各跑一次；另外看真空格是不是真的「跑得快、擋不住」：
  每格當天停留幾根 5 分 K、裡面有幾個轉折、從下面碰到之後收得上去的比例（開盤所在那格不算）。

  python3 tools/sj_backtest.py --out sj_report.md   # 報告（UTF-8）
  python3 tools/sj_backtest.py --compare    # 先檢查：永豐 5 分 K 和 Yahoo 5 分 K（最近 60 天）對不對得起來
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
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


GRID_BAND = 0.10
SETS = ("A", "B", "C", "D")
SETNAME = {"A": "A 密集區（現行，有間隙）", "B": "B 連續等差格（全部格）", "C": "C 等差格：牆", "D": "D 等差格：真空"}


def _tick_round(x: float) -> float:
    t = I.tick(x)
    return round(round(x / t) * t, 2)


def grid_cells(zs: list, pc: float, width_pct: float = 0.017, band: float = GRID_BAND) -> list[tuple]:
    """連續等差格：錨＝昨收 ±band 內轉折數最多（一樣多取離昨收近）的密集區下緣，每格＝昨收×width_pct，
    首尾相接鋪滿 ±band（邊界取最近的合法檔位，這格的上緣就是上一格的下緣）。
    回傳 [(下緣, 上緣, 重疊最多的密集區轉折數, "牆"/"真空")]，由低到高；牆＝和某個密集區重疊 ≥ 半格。"""
    w = pc * width_pct
    lo_b, hi_b = pc * (1 - band), pc * (1 + band)
    cand = [z for z in zs if z[1] > lo_b and z[0] < hi_b]
    if not cand or w <= 0:
        return []
    a = max(cand, key=lambda z: (z[2], -abs((z[0] + z[1]) / 2 - pc)))[0]
    k0, k1 = math.floor((lo_b - a) / w), math.ceil((hi_b - a) / w)
    edges = [_tick_round(a + k * w) for k in range(k0, k1 + 1)]
    out = []
    for lo, hi in zip(edges, edges[1:]):
        if hi <= lo:
            continue
        ov = [(min(hi, z[1]) - max(lo, z[0]), z[2]) for z in zs]
        ov = [(o, n) for o, n in ov if o > 0]
        best = max(ov) if ov else (0.0, 0)
        out.append((lo, hi, best[1] if best[0] >= 0.5 * (hi - lo) else 0,
                    "牆" if best[0] >= 0.5 * (hi - lo) else "真空"))
    return out


def cell_stats(c, cells: list) -> list[dict] | None:
    """當天碰到的每一格（開盤所在那格不算）：k＝從開盤所在格往上數第幾格（往下是負的），
    dwell＝收盤落在格子裡的 5 分 K 根數；turn＝當天 5 分 K 轉折點（左右各 2 根）落在格子裡的個數；
    hold＝上方的格：13:00 前第一次從下面碰到（前一根收在下緣以下、這根最高 ≥ 下緣）之後，到收盤都沒有收在上緣以上＝1（擋住）；
          下方的格：鏡像（從上面碰到、到收盤都沒收在下緣以下＝1，撐住）；沒有這樣碰到＝None。"""
    d = c.bars
    if not cells or len(d) < 10:
        return None
    o = d[0].open
    k0 = next((i for i, x in enumerate(cells) if x[0] <= o < x[1]), None)
    if k0 is None:
        return None
    dlo, dhi = min(b.low for b in d), max(b.high for b in d)
    piv = [p for _, p, _ in I.series_pivots(d, 2)]
    out = []
    for i, (lo, hi, _, kind) in enumerate(cells):
        k = i - k0
        if k == 0 or hi < dlo or lo > dhi:
            continue
        hold = None
        for j, b in enumerate(d):
            ref = d[j - 1].close if j else (c.prev_close if c.prev_close is not None else b.open)
            if (ref < lo <= b.high) if k > 0 else (ref > hi >= b.low):
                if I.minute_of(b) < 240:
                    passed = any(x.close > hi for x in d[j:]) if k > 0 else any(x.close < lo for x in d[j:])
                    hold = 0 if passed else 1
                break
        out.append({"k": k, "kind": kind, "dwell": sum(lo <= b.close < hi for b in d),
                    "turn": sum(lo <= p < hi for p in piv), "hold": hold})
    return out


def day_result(c, zs, blind: bool = True) -> dict:
    out = {}
    for k, e in (("second", _first(T.setup_second(c, zs, "RH", 120), T.setup_second(c, zs, "RN", 120))),
                 ("M", T.setup_second(c, zs, "M", 120)), ("Z", Z.setup_zone(c, zs, -1, last_min=60))):
        t = T.trade(c, e) if e else None
        if t:
            out[k] = (t["ret"], t["why"] == "stop")
    if blind and len(c.bars) > 1:
        out["blind"] = (Z.net_ret(c.bars[1].open, c.bars[-1].close, -1), False)
    return out


def collect(sj_dir: str, daily_dir: str, end: dt.date) -> list[dict]:
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    ds = {f[:-11]: [b for b in load(os.path.join(daily_dir, f)) if b.time(8).date() <= end]
          for f in os.listdir(daily_dir) if f.endswith("_1d_5y.json")}
    tags = CB.tag_table(ds, {k: v.get("shares") for k, v in names.items()})
    rows = []
    files = sorted(f for f in os.listdir(sj_dir) if f.endswith("_5m_sj.json"))
    for n, f in enumerate(files, 1):
        sym = f[:-len("_5m_sj.json")]
        print(f"[{n}/{len(files)}] {sym}", file=sys.stderr, flush=True)
        daily = ds.get(sym)
        if not daily:
            continue
        bars5 = [b for b in load(os.path.join(sj_dir, f)) if b.time(8).date() <= end]
        if not bars5:
            continue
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
            cells = grid_cells(zs, pc)
            row["g"] = {"A": {k: v for k, v in row["r"].items() if k != "blind"},
                        "B": day_result(c, cells, False),
                        "C": day_result(c, [x for x in cells if x[3] == "牆"], False),
                        "D": day_result(c, [x for x in cells if x[3] == "真空"], False)}
            row["ncell"] = len(cells)
            row["nwall"] = sum(x[3] == "牆" for x in cells)
            row["open_kind"] = next((x[3] for x in cells if x[0] <= c.bars[0].open < x[1]), None)
            row["v"] = cell_stats(c, cells)
            rows.append(row)
    return rows


def _cell(rs: list, s: str, g: str | None = None) -> str:
    by: dict = {}
    for r in rs:
        res = r["r"] if g is None else r["g"][g]
        if s in res:
            by.setdefault(r["day"], []).append(res[s][0])
    n = sum(len(v) for v in by.values())
    if n < 10:
        return f"—（{n}）"
    mu, t, n, g = I.cluster_mean_t(by)
    return f"{mu:+.2%}（{t:.1f}，{n}）"


def _per_day(rs: list, s: str) -> str:
    """每個股票日的期望值：有訊號算那筆的淨報酬、沒訊號算 0。和「09:05 盲空」（每天都做）才是同一個分母。"""
    by: dict = {}
    for r in rs:
        by.setdefault(r["day"], []).append(r["r"][s][0] if s in r["r"] else 0.0)
    if sum(len(v) for v in by.values()) < 10:
        return "—"
    mu, t, n, _ = I.cluster_mean_t(by)
    return f"{mu:+.2%}（{t:.1f}）"


def _vs_blind(rs: list, s: str) -> str:
    """同一檔同一天：這個打法的淨報酬 − 09:05 盲空的淨報酬（有訊號的那些天），依日期算 t。
    注意：有訊號的那天本來就是「碰到壓力又跌回來」的日子，09:05 就空的人吃到整段跌幅，
    所以這一欄量的是「等確認的代價」，不是訊號有沒有用；比訊號有沒有用要看 _per_day。"""
    by: dict = {}
    for r in rs:
        if s in r["r"] and "blind" in r["r"]:
            by.setdefault(r["day"], []).append(r["r"][s][0] - r["r"]["blind"][0])
    n = sum(len(v) for v in by.values())
    if n < 10:
        return f"—（{n}）"
    mu, t, n, _ = I.cluster_mean_t(by)
    return f"{mu:+.2%}（{t:.1f}，{n}）"


def report(rows: list) -> str:
    days = sorted({r["day"] for r in rows})
    AQ = [r for r in rows if r["q"]]
    sel = [("標籤＋品質（不限昨漲）", AQ), ("昨漲 ≥1%（現行名單）", [r for r in AQ if r["prev"] >= 0.01]),
           ("昨漲 ≥3%", [r for r in AQ if r["prev"] >= 0.03]),
           ("昨漲 ≥3%＋開高 ≥+2%", [r for r in AQ if r["prev"] >= 0.03 and r["gap"] >= 0.02]),
           ("昨漲 ≥3%＋開在 ±2% 內", [r for r in AQ if r["prev"] >= 0.03 and -0.02 <= r["gap"] < 0.02]),
           ("昨漲 ≥3%＋昨天收最高", [r for r in AQ if r["prev"] >= 0.03 and r["clv"] >= 0.95]),
           ("昨漲 ≥9.5%（漲停）", [r for r in AQ if r["prev"] >= 0.095])]
    o = ["#### 永豐 5 分 K 兩年回測（使用者原本的打法）", "",
         f"期間 {days[0]}～{days[-1]}（{len(days)} 天），{len({r['sym'] for r in rows})} 檔；每格＝每筆淨（分群 t，筆數），成本 0.435%。", "",
         "| 選股 | 股票日 | " + " | ".join(SNAME[s] for s in STRATS) + " | 二攻：每個股票日（沒訊號算 0） | 等確認的代價（二攻−同股同日盲空） |",
         "|---|---|" + "---|" * (len(STRATS) + 2)]
    for nm, rs in sel:
        o.append(f"| {nm} | {len(rs)} | " + " | ".join(_cell(rs, s) for s in STRATS)
                 + f" | {_per_day(rs, 'second')} | {_vs_blind(rs, 'second')} |")
    o.append("\n成本 0.435%（手續費不打折＋當沖稅 0.15%）；手續費 2.8 折時每筆約多 +0.20%。"
             "「每個股票日」和「09:05 盲空」同分母，比的是同一批股票日誰的總報酬多；"
             "「等確認的代價」只看有訊號的日子，那些日子本來就是碰到壓力跌回來的，09:05 就空的人吃到整段，所以通常是負的，不代表訊號沒用。")
    halves = sorted({_half(d) for d in days}, key=lambda x: (x[:4], x[4] != "上"))
    for nm, rs in sel[1:4] + sel[5:7]:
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
    o += ["", grid_report(sel)]
    return "\n".join(o)


def _stop_rate(rs: list, g: str, s: str) -> str:
    x = [r["g"][g][s][1] for r in rs if s in r["g"][g]]
    return f"{sum(x) / len(x):.0%}" if x else "—"


def _wall_vs_gap(rs: list, k: int, key: str) -> list[str]:
    """第 k 格是牆和是真空的平均；差＝同一天（所有股票）牆的平均−真空的平均，依日期算 t。"""
    by: dict = {}
    for r in rs:
        for x in r.get("v") or ():
            if x["k"] == k and x[key] is not None:
                by.setdefault(r["day"], {"牆": [], "真空": []})[x["kind"]].append(x[key])
    f = (lambda v: f"{v:.0%}") if key == "hold" else (lambda v: f"{v:.2f}")
    cols = []
    for kind in ("牆", "真空"):
        v = [y for d in by.values() for y in d[kind]]
        cols.append(f"{f(sum(v) / len(v))}（{len(v)}）" if v else "—")
    diff = {d: [sum(v["牆"]) / len(v["牆"]) - sum(v["真空"]) / len(v["真空"])] for d, v in by.items() if v["牆"] and v["真空"]}
    if len(diff) < 5:
        cols.append("—")
    else:
        mu, t, _, g = I.cluster_mean_t(diff)
        cols.append((f"{mu:+.0%}" if key == "hold" else f"{mu:+.2f}") + f"（t {t:.1f}，{g} 天）")
    return cols


def grid_report(sel: list) -> str:
    o = ["#### 區間畫法比較：有間隙的密集區 vs 首尾相接的等差格", "",
         "A＝現行密集區；B＝等差格全部（錨＝轉折最多的密集區下緣、每格昨收×1.7%、鋪滿 ±10%）；"
         "C＝等差格裡和密集區重疊 ≥ 半格的「牆」；D＝其他格（間隙，「真空」）。每格＝每筆淨（分群 t，筆數）。", ""]
    for nm, rs in sel[:3] + sel[5:7]:
        o += [f"**{nm}**", "", "| 畫法 | 二攻 RH＋RN | M 頭 | Z 第一次收回 | 二攻 樣本外（2026-09-20 以前） | 二攻 被停損 |",
              "|---|---|---|---|---|---|"]
        for g in SETS:
            o.append(f"| {SETNAME[g]} | " + " | ".join(_cell(rs, s, g) for s in ("second", "M", "Z"))
                     + f" | {_cell([r for r in rs if r['day'] < DESIGN_START], 'second', g)} | {_stop_rate(rs, g, 'second')} |")
        o.append("")
    rs = sel[1][1]
    cells = sum(r["ncell"] for r in rs)
    walls = sum(r["nwall"] for r in rs)
    ok = [r for r in rs if r["open_kind"]]
    if cells:
        o.append(f"現行名單：±10% 裡的格子有 {walls / cells:.0%} 是牆、{1 - walls / cells:.0%} 是真空；"
                 f"開盤落在真空格的股票日 {sum(r['open_kind'] == '真空' for r in ok) / max(1, len(ok)):.0%}。")
    o += ["", "**真空格是不是真的「跑得快、擋不住」？**", "",
          "格子照離開盤的位置分開比（開盤所在那格往上第 1 格、第 2 格、往下第 1 格），避免「近的格子本來就比較常被穿過」的偏差。"
          "括號＝格數；差＝同一天牆的平均−真空的平均，依日期算 t。", ""]
    for nm, rs in (sel[0], sel[1]):
        o += [f"{nm}：", "", "| 位置 | 指標 | 牆 | 真空 | 牆−真空 |", "|---|---|---|---|---|"]
        for k, pos in ((1, "上面第 1 格"), (2, "上面第 2 格"), (-1, "下面第 1 格")):
            for key, lab in (("hold", "擋住（上）／撐住（下）"), ("dwell", "停留（收在格內的 5 分 K 根數）"), ("turn", "轉折點個數")):
                o.append(f"| {pos} | {lab} | " + " | ".join(_wall_vs_gap(rs, k, key)) + " |")
        o.append("")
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
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--out", help="報告寫進這個檔（UTF-8）；不給就印在螢幕上")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    if a.compare:
        print(compare(a.sj, a.yahoo))
        return
    rep = report(collect(a.sj, a.daily, dt.date.fromisoformat(a.end)))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(rep + "\n")
        print(f"報告寫好了：{a.out}", file=sys.stderr)
    else:
        print(rep)


if __name__ == "__main__":
    main()

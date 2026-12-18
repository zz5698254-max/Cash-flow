"""§7.18：用日 K 把「選股＋開盤空＋區間上緣停損＋抱到收盤」拉到兩年（2025～2026）。

為什麼日 K 就夠：開盤空、停損固定在區間上緣＋1 檔、沒碰到就抱到收盤，
  盤中最高 ≥ 停損 → 一定被停損（不管什麼時候碰到），出在停損價；沒碰到 → 出在收盤。結果和 1 分 K 算的一樣。
  「掛在區間下緣空」也一樣：價格要先經過下緣才碰得到停損，所以最高 ≥ 下緣就成交、最高 ≥ 停損就停損。

區間（開盤前畫，只用前一天以前的資料）：
  長期＝前 250 個交易日的 60 分 K，≥8 個轉折（和 zone_tool 一樣；資料只有 2 年，前面幾個月不滿 250 天，用現有的）。
  20 天＝原本用 15 分 K（Yahoo 只給 60 天），這裡改用 60 分 K 前 20 天、≥2 個轉折代替
    （12/18 對最近 40 天比過：開盤上方區間的上緣差 <1% 或兩邊都沒有，共 77%；見 --check）。
  兩者合併（20 天優先）。
打法：
  盲空    開盤空、抱到收盤、不停損
  開盤空  開盤空；停損＝開盤所在或上方最近的區間（下緣在開盤 +10% 以內）上緣＋1 檔；沒有這種區間就不做
  掛下緣  同一個區間，掛在下緣空（開盤已經在區間裡就用開盤價）；沒碰到下緣就不做
  60分K收回下緣  最接近原本打法、又有兩年資料的版本：60 分 K 從下面碰進區間（前一根收盤在下緣下、這根最高 ≥ 下緣；
         第一根用昨收），之後收回下緣以下（中間沒收上上緣）→ 下一根 60 分 K 開盤空；訊號只看 09:00、10:00 兩根
         （＝11:00 前）。停損＝碰進來以來最高（至少上緣）＋1 檔，從進場那根起盤中碰到就出；沒碰到出在收盤。
         每個區間各自算，取最早的一筆。
停損價超過漲停價＝停損碰不到，抱到收盤（漲停鎖住也一樣算收盤價，實際可能買不回來，另外計數）。
選股（每天照前一天收盤後的資料）：
  標籤＝量 ≥5,000 張且週轉率在 227 檔裡前 100；昨漲＝前一天漲 ≥1%；品質＝昨收 ≥50 元、非嚴重套牢（現行名單）。
成本：0.435%（手續費不打折）和 0.235%（手續費 2.8 折）。

  python3 tools/daily_zone_study.py            # 報告
  python3 tools/daily_zone_study.py --check    # 另外比對最近 40 天：代替區間 vs 真正的 15 分 K 區間
  python3 tools/daily_zone_study.py --features # §7.19：昨漲、連漲、收盤位置、上影線、跳空、量比、乖離、5 日漲幅細分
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
import zone_tool as ZT  # noqa: E402
from intraday import Costs, ceil_tick, tick  # noqa: E402
from market_data import load  # noqa: E402
from zone_playbook import net_ret  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COSTS = {"0.435%": Costs(), "0.235%": Costs(discount=0.28)}
STRATS = ("blind", "open", "touch", "h60")
SNAME = {"blind": "盲空（不停損）", "open": "開盤空＋上緣停損", "touch": "掛下緣空＋上緣停損", "h60": "60分K收回下緣空"}
SHORT_DAYS, SHORT_MIN = 20, 2
DESIGN_START = dt.date(2026, 9, 21)   # 5 分 K 資料（策略是在這段資料上發展出來的）從這天開始；之前＝樣本外


def limit_up(pc: float) -> float:
    x = pc * 1.1
    t = tick(x)
    return round(math.floor(x / t + 1e-9) * t, 6)


def stop_of(hi: float) -> float:
    h = ceil_tick(hi)
    return round(h + tick(h), 6)


def zone_for(zs: list, o: float) -> tuple | None:
    """開盤所在或上方最近的區間（下緣在開盤 +10% 以內）。"""
    c = [z for z in zs if z[1] >= o and z[0] <= o * 1.10]
    return min(c, key=lambda z: z[0]) if c else None


def trades(o: float, h: float, c: float, pc: float, zs: list, costs: Costs) -> dict:
    """一個股票日三種打法：{打法: (淨報酬, 被停損, 漲停鎖住)}；不做的打法不放。"""
    lim = limit_up(pc)
    locked = h >= lim and c >= lim
    out = {"blind": (net_ret(o, c, -1, costs), False, locked)}
    z = zone_for(zs, o)
    if z is None:
        return out
    stop = stop_of(z[1])
    if stop <= o:
        return out
    reach = stop <= lim
    hit = reach and h >= stop
    out["open"] = (net_ret(o, stop if hit else c, -1, costs), hit, locked and not hit)
    lo = ZT.round_zone(z[0], z[1])[0]
    px = max(o, lo)
    if h >= px and px < stop and px <= lim:
        out["touch"] = (net_ret(px, stop if hit else c, -1, costs), hit, locked and not hit)
    return out


def h60_trade(day60: list, pc: float, zs: list, costs: Costs, last_sig: int = 2):
    """60 分 K 收回下緣空：回傳（淨報酬, 被停損, 漲停鎖住）或 None。"""
    if len(day60) < 3:
        return None
    lim = limit_up(pc)
    best = None
    for z in zs:
        lo, hi = z[0], z[1]
        arr, ext = None, None
        for i, b in enumerate(day60[:last_sig]):
            ref = day60[i - 1].close if i else pc
            if arr is None:
                if ref < lo <= b.high:
                    arr, ext = i, b.high
                else:
                    continue
            ext = max(ext, b.high)
            if b.close > hi:
                arr = None
                continue
            if b.close < lo:
                if best is None or i < best[0]:
                    best = (i, ext, hi)
                break
    if best is None:
        return None
    i, ext, hi = best
    px, stop = day60[i + 1].open, stop_of(max(ext, hi))
    if px >= stop:
        return None
    ex, hit = day60[-1].close, False
    if stop <= lim:
        for b in day60[i + 1:]:
            if b.high >= stop:
                ex, hit = max(stop, b.open), True
                break
    locked = max(b.high for b in day60) >= lim and day60[-1].close >= lim
    return net_ret(px, ex, -1, costs), hit, locked and not hit


def zones_before(days60: list, i60: int, close: float) -> list:
    """days60[:i60] 是前一天以前的 60 分 K（一天一個 list）。回傳合併後的區間。"""
    past_s = [b for d in days60[max(0, i60 - SHORT_DAYS):i60] for b in d]
    zz = I.zones_from_bars(past_s, 0.017, SHORT_MIN, 2) if len(past_s) >= 20 else None
    long_ = ZT.long_zones([b for d in days60[max(0, i60 - ZT.LONG_DAYS):i60] for b in d], close)
    return ZT.merge_zones(zz["密集"] if zz else [], long_)


def features(daily: list, i: int) -> dict:
    """第 i 天開盤前就知道的特徵（都用第 i−1 天收盤以前的日 K）。"""
    pb, ppb = daily[i - 1], daily[i - 2]
    rng = pb.high - pb.low
    up = 0
    for k in range(i - 1, 0, -1):
        if daily[k].close > daily[k - 1].close:
            up += 1
        else:
            break
    vols = [x.volume for x in daily[i - 21:i - 1]]
    return {"up_n": up, "lim": pb.close >= limit_up(ppb.close) - 1e-9,
            "clv": (pb.close - pb.low) / rng if rng > 0 else 1.0,
            "ush": (pb.high - max(pb.open, pb.close)) / rng if rng > 0 else 0.0,
            "body": pb.close / pb.open - 1,
            "vr": pb.volume / (sum(vols) / len(vols)) if vols and sum(vols) > 0 else 1.0,
            "bias": pb.close / (sum(x.close for x in daily[i - 20:i]) / 20) - 1,
            "r5": pb.close / daily[i - 6].close - 1}


def collect(daily_dir: str, m60_dir: str, end: dt.date, min_hist: int = 60) -> list[dict]:
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    ds = {}
    for f in sorted(os.listdir(daily_dir)):
        if f.endswith("_1d_5y.json"):
            ds[f[:-11]] = [b for b in load(os.path.join(daily_dir, f)) if b.time(8).date() <= end]
    tags = CB.tag_table(ds, {k: v.get("shares") for k, v in names.items()})
    rows = []
    BASE.clear()
    for sym, daily in ds.items():
        for i in range(1, len(daily)):
            d = daily[i].time(8).date()
            BASE.setdefault(_half(d), []).append((d, net_ret(daily[i].open, daily[i].close, -1, Costs())))
        p60 = os.path.join(m60_dir, f"{sym}_60m_2y.json")
        if not os.path.exists(p60):
            continue
        days60 = ZT.by_day([b for b in load(p60) if 0 <= I.minute_of(b) < I.CONT_END])
        dates60 = [d[0].time(8).date() for d in days60]
        j = 0
        for i in range(121, len(daily)):
            b, pb, ppb = daily[i], daily[i - 1], daily[i - 2]
            day = b.time(8).date()
            while j < len(dates60) and dates60[j] < day:
                j += 1
            if j < min_hist:
                continue
            r = tags.get(pb.time(8).date(), {}).get(sym)
            if not (r and r[2]):
                continue
            h = daily[i - 120:i]
            row = {"day": day, "sym": sym, "prev": pb.close / ppb.close - 1, "gap": b.open / pb.close - 1,
                   "q": h[-1].close >= 50 and not ZT.trapped(ZT.overhead(h)), "hist": j, "o": b.open}
            row.update(features(daily, i))
            zs = zones_before(days60, j, pb.close)
            d60 = days60[j] if j < len(days60) and dates60[j] == day else []
            for cn, cs in COSTS.items():
                row[cn] = trades(b.open, b.high, b.close, pb.close, zs, cs)
                h6 = h60_trade(d60, pb.close, zs, cs)
                if h6:
                    row[cn]["h60"] = h6
            rows.append(row)
    return rows


BASE: dict = {}     # {半年: [(日期, 盲空淨報酬)]}：227 檔所有股票日（不篩選），看這段期間放空本身的順風逆風


def _stat(xs: list[tuple]) -> tuple:
    by: dict = {}
    for d, r in xs:
        by.setdefault(d, []).append(r)
    mu, t, n, g = I.cluster_mean_t(by)
    return n, g, mu, t


def _cell(rows: list, strat: str, cost: str = "0.435%") -> str:
    v = [(r["day"], r[cost][strat][0]) for r in rows if strat in r[cost]]
    if len(v) < 10:
        return f"—（{len(v)}）"
    n, g, mu, t = _stat(v)
    return f"{mu:+.2%}（{t:.1f}，{n}）"


def _half(d: dt.date) -> str:
    return f"{d.year}{'上' if d.month <= 6 else '下'}"


def curve(rows: list, strat: str, cost: str = "0.435%") -> dict:
    """每天把當天所有單平均（等權），累加成曲線。"""
    by: dict = {}
    for r in rows:
        if strat in r[cost]:
            by.setdefault(r["day"], []).append(r[cost][strat][0])
    days = sorted(by)
    eq, peak, mdd, xs = 0.0, 0.0, 0.0, []
    for d in days:
        x = sum(by[d]) / len(by[d])
        xs.append(x)
        eq += x
        peak = max(peak, eq)
        mdd = min(mdd, eq - peak)
    return {"days": len(days), "sum": eq, "mdd": mdd, "worst": min(xs) if xs else 0,
            "pos": sum(x > 0 for x in xs) / len(xs) if xs else 0, "avg_n": sum(len(v) for v in by.values()) / max(1, len(by))}


def report(rows: list) -> str:
    days = sorted({r["day"] for r in rows})
    A = rows
    B = [r for r in rows if r["prev"] >= 0.01]
    C = [r for r in B if r["q"]]
    o = ["#### 兩年日 K 回測", "",
         f"期間 {days[0]}～{days[-1]}（{len(days)} 個交易日；60 分 K 至少 60 天以後才開始）。股票池＝現在的 227 檔（倖存者偏差：都是現在還熱門的股票）。", "",
         "**選股 × 打法**：每筆淨報酬（分群 t，筆數）", "",
         "| 選股 | 股票日 | " + " | ".join(SNAME[s] for s in STRATS) + " | 成本 0.235% 時（依序） |",
         "|---|---|" + "---|" * len(STRATS) + "---|"]
    for nm, rs in (("只看標籤", A), ("標籤＋昨漲 ≥1%", B), ("標籤＋昨漲 ≥1%＋品質（現行名單）", C)):
        low = "／".join(_cell(rs, s, "0.235%").split("（")[0] for s in STRATS)
        o.append(f"| {nm} | {len(rs)} | " + " | ".join(_cell(rs, s) for s in STRATS) + f" | {low} |")
    o += ["", "**現行名單（標籤＋昨漲＋品質）的明細**", "",
          "| 打法 | 筆數 | 天數 | 每筆淨 | t | 勝率 | 被停損 | 漲停鎖住 | 每天等權累計 | 最大回撤 | 最差一天 | 賺錢的天 | 每天平均幾檔 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in STRATS:
        v = [r["0.435%"][s] for r in C if s in r["0.435%"]]
        n, g, mu, t = _stat([(r["day"], r["0.435%"][s][0]) for r in C if s in r["0.435%"]])
        cv = curve(C, s)
        o.append(f"| {SNAME[s]} | {n} | {g} | {mu:+.2%} | {t:.1f} | {sum(x[0] > 0 for x in v) / n:.0%} | {sum(x[1] for x in v) / n:.0%} | "
                 f"{sum(x[2] for x in v)} | {cv['sum']:+.1%} | {cv['mdd']:.1%} | {cv['worst']:+.2%} | {cv['pos']:.0%} | {cv['avg_n']:.1f} |")
    halves = sorted({_half(d) for d in days}, key=lambda x: (x[:4], x[4] != "上"))
    o += ["", "**每半年**（現行名單）：每筆淨（t，筆數）", "", "| 打法 | " + " | ".join(halves) + " |", "|---|" + "---|" * len(halves)]
    for s in STRATS:
        o.append(f"| {SNAME[s]} | " + " | ".join(_cell([r for r in C if _half(r["day"]) == h], s) for h in halves) + " |")
    o += ["", "**每半年**（只看標籤，不限昨漲）", "", "| 打法 | " + " | ".join(halves) + " |", "|---|" + "---|" * len(halves)]
    for s in STRATS:
        o.append(f"| {SNAME[s]} | " + " | ".join(_cell([r for r in A if _half(r["day"]) == h], s) for h in halves) + " |")
    o.append("| 對照：227 檔所有股票日盲空 | " + " | ".join(
        "{2:+.2%}（{3:.1f}，{0}）".format(*_stat([x for x in BASE.get(h, []) if x[0] >= days[0]])) for h in halves) + " |")
    full = [r for r in C if r["hist"] >= ZT.LONG_DAYS]
    if full:
        o += ["", f"長期區間滿 250 天以後（{min(r['day'] for r in full)} 起，區間畫法和現行工具一樣）："
              + "；".join(f"{SNAME[s]} {_cell(full, s)}" for s in STRATS)]
    o += ["", "**昨漲幅度**（標籤＋品質）", "", "| 昨漲 | " + " | ".join(SNAME[s] for s in STRATS) + " |", "|---|" + "---|" * len(STRATS)]
    AQ = [r for r in A if r["q"]]
    for nm, lo, hi in (("< 0%", -9, 0), ("0～1%", 0, 0.01), ("1～3%", 0.01, 0.03), ("3～5%", 0.03, 0.05), ("5～9%", 0.05, 0.09), ("≥ 9%（漲停附近）", 0.09, 9)):
        rs = [r for r in AQ if lo <= r["prev"] < hi]
        o.append(f"| {nm} | " + " | ".join(_cell(rs, s) for s in STRATS) + " |")
    o += ["", "**今天開盤跳空**（現行名單）", "", "| 開盤 vs 昨收 | " + " | ".join(SNAME[s] for s in STRATS) + " |", "|---|" + "---|" * len(STRATS)]
    for nm, lo, hi in (("≤ −2%", -9, -0.02), ("−2～0%", -0.02, 0), ("0～+2%", 0, 0.02), ("+2～+5%", 0.02, 0.05), ("≥ +5%", 0.05, 9)):
        rs = [r for r in C if lo <= r["gap"] < hi]
        o.append(f"| {nm} | " + " | ".join(_cell(rs, s) for s in STRATS) + " |")
    o += ["", "**60分K收回下緣空：昨漲 × 每半年**（標籤＋品質；成本 0.435%）", "", "| 昨漲 | " + " | ".join(halves) + " | 全期 | 成本 0.235% 全期 | 樣本外（2026-09-20 以前） |",
          "|---|" + "---|" * (len(halves) + 3)]
    for nm, lo in (("≥ 1%（現行）", 0.01), ("≥ 3%", 0.03), ("≥ 5%", 0.05), ("≥ 9%", 0.09)):
        rs = [r for r in AQ if r["prev"] >= lo]
        o.append(f"| {nm} | " + " | ".join(_cell([r for r in rs if _half(r["day"]) == h], "h60") for h in halves)
                 + f" | {_cell(rs, 'h60')} | {_cell(rs, 'h60', '0.235%')} | {_cell([r for r in rs if r['day'] < DESIGN_START], 'h60')} |")
    rs = [r for r in AQ if r["prev"] >= 0.03]
    cv = curve(rs, "h60")
    o.append(f"\n昨漲 ≥3% 的 60 分 K 版：每天等權累計 {cv['sum']:+.1%}、最大回撤 {cv['mdd']:.1%}、最差一天 {cv['worst']:+.2%}、"
             f"賺錢的天 {cv['pos']:.0%}、有單的天 {cv['days']}、每天平均 {cv['avg_n']:.1f} 檔。")
    nz = [r for r in C if "open" not in r["0.435%"]]
    o += ["", f"現行名單裡開盤上方 10% 內沒有區間（開盤空／掛下緣都不做）的股票日 {len(nz)} 個，這些日子盲空 {_cell(nz, 'blind')}；"
          f"有區間的日子盲空 {_cell([r for r in C if 'open' in r['0.435%']], 'blind')}。"]
    return "\n".join(o)


FEATS = [
    ("昨漲", "prev", [("1～3%", 0.01, 0.03), ("3～5%", 0.03, 0.05), ("5～7%", 0.05, 0.07), ("7～9.5%", 0.07, 0.095), ("≥9.5%", 0.095, 9)]),
    ("連漲天數", "up_n", [("1 天", 1, 2), ("2 天", 2, 3), ("3 天", 3, 4), ("≥4 天", 4, 99)]),
    ("昨收在當天高低的位置（0＝收最低、1＝收最高）", "clv", [("< 0.5", -1, 0.5), ("0.5～0.8", 0.5, 0.8), ("0.8～0.95", 0.8, 0.95), ("≥ 0.95（收最高）", 0.95, 9)]),
    ("昨天上影線佔全天振幅", "ush", [("< 5%", -1, 0.05), ("5～20%", 0.05, 0.2), ("20～40%", 0.2, 0.4), ("≥ 40%（長上影）", 0.4, 9)]),
    ("今天開盤跳空", "gap", [("≤ −2%", -9, -0.02), ("−2～0%", -0.02, 0), ("0～+2%", 0, 0.02), ("+2～+5%", 0.02, 0.05), ("≥ +5%", 0.05, 9)]),
    ("昨量 ÷ 前 20 日均量", "vr", [("< 1 倍", 0, 1), ("1～2 倍", 1, 2), ("2～3 倍", 2, 3), ("3～5 倍", 3, 5), ("≥ 5 倍", 5, 999)]),
    ("昨收離 20 日均線（乖離）", "bias", [("< 0%", -9, 0), ("0～5%", 0, 0.05), ("5～10%", 0.05, 0.1), ("10～20%", 0.1, 0.2), ("≥ 20%", 0.2, 9)]),
    ("前 5 天漲幅", "r5", [("< 0%", -9, 0), ("0～5%", 0, 0.05), ("5～10%", 0.05, 0.1), ("10～20%", 0.1, 0.2), ("≥ 20%", 0.2, 9)]),
]
SPLITS = (("2025", lambda d: d.year == 2025), ("2026", lambda d: d.year == 2026),
          ("樣本外（2026-09-20 以前）", lambda d: d < DESIGN_START))


def _cells(rs: list, s: str = "h60") -> str:
    return " | ".join([_cell(rs, s)] + [_cell([r for r in rs if f(r["day"])], s) for _, f in SPLITS] + [_cell(rs, "blind")])


def report_features(rows: list) -> str:
    AQ = [r for r in rows if r["q"]]
    hdr = ("| 條件 | 60分K版 全期 | 2025 | 2026 | 樣本外（2026-09-20 以前） | 盲空 全期 |", "|---|---|---|---|---|---|")
    o = ["#### 選股條件細分（60 分 K 收回下緣空；每格＝每筆淨（分群 t，筆數），成本 0.435%）", "",
         "底＝標籤＋品質（量 ≥5,000 張、週轉前 100、昨收 ≥50、非嚴重套牢）。", ""]
    for base_nm, base in (("昨漲 ≥1%（現行）", [r for r in AQ if r["prev"] >= 0.01]), ("昨漲 ≥3%", [r for r in AQ if r["prev"] >= 0.03])):
        o += [f"**底：{base_nm}**　整體 {_cell(base, 'h60')}", ""]
        for nm, key, bks in FEATS:
            if key == "prev" and base_nm != "昨漲 ≥1%（現行）":
                continue
            o += [f"_{nm}_", "", *hdr]
            for bn, lo, hi in bks:
                o.append(f"| {bn} | " + _cells([r for r in base if lo <= r[key] < hi]) + " |")
            o.append("")
        lim = [r for r in base if r["lim"]]
        o += [f"昨天漲停收盤：{_cell(lim, 'h60')}；昨天沒有漲停收盤：{_cell([r for r in base if not r['lim']], 'h60')}", ""]
    combos = [("昨漲≥3%（底）", lambda r: True),
              ("沒漲停、收最高（≥0.95）", lambda r: not r["lim"] and r["clv"] >= 0.95),
              ("沒漲停、收不到 0.95", lambda r: not r["lim"] and r["clv"] < 0.95),
              ("昨漲停收盤", lambda r: r["lim"]),
              ("開高 ≥+2%", lambda r: r["gap"] >= 0.02),
              ("開在 −2%～+2%", lambda r: -0.02 <= r["gap"] < 0.02),
              ("開高 ≥+2%、收最高", lambda r: r["gap"] >= 0.02 and r["clv"] >= 0.95),
              ("開高 ≥+2% 或 昨漲停", lambda r: r["gap"] >= 0.02 or r["lim"])]
    B3 = [r for r in AQ if r["prev"] >= 0.03]
    o += ["**組合**（底＝昨漲 ≥3%）", "", "| 條件 | 全期 | 2025 | 2026 | 樣本外（2026-09-20 以前） | 成本 0.235% 全期 |", "|---|---|---|---|---|---|"]
    for nm, pred in combos:
        rs = [r for r in B3 if pred(r)]
        o.append(f"| {nm} | {_cell(rs, 'h60')} | {_cell([r for r in rs if r['day'].year == 2025], 'h60')} | "
                 f"{_cell([r for r in rs if r['day'].year == 2026], 'h60')} | {_cell([r for r in rs if r['day'] < DESIGN_START], 'h60')} | "
                 f"{_cell(rs, 'h60', '0.235%')} |")
    o.append("")
    # 只用 2025 挑條件，2026 驗證
    base = [r for r in AQ if r["prev"] >= 0.03]
    b25 = _stat([(r["day"], r["0.435%"]["h60"][0]) for r in base if r["day"].year == 2025 and "h60" in r["0.435%"]])
    cand = []
    for nm, key, bks in FEATS:
        if key == "prev":
            continue
        for bn, lo, hi in bks:
            for lab, pred in ((f"{nm} {bn}", lambda r, k=key, a=lo, b=hi: a <= r[k] < b),
                              (f"{nm} ≥ {bn.split('～')[0].split(' ')[0]}", lambda r, k=key, a=lo: r[k] >= a)):
                rs = [r for r in base if pred(r) and "h60" in r["0.435%"]]
                y25 = [(r["day"], r["0.435%"]["h60"][0]) for r in rs if r["day"].year == 2025]
                if len(y25) < 40:
                    continue
                n, g, mu, t = _stat(y25)
                cand.append((t, mu, lab, pred))
    cand = sorted({c[2]: c for c in cand}.values(), key=lambda c: -c[0])
    picked = [c for c in cand if c[1] - b25[2] >= 0.001 and c[0] >= 1.0][:5]
    o += ["**只用 2025 挑條件、拿 2026 驗證**（底＝昨漲 ≥3%；挑法：2025 年至少 40 筆、比底多 ≥0.1 個百分點、t ≥ 1，取 t 最高的 5 個）", "",
          f"底在 2025：{b25[2]:+.2%}（t {b25[3]:.1f}，{b25[0]} 筆）；2026：{_cell([r for r in base if r['day'].year == 2026], 'h60')}", "",
          "| 2025 挑到的條件 | 2025 | 2026 | 2026-01～09-20 |", "|---|---|---|---|"]
    for t, mu, lab, pred in picked:
        rs = [r for r in base if pred(r)]
        o.append(f"| {lab} | {mu:+.2%}（{t:.1f}） | {_cell([r for r in rs if r['day'].year == 2026], 'h60')} | "
                 f"{_cell([r for r in rs if r['day'].year == 2026 and r['day'] < DESIGN_START], 'h60')} |")
    if len(picked) >= 2:
        rs = [r for r in base if picked[0][3](r) and picked[1][3](r)]
        o.append(f"| 前兩個同時成立 | {_cell([r for r in rs if r['day'].year == 2025], 'h60')} | {_cell([r for r in rs if r['day'].year == 2026], 'h60')} | "
                 f"{_cell([r for r in rs if r['day'].year == 2026 and r['day'] < DESIGN_START], 'h60')} |")
    return "\n".join(o)


def check(daily_dir: str, m60_dir: str, pool_dir: str) -> str:
    """最近 40 天：同一套日 K 算法，區間換成真正的 15 分 K 20 天區間（＋長期），和代替區間比。"""
    import zone_playbook as Z
    import zone_tactics as T
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    dl = {f[:-11]: load(os.path.join(pool_dir, f)) for f in os.listdir(pool_dir) if f.endswith("_1d_1y.json")}
    tags = CB.tag_table(dl, {k: v.get("shares") for k, v in names.items()})
    acc = {"real": {}, "proxy": {}}
    for sym, (ctxs, _) in sorted(Z.load_pool(pool_dir).items()):
        days60 = ZT.by_day([b for b in load(os.path.join(m60_dir, f"{sym}_60m_2y.json")) if 0 <= I.minute_of(b) < I.CONT_END])
        dates60 = [d[0].time(8).date() for d in days60]
        zm = I.daily_zones(ctxs)
        for c in ctxs:
            if c.day not in zm or not CB.tagged(tags, sym, dl[sym], c.day) or (Z.prev_ret(c) or 0) < 0.01 or not T.quality_ok(dl[sym], c.day):
                continue
            h = [b for b in dl[sym] if b.time(8).date() < c.day]
            j = sum(1 for x in dates60 if x < c.day)
            lz = ZT.long_zones([b for d in days60[max(0, j - ZT.LONG_DAYS):j] for b in d], h[-1].close)
            day = (c.bars[0].open, max(b.high for b in c.bars), c.bars[-1].close, h[-1].close)
            d60 = days60[j] if j < len(days60) and dates60[j] == c.day else []
            zreal = ZT.merge_zones(zm[c.day]["密集"], lz)
            for k, zs in (("real", zreal), ("proxy", zones_before(days60, j, h[-1].close))):
                tr = trades(*day, zs, Costs())
                h6 = h60_trade(d60, h[-1].close, zs, Costs())
                if h6:
                    tr["h60"] = h6
                for s, v in tr.items():
                    acc[k].setdefault(s, []).append((c.day, v[0]))
            e5 = [e for e in (T.setup_second(c, zreal, "RH", 120), T.setup_second(c, zreal, "RN", 120)) if e]
            if e5:
                acc["real"].setdefault("5m二攻", []).append((c.day, T.trade(c, min(e5, key=lambda e: e.i_sig))["ret"]))
            ez = Z.setup_zone(c, zreal, -1, 120)
            if ez:
                acc["real"].setdefault("5mZ", []).append((c.day, T.trade(c, ez)["ret"]))
    o = ["**區間代替版檢查**（最近 40 天、現行名單；開盤空／掛下緣用日內資料的開高收）", "", "| 打法 | 真正的區間 | 代替區間 |", "|---|---|---|"]
    f = lambda v: "{2:+.2%}（t {3:.1f}，{0} 筆）".format(*_stat(v)) if v else "—"
    for s in STRATS:
        o.append(f"| {SNAME[s]} | {f(acc['real'].get(s, []))} | {f(acc['proxy'].get(s, []))} |")
    o.append(f"| 對照：5 分 K 二攻 RH＋RN（11:00 前） | {f(acc['real'].get('5m二攻', []))} | — |")
    o.append(f"| 對照：5 分 K Z 收回下緣（11:00 前） | {f(acc['real'].get('5mZ', []))} | — |")
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--daily", default=f"{ROOT}/data/raw/daily5y")
    ap.add_argument("--m60", default=f"{ROOT}/data/raw/2026-12-17/long")
    ap.add_argument("--pool", default=f"{ROOT}/data/raw/nightly")
    ap.add_argument("--end", default="2026-12-17", help="最後一個完整交易日（之後的日 K 不用）")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--features", action="store_true", help="§7.19 選股條件細分")
    a = ap.parse_args(argv)
    if a.check:
        print(check(a.daily, a.m60, a.pool))
        return
    rows = collect(a.daily, a.m60, dt.date.fromisoformat(a.end))
    print(report_features(rows) if a.features else report(rows))


if __name__ == "__main__":
    main()

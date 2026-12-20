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

二攻 vs 盲空（使用者 12/19 問）：最好的幾種選股（漲停、昨漲 ≥3%＋收最高、昨漲 ≥3%；12/20 加「收最高但沒漲停」）、密集區，比每筆、每個股票日、
  勝率、標準差、最差一筆、最差 5%、每天投入一份資金的累積和最大回落；盲空另外加兩種停損（上方最近密集區上緣＋1 檔、固定 3%）。

出場時間比較（使用者 12/19 要求）：同一筆進場、停損照舊（盤中碰到就出），沒被停損的分別在
  12:30（12:30 那根開盤）、13:00（13:00 那根開盤）、13:25（現行：13:20 那根收盤＝連續撮合最後一筆）、
  最後一盤（13:30 收盤集合競價＝日 K 收盤價）出場。

二攻的停利規則（使用者 12/20 要求；決定以後都圍繞二攻做）：同一筆進場、停損照舊，條件沒成立就 13:20 那根收盤出場。
  ① 碰到下個或下下個支撐區、二站（二攻倒過來）就回補  ② 下個支撐區上緣  ③ 下個支撐區中點  ④ 下個支撐區下緣  ⑤ 下下個支撐區上緣
  ⑥ 下下個支撐區上緣二站（只看下下個）  ⑦ 下下個支撐區中點  ⑧ 下下個支撐區下緣（12/20 使用者電腦上的版本先加、報告已跑，這裡補進版控）

區間畫法變體（使用者 12/20 問 8234 上面區間太少；§7.25）：同一天、同一個二攻規則（13:20 出場），只換區間：
  現行      20 天 15 分 K＋長期 250 天 60 分 K
  長期兩年  長期改用 500 天（約兩年，資料有多少用多少）
  現行＋遠期  再加兩年 60 分 K、跟現行不重疊的區（＝圖解頁灰色的參考區）也出訊號
  只算一次  連續一字 K 棒（最高＝最低、前一根已經碰到同一個價，例如鎖漲停）只留第一根再找轉折（20 天、長期都是）
  兩者      只算一次＋長期兩年
  證明有幫助才改正式畫法（要三邊一起改：zone_tool、zone_tool_mobile、intraday）。

  python3 tools/sj_backtest.py --out sj_report.md   # 報告（UTF-8）
  python3 tools/sj_backtest.py --compare    # 先檢查：永豐 5 分 K 和 Yahoo 5 分 K（最近 60 天）對不對得起來
  python3 tools/sj_backtest.py --yahoo-zv data/raw/2026-12-17/long   # §7.25 區間變體試跑（Yahoo 60 天 5 分 K＋兩年 60 分 K）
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
from market_data import Bar, load  # noqa: E402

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


EXITS = (("1230", "12:30", "time:210"), ("1300", "13:00", "time:240"), ("1325", "13:25（現行）", "hold"),
         ("close", "最後一盤（收盤競價）", "close"))


def exit_variants(c, e, official_close: float | None) -> dict | None:
    """同一筆進場（訊號下一根開盤），停損照舊，換不同的時間出場。進場價已經在停損外面就不算（和 T.trade 一樣）。"""
    i_e = e.i_sig + 1
    if i_e >= len(c.bars):
        return None
    px = c.bars[i_e].open
    if e.stop is not None and (px - e.stop) * e.side <= 0:
        return None
    out = {}
    for k, _, mode in EXITS:
        ex, _, _ = Z.run_exit(c.bars, i_e, e.side, e.stop, None, mode, official_close=official_close)
        out[k] = Z.net_ret(px, ex, e.side)
    return out


def blind_exits(c, official_close: float | None) -> dict | None:
    """09:05 盲空（不設停損）換不同的時間出場。"""
    d = c.bars
    if len(d) < 3:
        return None
    px, out = d[1].open, {}
    for k, _, mode in EXITS:
        if mode == "close":
            ex = official_close if official_close is not None else d[-1].close
        elif mode == "hold":
            ex = d[-1].close
        else:
            t = int(mode.split(":")[1])
            ex = next((b.open for b in d[2:] if I.minute_of(b) >= t), d[-1].close)
        out[k] = Z.net_ret(px, ex, -1)
    return out


def day_exits(c, zs, official_close: float | None) -> dict:
    out = {}
    for k, e in (("second", _first(T.setup_second(c, zs, "RH", 120), T.setup_second(c, zs, "RN", 120))),
                 ("M", T.setup_second(c, zs, "M", 120)), ("Z", Z.setup_zone(c, zs, -1, last_min=60))):
        x = exit_variants(c, e, official_close) if e else None
        if x:
            out[k] = x
    b = blind_exits(c, official_close)
    if b:
        out["blind"] = b
    return out


def blind_stops(c, zs) -> dict:
    """09:05 盲空加停損（抱到 13:25）：
    blindZ＝停損放在進場價上方最近的密集區上緣＋1 檔（進場價就在區間裡＝那個區的上緣；上方 10% 內沒有區＝不設停損）；
    blind3＝停損固定在進場價上方 3%。"""
    d = c.bars
    if len(d) < 3:
        return {}
    px = d[1].open
    out = {}
    hs = [z[1] for z in zs if z[1] > px and z[1] <= px * 1.10]
    stz = I.ceil_tick(min(hs) + I.tick(min(hs)) * 0.5) if hs else None
    for k, stp in (("blindZ", stz), ("blind3", I.ceil_tick(px * 1.03))):
        ex, _, why = Z.run_exit(d, 1, -1, stp, None, "hold")
        out[k] = (Z.net_ret(px, ex, -1), why == "stop")
    return out


TP = (("t1325", "13:20 那根收盤（現行）"), ("stand", "① 下個／下下個支撐區二站"), ("s1hi", "② 下個支撐區上緣"),
      ("s1mid", "③ 下個支撐區中點"), ("s1lo", "④ 下個支撐區下緣"), ("s2hi", "⑤ 下下個支撐區上緣"),
      ("s2stand", "⑥ 下下個支撐區上緣二站"), ("s2mid", "⑦ 下下個支撐區中點"), ("s2lo", "⑧ 下下個支撐區下緣"))


def second_entry(c, zs):
    return _first(T.setup_second(c, zs, "RH", 120), T.setup_second(c, zs, "RN", 120))


def supports(zs: list, px: float) -> list[tuple[float, float]]:
    """進場價下面的支撐區（整個區都在進場價以下），由近到遠。"""
    return sorted(((z[0], z[1]) for z in zs if z[1] < px), key=lambda z: -z[1])


def stand_confirm(bars: list, start: int, zone: tuple, mode: str) -> int | None:
    """支撐區「二站」＝把進場的二攻（RH、RN）上下倒過來（使用者 12/20：碰到支撐區、跌不下去就停利）。
    到了：從上面碰進來（前一根收在上緣以上、這根最低 ≤ 上緣；start 那根拿開盤價當前一根收盤）。
    收破下緣＝支撐跌破，取消（要重新碰進來）。
    一站：碰進來以後第一次收回上緣以上，記 L1＝碰進來以來最低、H1＝那根最高。
    RH  之後又碰回上緣以下（最低 ≤ 上緣）、沒破 L1＝二站，再收回上緣以上 → 確認；破了 L1 就取消。
    RN  之後回檔到上緣上方半個寬以內（最低 ≤ 上緣＋0.5 寬）但沒碰到上緣，再收過 H1 → 確認；碰到上緣就取消（換 RH 那條路）。
    回傳確認那根的 index（下一根開盤回補），沒有就 None。"""
    lo, hi = zone
    w = hi - lo
    st = None
    for i in range(start, len(bars)):
        b = bars[i]
        ref = bars[i - 1].close if i > start else bars[start].open
        if st is None:
            if not (ref > hi >= b.low):
                continue
            st = {"ph": "in", "ext": b.low, "l1": None, "h1": None, "att": False}
        else:
            st["ext"] = min(st["ext"], b.low)
        if b.close < lo:
            st = None
            continue
        if st["ph"] == "in":
            if b.close > hi:
                st.update(ph="out", l1=st["ext"], h1=b.high)
            continue
        if mode == "RH":
            if b.low <= hi:
                if b.low < st["l1"]:
                    st = None
                    continue
                st["att"] = True
            if st["att"] and b.close > hi:
                return i
        else:
            if b.low <= hi:
                st = None
                continue
            if b.low <= hi + 0.5 * w and b.close <= st["h1"]:
                st["att"] = True
            elif st["att"] and b.close > st["h1"]:
                return i
    return None


def tp_exit(bars: list, i_e: int, stop: float | None, target: float | None = None, x_at: int | None = None,
            through: float = 0.0) -> tuple[float, str]:
    """空單，i_e 那根開盤進場。停損照舊（盤中碰到就出、跳空過停損就開盤價）；同一根碰到停損和停利算停損先到。
    target＝限價回補價：開盤就在 target 以下＝開盤價成交；盤中最低 ≤ target−through 才算成交，成交在 target
    （through＝0 碰到就算；1 檔＝要穿過 1 檔才算，保守版）。x_at＝在這一根開盤回補（二站確認的下一根）。
    都沒有就最後一根（13:20 那根）收盤。回傳（出場價, 'stop'／'target'／'time'）。"""
    last = len(bars) - 1
    for j in range(i_e, last + 1):
        b = bars[j]
        if j > i_e:
            if stop is not None and b.open >= stop:
                return b.open, "stop"
            if x_at is not None and j == x_at:
                return b.open, "target"
            if target is not None and b.open <= target:
                return b.open, "target"
        if stop is not None and b.high >= stop:
            return stop, "stop"
        if target is not None and b.low <= target - through:
            return target, "target"
    return bars[last].close, "time"


def tp_variants(c, e, zs) -> dict | None:
    """同一筆二攻進場、同一個停損，換不同的停利；停利條件沒成立就 13:20 那根收盤出場。
    回傳 {規則: (淨報酬, 出場原因, 要穿價 1 檔才成交時的淨報酬)}，
    另外 "_"＝(有下個支撐區, 有下下個, 離下個上緣, 離下個下緣, 離下下個上緣, 離下下個下緣)。"""
    i_e = e.i_sig + 1
    d = c.bars
    if i_e >= len(d):
        return None
    px = d[i_e].open
    if e.stop is not None and px >= e.stop:
        return None
    sup = supports(zs, px)
    s1 = sup[0] if sup else None
    s2 = sup[1] if len(sup) > 1 else None
    tg = {"t1325": None,
          "s1hi": _tick_round(s1[1]) if s1 else None,
          "s1mid": _tick_round((s1[0] + s1[1]) / 2) if s1 else None,
          "s1lo": _tick_round(s1[0]) if s1 else None,
          "s2hi": _tick_round(s2[1]) if s2 else None,
          "s2mid": _tick_round((s2[0] + s2[1]) / 2) if s2 else None,
          "s2lo": _tick_round(s2[0]) if s2 else None}
    out = {}
    for k, t in tg.items():
        ex, why = tp_exit(d, i_e, e.stop, t)
        ex2, _ = tp_exit(d, i_e, e.stop, t, through=I.tick(t) if t else 0.0)
        out[k] = (Z.net_ret(px, ex, -1), why, Z.net_ret(px, ex2, -1))
    for k, zz in (("stand", (s1, s2)), ("s2stand", (s2,))):          # ⑥＝同 ① 的二站，只看下下個支撐區
        ix = [x for z in zz if z for m in ("RH", "RN") if (x := stand_confirm(d, i_e, z, m)) is not None]
        xa = min(ix) + 1 if ix and min(ix) + 1 < len(d) else None
        ex, why = tp_exit(d, i_e, e.stop, None, x_at=xa)
        r = Z.net_ret(px, ex, -1)
        out[k] = (r, why, r)
    out["_"] = (s1 is not None, s2 is not None, (px - s1[1]) / px if s1 else None,
                (px - s1[0]) / px if s1 else None, (px - s2[1]) / px if s2 else None,
                (px - s2[0]) / px if s2 else None)
    return out


ZV = (("cur", "現行（20 天＋長期 250 天）"), ("y2", "長期改兩年（500 天）"), ("far", "現行＋遠期（兩年不重疊的也出訊號）"),
      ("flat1", "鎖漲停只算一次"), ("both", "只算一次＋長期兩年"))


def collapse_flat(bars: list) -> list:
    """連續一字 K 棒只留第一根：最高＝最低、而且前一根（留下來的）已經碰到同一個價就跳過。
    鎖漲停一整段在原本的轉折算法裡每根都算一個高點（同價也算），密集區的轉折數會被灌水（§7.25 的 8234）。"""
    out: list = []
    for b in bars:
        if out and b.high == b.low and (out[-1].high == b.high or out[-1].low == b.low):
            continue
        out.append(b)
    return out


def daily_zones_v(ctxs, flat1: bool = False, lookback: int = 20, width_pct: float = 0.017,
                  min_count: int = 4) -> dict:
    """I.daily_zones 的密集區（flat1=False 時一模一樣）；flat1＝找轉折前先 collapse_flat。寬度、上下界照原本的 K 棒算。"""
    days = [I.resample_day(c.bars, 15) for c in ctxs]
    out = {}
    for d in range(lookback, len(days)):
        past = [b for x in days[d - lookback:d] for b in x]
        piv = [p for _, p, _ in I.series_pivots(collapse_flat(past) if flat1 else past, 2)]
        if not piv:
            continue
        out[ctxs[d].day] = I.pick_zones(piv, past[-1].close * width_pct, min(b.low for b in past),
                                        max(b.high for b in past), lambda n: n >= min_count)
    return out


def long_zones_v(bars60: list, close: float, days: int = ZT.LONG_DAYS, flat1: bool = False,
                 width_pct: float = 0.017, min_count: int = ZT.LONG_MIN) -> list:
    """ZT.long_zones（flat1=False 時一模一樣）；flat1＝找轉折前先 collapse_flat。"""
    ds = ZT.by_day([b for b in bars60 if 0 <= I.minute_of(b) < I.CONT_END])[-days:]
    past = [b for d in ds for b in d]
    if len(past) < 50:
        return []
    piv = [p for _, p, _ in I.series_pivots(collapse_flat(past) if flat1 else past, 2)]
    w = close * width_pct
    return I.pick_zones(piv, w, min(b.low for b in past), max(b.high for b in past) + w / 4, lambda n: n >= min_count)


def zone_sets(zs: list, z20f: list, days60: list, j: int, pc: float) -> dict:
    """五種區間（ZV）。zs＝現行；z20f＝只算一次的 20 天區；days60＝每天的 60 分 K；j＝今天以前有幾天。"""
    p250 = [b for d in days60[max(0, j - ZT.LONG_DAYS):j] for b in d]
    p500 = [b for d in days60[max(0, j - ZT.FAR_DAYS):j] for b in d]
    l500 = long_zones_v(p500, pc, ZT.FAR_DAYS)
    z20 = [z[:3] for z in zs if z[3] == "20天"]
    return {"cur": zs, "y2": ZT.merge_zones(z20, l500),
            "far": zs + [(a, b, n, "遠期") for a, b, n in l500 if not any(a < y and b > x for x, y, *_ in zs)],
            "flat1": ZT.merge_zones(z20f, long_zones_v(p250, pc, ZT.LONG_DAYS, True)),
            "both": ZT.merge_zones(z20f, long_zones_v(p500, pc, ZT.FAR_DAYS, True))}


def zone_variants(c, sets: dict) -> dict:
    """每種區間各做一次二攻（13:20 出場）：{畫法: (淨報酬, 被停損) 或 None}；"_"＝{畫法: 區間跟現行不一樣}。"""
    key = lambda zs: sorted((round(z[0], 4), round(z[1], 4)) for z in zs)  # noqa: E731
    out: dict = {"_": {k: key(v) != key(sets["cur"]) for k, v in sets.items()}}
    for k, zs in sets.items():
        e = second_entry(c, zs)
        t = T.trade(c, e) if e else None
        out[k] = (t["ret"], t["why"] == "stop") if t else None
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


DIAG: dict = {}


def raw_daily(bars5: list[Bar]) -> dict:
    """永豐 5 分 K 合成原始日 K：{日期: (日 K, 有沒有收盤撮合那根)}。13:25 那根含 13:30 收盤撮合，有的話收盤＝最後一盤；
    量換成股（永豐是張，Yahoo 是股）。"""
    out = {}
    for d in ZT.by_day(bars5):
        out[d[0].time(8).date()] = (Bar(d[0].ts, d[0].open, max(b.high for b in d), min(b.low for b in d), d[-1].close,
                                        sum(b.volume for b in d) * 1000), I.minute_of(d[-1]) >= I.CONT_END)
    return out


def fix_daily(daily: list[Bar], raw: dict) -> tuple[list[Bar], float]:
    """Yahoo 日 K 換成原始價。Yahoo 有些股票的歷史價格還原過配股、減資（收盤變成 320.4545 這種不在檔位上的數），
    和永豐的原始 5 分 K 混用會出錯（例如最後一盤出場價偏低、昨收偏低）。
    永豐有收盤撮合那根的日子：直接用永豐合成的日 K，並記下「永豐收盤 ÷ Yahoo 收盤」的比例；
    永豐有資料但沒有收盤撮合：開高低量用永豐，收盤用 Yahoo×比例；永豐沒有的日子：Yahoo 開高低收×比例、量÷比例
    （更早的日子用第一個比例）。一天都沒有收盤撮合時，用 13:25 前最後一筆當收盤估比例。回傳（修正後日 K, 最大 |比例−1|）。"""
    days = [b.time(8).date() for b in daily]
    anchors = {d for d, (_, a) in raw.items() if a} or set(raw)
    first = next((i for i, d in enumerate(days) if d in anchors and daily[i].close), None)
    if first is None:
        return daily, 0.0
    f = raw[days[first]][0].close / daily[first].close
    out, dev = [], 0.0
    for b, d in zip(daily, days):
        r = raw.get(d)
        if r is not None and b.close:
            if d in anchors:
                f = r[0].close / b.close
                out.append(Bar(b.ts, r[0].open, r[0].high, r[0].low, r[0].close, r[0].volume))
            else:
                out.append(Bar(b.ts, r[0].open, r[0].high, r[0].low, b.close * f, r[0].volume))
        else:
            out.append(Bar(b.ts, b.open * f, b.high * f, b.low * f, b.close * f, b.volume / f if f else b.volume))
        dev = max(dev, abs(f - 1))
    return out, dev


def load_universe(path: str, key: str = "A") -> set:
    """market_universe.py 的 data/universe/pit_lists.csv → {(收盤那天, 代號)}：當時全市場名單 A 或 B（給下一個交易日用）。"""
    out = set()
    with open(path, encoding="utf-8") as f:
        head = f.readline().strip().split(",")
        ik, isym, iday = head.index(key), head.index("sym"), head.index("day")
        for line in f:
            r = line.strip().split(",")
            if r[ik] == "1":
                out.add((dt.date.fromisoformat(r[iday]), r[isym]))
    return out


def collect(sj_dir: str, daily_dir: str, end: dt.date, universe: set | None = None) -> list[dict]:
    """universe 有給＝每天只做「前一個交易日收盤時在全市場名單上」的股票（取代股票池內排名的 tag_table）。"""
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    ds = {f[:-11]: [b for b in load(os.path.join(daily_dir, f)) if b.time(8).date() <= end]
          for f in os.listdir(daily_dir) if f.endswith("_1d_5y.json")}
    files = sorted(f for f in os.listdir(sj_dir) if f.endswith("_5m_sj.json"))
    adj, auc_days, all_days, vr = {}, 0, 0, []
    for n, f in enumerate(files, 1):                     # 第一輪：日 K 換成永豐原始價（標籤、昨收、最後一盤都用它）
        sym = f[:-len("_5m_sj.json")]
        print(f"[日 K 校正 {n}/{len(files)}] {sym}", file=sys.stderr, flush=True)
        if sym not in ds:
            continue
        b5 = [b for b in load(os.path.join(sj_dir, f)) if b.time(8).date() <= end]
        if not b5:
            continue
        raw = raw_daily(b5)
        yv = {b.time(8).date(): b.volume for b in ds[sym][-60:]}
        vr += [raw[d][0].volume / v for d, v in yv.items() if d in raw and v > 0][:20]
        ds[sym], dev = fix_daily(ds[sym], raw)
        if dev > 0.005:
            adj[sym] = dev
        for d in ZT.by_day(b5):
            all_days += 1
            auc_days += I.minute_of(d[-1]) >= I.CONT_END
    vr.sort()
    DIAG.update(adj=adj, auc=auc_days / max(1, all_days), vr=vr[len(vr) // 2] if vr else None)
    tags = CB.tag_table(ds, {k: v.get("shares") for k, v in names.items()})
    rows = []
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
        zm1 = None                                                       # 只算一次的 20 天區（用到才算）
        days60 = [I.resample_day(d, 60) for d in ZT.by_day(bars5)]
        dates60 = [d[0].time(8).date() for d in days60]
        didx = {b.time(8).date(): i for i, b in enumerate(daily)}
        for c in ctxs:
            i = didx.get(c.day)
            ok = ((daily[i - 1].time(8).date(), sym) in universe) if universe is not None and i else \
                CB.tagged(tags, sym, daily, c.day)
            if c.day not in zm or i is None or i < 121 or not ok:
                continue
            j = sum(1 for x in dates60 if x < c.day)
            pc = daily[i - 1].close
            zs = ZT.merge_zones(zm[c.day]["密集"], ZT.long_zones([b for d in days60[max(0, j - ZT.LONG_DAYS):j] for b in d], pc))
            h = daily[i - 120:i]
            row = {"day": c.day, "sym": sym, "prev": pc / daily[i - 2].close - 1, "gap": c.bars[0].open / pc - 1,
                   "q": h[-1].close >= 50 and not ZT.trapped(ZT.overhead(h)), "hist": j}
            row.update(features(daily, i))
            row["r"] = day_result(c, zs)
            row["x"] = day_exits(c, zs, daily[i].close)
            row["auc"] = daily[i].close / c.bars[-1].close - 1          # 最後一盤 vs 13:25：檢查用，平均應該接近 0
            row["r"].update(blind_stops(c, zs))
            e2 = second_entry(c, zs)
            row["tp"] = tp_variants(c, e2, zs) if e2 else None
            if row["q"] and row["prev"] >= 0.03:                       # 區間畫法變體：只跑報告用得到的名單
                if zm1 is None:
                    zm1 = daily_zones_v(ctxs, True)
                row["zv"] = zone_variants(c, zone_sets(zs, zm1.get(c.day, []), days60, j, pc))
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


def _diag(rows: list) -> str:
    adj = DIAG.get("adj", {})
    au = sorted(r["auc"] for r in rows if "auc" in r)
    top = "、".join(f"{k}（{v:.0%}）" for k, v in sorted(adj.items(), key=lambda x: -x[1])[:5])
    return (f"資料檢查：Yahoo 日 K 有還原過（和永豐原始價差 >0.5%）的 {len(adj)} 檔已改用永豐原始價"
            + (f"，差最多的 {top}" if top else "") + "；"
            + f"有 13:25～13:30 收盤撮合那根的交易日 {DIAG.get('auc', 0):.0%}；"
            + (f"永豐量×1000 ÷ Yahoo 量 中位數 {DIAG['vr']:.2f}（應該接近 1）；" if DIAG.get("vr") else "")
            + (f"最後一盤相對 13:25 的價差：平均 {sum(au) / len(au):+.2%}、中位數 {au[len(au) // 2]:+.2%}（應該接近 0）。" if au else ""))


def report(rows: list) -> str:
    days = sorted({r["day"] for r in rows})
    AQ = [r for r in rows if r["q"]]
    sel = [("標籤＋品質（不限昨漲）", AQ), ("昨漲 ≥1%（12/18 以前的名單）", [r for r in AQ if r["prev"] >= 0.01]),
           ("昨漲 ≥3%（現行名單，12/19 起）", [r for r in AQ if r["prev"] >= 0.03]),
           ("昨漲 ≥3%＋開高 ≥+2%", [r for r in AQ if r["prev"] >= 0.03 and r["gap"] >= 0.02]),
           ("昨漲 ≥3%＋開在 ±2% 內", [r for r in AQ if r["prev"] >= 0.03 and -0.02 <= r["gap"] < 0.02]),
           ("昨漲 ≥3%＋昨天收最高", [r for r in AQ if r["prev"] >= 0.03 and r["clv"] >= 0.95]),
           ("昨漲 ≥9.5%（漲停）", [r for r in AQ if r["prev"] >= 0.095]),
           # 12/20 加：收最高那組大部分是漲停，拆出沒漲停的看收最高本身有沒有用（放最後，前面的位置不動）
           ("昨漲 3%～9.5%＋昨天收最高（沒漲停）", [r for r in AQ if 0.03 <= r["prev"] < 0.095 and r["clv"] >= 0.95])]
    o = ["#### 永豐 5 分 K 兩年回測（使用者原本的打法）", "",
         f"期間 {days[0]}～{days[-1]}（{len(days)} 天），{len({r['sym'] for r in rows})} 檔；每格＝每筆淨（分群 t，筆數），成本 0.435%。", "",
         _diag(rows), "",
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
    st = [r for r in AQ if r["prev"] >= 0.03 and "second" in r["r"]]
    if st:
        o.append(f"\n現行名單（昨漲 ≥3%）的二攻：被停損 {sum(r['r']['second'][1] for r in st) / len(st):.0%}。")
    o += ["", tp_report(sel), "", zv_report(sel), "", versus_report(sel), "", exit_report(sel), "", grid_report(sel)]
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


VS = (("second", "二攻 RH＋RN"), ("blind", "09:05 盲空（不停損）"), ("blindZ", "盲空＋停損上方密集區"),
      ("blind3", "盲空＋停損 3%"))


def _risk(rs: list, s: str) -> list[str]:
    """每筆：筆數、每筆淨（t）、樣本外、勝率、標準差、最差一筆、最差 5%、被停損；
    每天（當天所有出手平均、沒出手算 0，像每天投入一份資金）：累積、最大回落、最差一天、賺錢天數；另外每個股票日（沒訊號算 0）。"""
    xs = [(r["day"], r["r"][s][0], r["r"][s][1]) for r in rs if s in r["r"]]
    if len(xs) < 10:
        return [f"—（{len(xs)}）"] + ["—"] * 11
    by: dict = {}
    for d, v, _ in xs:
        by.setdefault(d, []).append(v)
    mu, t, n, _ = I.cluster_mean_t(by)
    early = {d: v for d, v in by.items() if d < DESIGN_START}
    eo = I.cluster_mean_t(early) if sum(len(v) for v in early.values()) >= 10 else None
    v = sorted(x[1] for x in xs)
    sd = (sum((x - mu) ** 2 for x in v) / (len(v) - 1)) ** 0.5
    days = sorted({r["day"] for r in rs})
    daily = [sum(by[d]) / len(by[d]) if d in by else 0.0 for d in days]
    cum = peak = mdd = 0.0
    for x in daily:
        cum += x
        peak = max(peak, cum)
        mdd = min(mdd, cum - peak)
    traded = [x for d, x in zip(days, daily) if d in by]
    return [str(n), f"{mu:+.2%}（{t:.1f}）", f"{eo[0]:+.2%}（{eo[1]:.1f}）" if eo else "—",
            f"{sum(x > 0 for x in v) / len(v):.0%}", f"{sd:.2%}", f"{v[0]:+.1%}", f"{v[max(0, len(v) // 20 - 1)]:+.1%}",
            f"{sum(x[2] for x in xs) / len(xs):.0%}", f"{sum(x[1] for x in xs) / len(rs):+.2%}",
            f"{cum:+.1%}", f"{mdd:.1%}", f"{min(daily):+.1%}／{sum(x > 0 for x in traded) / max(1, len(traded)):.0%}"]


def versus_report(sel: list) -> str:
    o = ["#### 二攻 vs 盲空（密集區、最好的幾種選股）", "",
         "都抱到 13:25。盲空＝09:05 開盤空；「停損上方密集區」＝進場價上方最近的密集區上緣＋1 檔（上方 10% 內沒有區就不設）。"
         "累積／最大回落／最差一天：每天把當天所有出手平均（像每天投入一份資金），沒出手的天算 0，再一天一天加起來。"
         "「每個股票日」＝總報酬 ÷ 符合條件的股票日（沒出手算 0）。", ""]
    for nm, rs in (sel[6], sel[5], sel[2]) + tuple(sel[7:8]):
        o += [f"**{nm}**（{len(rs)} 個股票日）", "",
              "| 打法 | 筆數 | 每筆淨（t） | 樣本外 | 勝率 | 標準差 | 最差一筆 | 最差 5% | 被停損 | 每個股票日 | 累積 | 最大回落 | 最差一天／出手日賺錢比例 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for s_, lab in VS:
            o.append(f"| {lab} | " + " | ".join(_risk(rs, s_)) + " |")
        o.append("")
    halves = sorted({_half(r["day"]) for r in sel[6][1]}, key=lambda x: (x[:4], x[4] != "上"))
    o += [f"**{sel[6][0]}：每半年**", "", "| 打法 | " + " | ".join(halves) + " |", "|---|" + "---|" * len(halves)]
    for s_, lab in VS:
        o.append(f"| {lab} | " + " | ".join(_cell([r for r in sel[6][1] if _half(r["day"]) == h], s_) for h in halves) + " |")
    return "\n".join(o)


def _xcell(rs: list, s: str, k: str) -> str:
    by: dict = {}
    for r in rs:
        x = r.get("x", {}).get(s)
        if x:
            by.setdefault(r["day"], []).append(x[k])
    n = sum(len(v) for v in by.values())
    if n < 10:
        return f"—（{n}）"
    mu, t, n, _ = I.cluster_mean_t(by)
    return f"{mu:+.2%}（{t:.1f}，{n}）"


def _xdiff(rs: list, s: str, k: str, base: str = "close") -> str:
    """同一筆：k 出場 − base 出場，依日期算 t。"""
    by: dict = {}
    for r in rs:
        x = r.get("x", {}).get(s)
        if x:
            by.setdefault(r["day"], []).append(x[k] - x[base])
    if sum(len(v) for v in by.values()) < 10:
        return "—"
    mu, t, _, _ = I.cluster_mean_t(by)
    return f"{mu:+.2%}（t {t:.1f}）"


def exit_report(sel: list) -> str:
    o = ["#### 出場時間比較：12:30、13:00、13:25（現行）、最後一盤", "",
         "同一筆進場，停損照舊（盤中碰到就出），沒被停損的在不同時間出場。最後一盤＝13:30 收盤集合競價（日 K 收盤價）。"
         "每格＝每筆淨（分群 t，筆數）；「和最後一盤的差」＝同一筆這個時間出場減最後一盤出場。", ""]
    pick = [sel[2], sel[6], sel[5], sel[1]]
    for nm, rs in pick:
        early = [r for r in rs if r["day"] < DESIGN_START]
        o += [f"**{nm}**", "", "| 出場 | 二攻 RH＋RN | 二攻：和最後一盤的差 | 二攻 樣本外（2026-09-20 以前） | M 頭 | Z 第一次收回 | 09:05 盲空 |",
              "|---|---|---|---|---|---|---|"]
        for k, lab, _ in EXITS:
            o.append(f"| {lab} | {_xcell(rs, 'second', k)} | {_xdiff(rs, 'second', k) if k != 'close' else '－'} | "
                     f"{_xcell(early, 'second', k)} | {_xcell(rs, 'M', k)} | {_xcell(rs, 'Z', k)} | {_xcell(rs, 'blind', k)} |")
        o.append("")
    nm, rs = sel[2]
    halves = sorted({_half(r["day"]) for r in rs}, key=lambda x: (x[:4], x[4] != "上"))
    o += [f"**{nm}：二攻每半年**", "", "| 出場 | " + " | ".join(halves) + " |", "|---|" + "---|" * len(halves)]
    for k, lab, _ in EXITS:
        o.append(f"| {lab} | " + " | ".join(_xcell([r for r in rs if _half(r["day"]) == h], "second", k) for h in halves) + " |")
    return "\n".join(o)


def _tp_row(rs: list, k: str) -> list[str]:
    """一種停利：筆數、每筆淨（t）、比 13:20 收盤（同一筆配對、依日期算 t）、樣本外、勝率、停利成交、被停損、標準差、
    累積、最大回落（每天把當天出手平均、沒出手算 0）、要穿價 1 檔才成交時的每筆淨。"""
    xs = [(r["day"], r["tp"][k], r["tp"]["t1325"][0]) for r in rs if r.get("tp")]
    if len(xs) < 10:
        return [f"—（{len(xs)}）"] + ["—"] * 10
    by, dif, thr = {}, {}, {}
    for d, x, h in xs:
        by.setdefault(d, []).append(x[0])
        dif.setdefault(d, []).append(x[0] - h)
        thr.setdefault(d, []).append(x[2])
    mu, t, n, _ = I.cluster_mean_t(by)
    dm, dtt, _, _ = I.cluster_mean_t(dif)
    tm, tt, _, _ = I.cluster_mean_t(thr)
    early = {d: v for d, v in by.items() if d < DESIGN_START}
    eo = I.cluster_mean_t(early) if sum(len(v) for v in early.values()) >= 10 else None
    v = [x[1][0] for x in xs]
    sd = (sum((y - mu) ** 2 for y in v) / (len(v) - 1)) ** 0.5
    cum = peak = mdd = 0.0
    for d in sorted({r["day"] for r in rs}):
        cum += sum(by[d]) / len(by[d]) if d in by else 0.0
        peak = max(peak, cum)
        mdd = min(mdd, cum - peak)
    why = [x[1][1] for x in xs]
    return [str(n), f"{mu:+.2%}（{t:.1f}）", "－" if k == "t1325" else f"{dm:+.2%}（t {dtt:.1f}）",
            f"{eo[0]:+.2%}（{eo[1]:.1f}）" if eo else "—", f"{sum(y > 0 for y in v) / len(v):.0%}",
            "－" if k == "t1325" else f"{why.count('target') / len(why):.0%}", f"{why.count('stop') / len(why):.0%}",
            f"{sd:.2%}", f"{cum:+.1%}", f"{mdd:.1%}", "－" if k in ("t1325", "stand", "s2stand") else f"{tm:+.2%}（{tt:.1f}）"]


def _med(v: list) -> str:
    v = sorted(x for x in v if x is not None)
    return f"{v[len(v) // 2]:.1%}" if v else "—"


def tp_report(sel: list) -> str:
    o = ["#### 二攻的停利規則比較（使用者 12/20 要求）", "",
         "同一筆二攻進場（RH＋RN，11:00 前）、同一個停損（盤中碰到就出）；停利條件沒成立就 13:20 那根收盤出場（現行）。"
         "支撐區＝密集區裡整個在進場價以下的區，由近到遠：下個、下下個。"
         "① 二站＝把進場的二攻倒過來：從上面碰進支撐區、收回上緣以上（一站），再碰回上緣以下沒破前低後又收回上緣以上（RH），"
         "或回檔到上緣上方半個寬內沒碰到上緣、再收過一站那根的高（RN），確認那根的下一根開盤回補；收破下緣＝跌破，等下下個。"
         "⑥ 同 ① 的二站，但只看下下個支撐區（下個支撐區不管）。"
         "②～⑤、⑦、⑧ 限價回補：碰到就算成交（價位取最近的檔位）；「穿價 1 檔」＝要再低 1 檔才算成交（保守版）。"
         "同一根同時碰到停損和停利算停損先到。沒有那個支撐區＝照 13:20 出場。", ""]
    for nm, rs in (sel[6], sel[5], sel[2]):
        t = [r["tp"] for r in rs if r.get("tp")]
        if not t:
            continue
        g = [x["_"] for x in t]
        o += [f"**{nm}**（二攻 {len(t)} 筆；有下個支撐區 {sum(x[0] for x in g) / len(g):.0%}、有下下個 {sum(x[1] for x in g) / len(g):.0%}；"
              f"離進場價中位數：下個上緣 {_med([x[2] for x in g])}、下個下緣 {_med([x[3] for x in g])}、下下個上緣 {_med([x[4] for x in g])}、"
              f"下下個下緣 {_med([x[5] for x in g])}）", "",
              "| 停利 | 筆數 | 每筆淨（t） | 比 13:20 收盤（配對 t） | 樣本外（2026-09-20 以前） | 勝率 | 停利成交 | 被停損 | 標準差 | 累積 | 最大回落 | 穿價 1 檔才成交 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for k, lab in TP:
            o.append(f"| {lab} | " + " | ".join(_tp_row(rs, k)) + " |")
        o.append("")
    for nm, rs in (sel[6], sel[2]):
        halves = sorted({_half(r["day"]) for r in rs}, key=lambda x: (x[:4], x[4] != "上"))
        o += [f"**{nm}：每半年（每筆淨）**", "", "| 停利 | " + " | ".join(halves) + " |", "|---|" + "---|" * len(halves)]
        for k, lab in TP:
            o.append(f"| {lab} | " + " | ".join(_tp_row([r for r in rs if _half(r["day"]) == h], k)[1] for h in halves) + " |")
        o.append("")
    return "\n".join(o)


def _ct(by: dict) -> str:
    if sum(len(v) for v in by.values()) < 10:
        return "—"
    mu, t, _, _ = I.cluster_mean_t(by)
    return f"{mu:+.2%}（{t:.1f}）"


def _zv_row(rs: list, k: str) -> list[str]:
    """一種區間畫法：區間有變的股票日、二攻筆數、每筆淨、被停損、每個股票日（沒訊號算 0）、和現行比（同一個股票日配對）、
    樣本外（2026-09-20 以前）每個股票日和配對差、只看有 250 天以上歷史的配對差（長期兩年只在這些日子才不一樣）。"""
    xs = [r for r in rs if r.get("zv")]
    if not xs:
        return ["—"] * 9
    tr, pd, dif, epd, edif, hdif, stops = {}, {}, {}, {}, {}, {}, []
    for r in xs:
        v, v0, d = r["zv"][k], r["zv"]["cur"], r["day"]
        x, x0 = (v[0] if v else 0.0), (v0[0] if v0 else 0.0)
        if v:
            tr.setdefault(d, []).append(v[0])
            stops.append(v[1])
        pd.setdefault(d, []).append(x)
        dif.setdefault(d, []).append(x - x0)
        if d < DESIGN_START:
            epd.setdefault(d, []).append(x)
            edif.setdefault(d, []).append(x - x0)
        if r["hist"] >= ZT.LONG_DAYS:
            hdif.setdefault(d, []).append(x - x0)
    base = k == "cur"
    return [f"{sum(r['zv']['_'][k] for r in xs) / len(xs):.0%}", str(len(stops)), _ct(tr),
            f"{sum(stops) / len(stops):.0%}" if stops else "—", _ct(pd), "－" if base else _ct(dif),
            _ct(epd), "－" if base else _ct(edif), "－" if base else _ct(hdif)]


def zv_report(sel: list) -> str:
    o = ["#### 區間畫法變體（使用者 12/20：8234 上面的區間太少；長期 250 天 vs 兩年、鎖漲停只算一次）", "",
         "同一個股票日、同一個二攻規則（RH＋RN，11:00 前，停損照舊，13:20 那根收盤出場），只換區間。"
         "「每個股票日」＝有訊號算那筆、沒訊號算 0，區間變多變少都能公平比；「和現行比」＝同一個股票日配對相減、依日期算 t。"
         "長期兩年／遠期只在今天以前已有 250 天以上資料的日子才可能不一樣（大多是 2026 年），所以另外列只看那些日子的配對差。"
         "只算一次＝連續一字 K 棒（最高＝最低、前一根已經碰到同一個價）只留第一根再找轉折，20 天、長期都套用。", ""]
    hdr = ("| 區間畫法 | 區間跟現行不同 | 二攻筆數 | 每筆淨（t） | 被停損 | 每個股票日（t） | 和現行比（配對 t） | "
           "樣本外：每個股票日 | 樣本外：和現行比 | 有 250 天歷史：和現行比 |")
    for nm, rs in (sel[6], sel[5], sel[2]):
        xs = [r for r in rs if r.get("zv")]
        if not xs:
            continue
        o += [f"**{nm}**（{len(xs)} 個股票日，有 250 天以上歷史的 {sum(r['hist'] >= ZT.LONG_DAYS for r in xs)} 個）", "",
              hdr, "|---|" + "---|" * 9]
        for k, lab in ZV:
            o.append(f"| {lab} | " + " | ".join(_zv_row(rs, k)) + " |")
        o.append("")
    for nm, rs in (sel[6], sel[2]):
        xs = [r for r in rs if r.get("zv")]
        if not xs:
            continue
        halves = sorted({_half(r["day"]) for r in xs}, key=lambda x: (x[:4], x[4] != "上"))
        o += [f"**{nm}：每半年（每個股票日，沒訊號算 0）**", "", "| 區間畫法 | " + " | ".join(halves) + " |",
              "|---|" + "---|" * len(halves)]
        for k, lab in ZV:
            o.append(f"| {lab} | " + " | ".join(_zv_row([r for r in xs if _half(r["day"]) == h], k)[4] for h in halves) + " |")
        o.append("")
    return "\n".join(o)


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
    # 每半年（使用者 12/21：2026 上半年大多頭、很多股票上方沒有密集區，換成等差格會不會比較好）
    for nm, rs in (sel[6], sel[5]):
        halves = sorted({_half(r["day"]) for r in rs}, key=lambda x: (x[:4], x[4] != "上"))
        hs = {h: [r for r in rs if _half(r["day"]) == h] for h in halves}
        o += [f"**{nm}：每半年（每筆淨（t，筆數））**", "", "| 畫法／打法 | " + " | ".join(halves) + " |",
              "|---|" + "---|" * len(halves),
              "| 股票日 | " + " | ".join(str(len(hs[h])) for h in halves) + " |"]
        for s, slab in (("second", "二攻"), ("M", "M 頭")):
            for g in SETS:
                o.append(f"| {SETNAME[g]}：{slab} | " + " | ".join(_cell(hs[h], s, g) for h in halves) + " |")
            if s == "second":
                o.append("| 有二攻訊號的股票日比例（A／B） | " + " | ".join(
                    f"{sum('second' in r['g']['A'] for r in hs[h]) / max(1, len(hs[h])):.0%}／"
                    f"{sum('second' in r['g']['B'] for r in hs[h]) / max(1, len(hs[h])):.0%}" for h in halves) + " |")
        o.append("| 09:05 盲空（不停損，對照） | " + " | ".join(_cell(hs[h], "blind") for h in halves) + " |")
        o.append("")
    rs = sel[1][1]
    cells = sum(r["ncell"] for r in rs)
    walls = sum(r["nwall"] for r in rs)
    ok = [r for r in rs if r["open_kind"]]
    if cells:
        o.append(f"昨漲 ≥1%：±10% 裡的格子有 {walls / cells:.0%} 是牆、{1 - walls / cells:.0%} 是真空；"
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


def yahoo_zv(pool: str, long_dir: str) -> str:
    """§7.25 試跑：這個環境沒有兩年 5 分 K，用 Yahoo 近 60 天 5 分 K（pool）＋兩年 60 分 K（long_dir）跑區間畫法變體。
    名單＝標籤（量 ≥5,000 張＋週轉前 100）＋品質＋昨漲 ≥3%。"""
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    dl = {f[:-11]: load(os.path.join(pool, f)) for f in os.listdir(pool) if f.endswith("_1d_1y.json")}
    tags = CB.tag_table(dl, {k: v.get("shares") for k, v in names.items()})
    rows = []
    for sym, (ctxs, _) in sorted(Z.load_pool(pool).items()):
        f60 = os.path.join(long_dir, f"{sym}_60m_2y.json")
        if not os.path.exists(f60) or sym not in dl:
            continue
        zm, daily, zm1 = I.daily_zones(ctxs), dl[sym], None
        days60 = ZT.by_day([b for b in load(f60) if 0 <= I.minute_of(b) < I.CONT_END])
        dates60 = [d[0].time(8).date() for d in days60]
        for c in ctxs:
            pr = Z.prev_ret(c) or 0
            if (c.day not in zm or pr < 0.03 or c.day > dates60[-1] or not CB.tagged(tags, sym, daily, c.day)
                    or not T.quality_ok(daily, c.day)):
                continue
            h = [b for b in daily if b.time(8).date() < c.day]
            pc, j = h[-1].close, sum(1 for x in dates60 if x < c.day)
            zs = ZT.merge_zones(zm[c.day]["密集"], ZT.long_zones([b for d in days60[max(0, j - ZT.LONG_DAYS):j] for b in d], pc))
            if zm1 is None:
                zm1 = daily_zones_v(ctxs, True)
            rng = h[-1].high - h[-1].low
            rows.append({"day": c.day, "sym": sym, "prev": pr, "q": True, "hist": j,
                         "clv": (h[-1].close - h[-1].low) / rng if rng else 1.0,
                         "zv": zone_variants(c, zone_sets(zs, zm1.get(c.day, []), days60, j, pc))})
    if not rows:
        return "沒有資料"
    sel = [None, None, ("昨漲 ≥3%", rows), None, None, ("昨漲 ≥3%＋昨天收最高", [r for r in rows if r["clv"] >= 0.95]),
           ("昨漲 ≥9.5%（漲停）", [r for r in rows if r["prev"] >= 0.095])]
    return (f"試跑（Yahoo）：{min(r['day'] for r in rows)}～{max(r['day'] for r in rows)}，{len({r['sym'] for r in rows})} 檔、"
            f"{len(rows)} 個股票日\n\n" + zv_report(sel))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sj", default=f"{ROOT}/data/raw/sj5m")
    ap.add_argument("--daily", default=f"{ROOT}/data/raw/daily5y")
    ap.add_argument("--yahoo", default=f"{ROOT}/data/raw/nightly")
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--universe", help="market_universe.py 的 pit_lists.csv：改用當時的全市場名單（不給＝股票池內排名）")
    ap.add_argument("--universe-key", default="A", choices=["A", "B"])
    ap.add_argument("--yahoo-zv", metavar="LONG_DIR", help="§7.25 試跑：--yahoo 的 60 天 5 分 K＋這個資料夾的兩年 60 分 K")
    ap.add_argument("--out", help="報告寫進這個檔（UTF-8）；不給就印在螢幕上")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    if a.compare:
        print(compare(a.sj, a.yahoo))
        return
    if a.yahoo_zv:
        print(yahoo_zv(a.yahoo, a.yahoo_zv))
        return
    uni = load_universe(a.universe, a.universe_key) if a.universe else None
    rep = report(collect(a.sj, a.daily, dt.date.fromisoformat(a.end), uni))
    if uni is not None:
        rep = rep.replace("\n", f"\n\n選股：每天改用當時的全市場名單 {a.universe_key}（{a.universe}），不是股票池內排名。\n", 1)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(rep + "\n")
        print(f"報告寫好了：{a.out}", file=sys.stderr)
    else:
        print(rep)


if __name__ == "__main__":
    main()

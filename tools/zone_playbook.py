"""使用者的「區間＋5 分 K」打法：把口述的做法寫成規則、回測、比較出場方式。

使用者說明（2026-12-17）的六點，這裡對應成：
  U  選股濾網：昨天成交量 ≥ 5000 張、離 60 日高點跌不到 25%（「非嚴重套牢」的近似；週轉率 Yahoo 沒有股本，算不了）
  B  突破早盤高（放量 5 分 K、5 分 K 的 10/20/30/40 均線多頭）做多；加權當下漲幅當「大盤熱度」濾網
  Z  碰區間反向：從下面碰進區間、收回下緣以下 → 空；從上面碰進來、站回上緣以上 → 多
  M  收盤前偏離區間中心 ≥ 5 tick → 賭收盤往區間中心收（出場用當天收盤價）
  R  早盤衝高回落、盤中或後半盤站回「衝高時路過的區間」、還沒過早盤高 → 提前做多，目標早盤高
  出場：抱到 13:20／收盤價、停利、5 分 K 收破 10 均出場、先出一半＋保本、到 1 個寬度後保本

只用 Python 標準函式庫。區間用 intraday.daily_zones（前 20 天 15 分 K 密集轉折）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import statistics as st
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(__file__))
from intraday import (CONT_END, Costs, DayCtx, build_ctxs, ceil_tick, cluster_mean_t, daily_zones,  # noqa: E402
                      index_seen, minute_of, resample_day, sessions, tick, zones_from_bars)
from market_data import Bar, load  # noqa: E402

TZ = 8
LAST_ENTRY = 210          # 12:30 以後不開新倉（M 除外）
MA_NS = (10, 20, 30, 40)


@dataclass(frozen=True)
class Entry:
    i_sig: int            # 訊號那根（收盤確認），下一根開盤進場
    side: int             # +1 多、−1 空
    stop: float | None
    target: float | None
    setup: str
    width: float = 0.0    # 參考寬度（區間寬或箱寬），給「先出一半」「保本」用
    note: str = ""
    level: float | None = None   # 失效線：收盤回到這條線的另一邊就出場（level 模式）


@dataclass
class PTrade:
    sym: str
    day: dt.date
    setup: str
    side: int
    i_entry: int
    entry: float
    stop: float | None
    target: float | None
    exit: float
    i_exit: int
    reason: str
    t_entry: str
    note: str = ""


# ---------------------------------------------------------------- 共用

def net_ret(entry: float, exit_: float, side: int, costs: Costs = Costs()) -> float:
    """一筆當沖的淨報酬率（相對進場價）。證交稅收賣出那一邊：空單是進場、多單是出場。"""
    fee = costs.commission * costs.discount * (entry + exit_)
    tax = costs.tax * (entry if side < 0 else exit_)
    return ((exit_ - entry) * side - fee - tax) / entry


def ma_table(ctxs: list[DayCtx], ns: tuple[int, ...] = MA_NS) -> dict[dt.date, list[dict[int, float | None]]]:
    """5 分 K 均線（跨日連續，跟看盤軟體一樣）。回傳 {日期: [每根的 {n: 均線}]}。"""
    closes: list[float] = []
    out: dict[dt.date, list[dict[int, float | None]]] = {}
    for c in ctxs:
        rows = []
        for b in c.bars:
            closes.append(b.close)
            rows.append({n: (sum(closes[-n:]) / n if len(closes) >= n else None) for n in ns})
        out[c.day] = rows
    return out


def ma_bull(m: dict[int, float | None], close: float) -> bool:
    """10 > 20 > 30 > 40，而且收在 10 均之上。"""
    v = [m.get(n) for n in MA_NS]
    return None not in v and v[0] > v[1] > v[2] > v[3] and close > v[0]


def universe_ok(ctx: DayCtx, min_lots: float = 5000, max_dd: float = 0.25) -> bool:
    """昨天成交量 ≥ min_lots 張，昨收離前 60 日最高收盤跌不到 max_dd。"""
    h = ctx.hist or []
    if not h:
        return False
    if h[-1].volume / 1000 < min_lots:
        return False
    return h[-1].close >= (1 - max_dd) * max(b.close for b in h[-60:])


def index_chg(ctx: DayCtx, i: int) -> float | None:
    """個股第 i 根收盤時，加權相對昨收的漲跌（不偷看）。"""
    seen = index_seen(ctx, i)
    if not seen or not ctx.index_prev_close:
        return None
    return seen[-1].close / ctx.index_prev_close - 1


def prev_ret(ctx: DayCtx) -> float | None:
    h = ctx.hist or []
    return h[-1].close / h[-2].close - 1 if len(h) >= 2 else None


# ---------------------------------------------------------------- 出場

def run_exit(bars: list[Bar], i_e: int, side: int, stop: float | None, target: float | None,
             mode: str = "hold", ma10: list[float | None] | None = None, width: float = 0.0,
             official_close: float | None = None, level: float | None = None) -> tuple[float, int, str]:
    """在 i_e 那根開盤進場，回傳（平均出場價, 出場那根, 原因）。
    mode：
      hold   停損／停利，最後一根收盤出場
      close  同 hold，但時間出場用當天收盤價（收盤集合競價；official_close 沒給就用最後一根）
      trail  另外：5 分 K 收盤破均線（多單收在下、空單收在上）→ 下一根開盤出場（ma10 傳哪一條就用哪一條）
      level  另外：收盤回到失效線（level）的另一邊 → 下一根開盤出場（例如空單收回區間下緣以上）
      time:M 開盤後第 M 分鐘那根開盤出場（例如 time:120＝11:00）
      half   漲（跌）到 1 個寬度先出一半，剩下的停損移到進場價，最後一根出場
      be     到 1 個寬度以後停損移到進場價，最後一根出場
    同一根同時碰到停損和停利，算停損先到。"""
    entry = bars[i_e].open
    stp = stop
    half_px = None
    lvl = entry + side * width if width > 0 and mode in ("half", "be") else None
    last = len(bars) - 1
    t_out = int(mode.split(":")[1]) if mode.startswith("time:") else None

    def done(px: float, j: int, why: str) -> tuple[float, int, str]:
        return ((half_px + px) / 2 if half_px is not None else px), j, why

    for j in range(i_e, last + 1):
        b = bars[j]
        if t_out is not None and j > i_e and minute_of(b) >= t_out:
            return done(b.open, j, "time")
        adverse = b.low if side > 0 else b.high
        favor = b.high if side > 0 else b.low
        if j > i_e and stp is not None and (b.open - stp) * side <= 0:
            return done(b.open, j, "stop")
        if j > i_e and target is not None and (b.open - target) * side >= 0:
            return done(b.open, j, "target")
        if stp is not None and (adverse - stp) * side <= 0:
            return done(stp, j, "stop")
        if target is not None and (favor - target) * side >= 0:
            return done(target, j, "target")
        if lvl is not None and (favor - lvl) * side >= 0:
            if mode == "half" and half_px is None:
                half_px = lvl
            stp = entry if stp is None else (max(stp, entry) if side > 0 else min(stp, entry))
            lvl = None
        if mode == "trail" and ma10 is not None and j < last and ma10[j] is not None \
                and (b.close - ma10[j]) * side < 0:
            return done(bars[j + 1].open, j + 1, "trail")
        if mode == "level" and level is not None and j < last and (b.close - level) * side < 0:
            return done(bars[j + 1].open, j + 1, "level")
    px = official_close if (mode == "close" and official_close is not None) else bars[last].close
    return done(px, last, "time")


# ---------------------------------------------------------------- 進場（每個函式回傳當天第一個訊號）

def setup_zone(ctx: DayCtx, zones: list, side: int, last_min: int = LAST_ENTRY, first_min: int = 0) -> Entry | None:
    """Z 碰區間反向。空：前一根收在下緣以下、這根最高碰到下緣（到了），還沒收過上緣就收回下緣以下 → 空，
    停損＝max(到了以來最高, 上緣)＋1 tick。多：鏡像（從上面碰進來、還沒收破下緣就站回上緣以上 → 多，
    停損＝min(最低, 下緣)−1 tick）。first_min：開盤後第幾分鐘開始的 K 棒才看（之前的不算「到了」）。"""
    if not zones:
        return None
    d = ctx.bars
    state: dict[int, float] = {}
    for i, b in enumerate(d):
        if minute_of(b) >= last_min:
            return None
        if minute_of(b) < first_min:
            continue
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        for z, zone in enumerate(zones):
            lo, hi = zone[0], zone[1]
            if z not in state:
                arrived = (ref < lo <= b.high) if side < 0 else (ref > hi >= b.low)
                if not arrived:
                    continue
                state[z] = b.high if side < 0 else b.low
            state[z] = max(state[z], b.high) if side < 0 else min(state[z], b.low)
            broke = b.close > hi if side < 0 else b.close < lo
            back = b.close < lo if side < 0 else b.close > hi
            if broke:
                del state[z]          # 穿過去了，這次不做；要重新碰進來才算
            elif back:
                ext = state.pop(z)
                if side < 0:
                    ref_stop = max(ext, hi)
                    stop = ceil_tick(ref_stop + tick(ref_stop) * 0.5)
                else:
                    ref_stop = min(ext, lo)
                    stop = ref_stop - tick(ref_stop)
                return Entry(i, side, stop, None, "Z", hi - lo, f"區間{lo:g}～{hi:g}", lo if side < 0 else hi)
    return None


def setup_breakout(ctx: DayCtx, ma: list[dict], am_end: int = 30, vol_x: float = 2.0,
                   need_ma: bool = True, idx_min: float | None = None,
                   last_min: int = LAST_ENTRY) -> Entry | None:
    """B 突破早盤高做多：早盤高＝開盤後 am_end 分鐘內的最高。之後第一根「收盤站上早盤高」的 5 分 K：
    量 ≥ vol_x×前 20 天同時段均量、（need_ma）均線多頭、（idx_min）加權當下漲幅 ≥ idx_min → 下一根開盤多。
    停損＝突破那根最低−1 tick。只看第一次突破（第一次不符合條件就不做）。"""
    d = ctx.bars
    am = [b for b in d if minute_of(b) < am_end]
    if not am or len(am) == len(d):
        return None
    am_hi = max(b.high for b in am)
    for i in range(len(am), len(d)):
        b = d[i]
        if minute_of(b) >= last_min:
            return None
        if b.close <= am_hi:
            continue
        if d[i - 1].close > am_hi:
            return None
        prof = (ctx.vol_prof or {}).get(minute_of(b))
        if vol_x and (not prof or b.volume < vol_x * prof):
            return None
        if need_ma and not ma_bull(ma[i], b.close):
            return None
        if idx_min is not None:
            ic = index_chg(ctx, i)
            if ic is None or ic < idx_min:
                return None
        return Entry(i, 1, b.low - tick(b.low), None, "B", max(b.high - b.low, tick(b.close)),
                     f"突破早盤高{am_hi:g}")
    return None


def setup_magnet(ctx: DayCtx, zones: list, start: int = 210, end: int = 250, min_ticks: int = 5,
                 reach_w: float = 1.0, stop_w: float | None = None) -> Entry | None:
    """M 收盤往區間中心靠：start～end 分鐘之間，收盤離最近的區間中心 ≥ min_ticks 檔、
    而且在區間裡或離區間邊緣不到 reach_w 個寬度 → 下一根開盤往中心做（出場用 close 模式）。
    stop_w：停損放在進場反方向 stop_w 個寬度（None＝不設）。"""
    if not zones:
        return None
    d = ctx.bars
    for i, b in enumerate(d):
        m = minute_of(b)
        if m < start:
            continue
        if m >= end:
            return None
        lo, hi = min(((z[0], z[1]) for z in zones), key=lambda z: abs(b.close - (z[0] + z[1]) / 2))
        w, mid = hi - lo, (lo + hi) / 2
        dev = b.close - mid
        if abs(dev) < min_ticks * tick(b.close) or abs(dev) > w / 2 + reach_w * w:
            continue
        side = -1 if dev > 0 else 1
        stop = None if stop_w is None else b.close - side * stop_w * w
        return Entry(i, side, stop, None, "M", w, f"區間{lo:g}～{hi:g}中心{mid:g}")
    return None


def setup_reclaim(ctx: DayCtx, zones: list, am_end: int = 60, min_run: float = 0.02, after: int = 90,
                  last_min: int = LAST_ENTRY, target_high: bool = True) -> Entry | None:
    """R 早盤衝高回落、站回路過的區間：早盤高 H＝開盤後 am_end 分鐘內的最高，H ≥ 昨收×(1+min_run)。
    路過的區間＝上緣 < H、下緣 > 早盤高以前的最低。H 之後先有一根收在區間下緣以下（回落），
    after 分鐘以後有一根收回上緣以上、這段最高還沒過 H → 下一根開盤多。
    停損＝回落以來最低−1 tick；目標＝H（target_high）。"""
    d, pc = ctx.bars, ctx.prev_close
    am = [k for k, b in enumerate(d) if minute_of(b) < am_end]
    if not am or not pc or not zones:
        return None
    k_h = max(am, key=lambda k: d[k].high)
    H = d[k_h].high
    if H < pc * (1 + min_run):
        return None
    low_before = min(b.low for b in d[:k_h + 1])
    zs = [(z[0], z[1]) for z in zones if z[1] < H and z[0] > low_before]
    if not zs:
        return None
    fell: dict[tuple, float] = {}
    for i in range(k_h + 1, len(d)):
        b = d[i]
        if minute_of(b) >= last_min or b.high >= H:
            return None
        for lo, hi in zs:
            if (lo, hi) in fell:
                fell[(lo, hi)] = min(fell[(lo, hi)], b.low)
                if minute_of(b) >= after and b.close > hi and d[i - 1].close <= hi:
                    low = fell[(lo, hi)]
                    return Entry(i, 1, low - tick(low), H if target_high else None, "R", hi - lo,
                                 f"站回區間{lo:g}～{hi:g}、早盤高{H:g}")
            elif b.close < lo:
                fell[(lo, hi)] = b.low
    return None


# ---------------------------------------------------------------- 回測

def run_setup(sym: str, ctxs: list[DayCtx], fn, exits: tuple[str, ...] = ("hold",),
              closes: dict[dt.date, float] | None = None, ma_tab: dict | None = None,
              day_filter=None, trail_n: int = 10, **kw) -> dict[str, list[PTrade]]:
    """每天找第一個訊號，同一筆進場用每一種出場方式各算一次。回傳 {出場方式: [PTrade]}。"""
    out: dict[str, list[PTrade]] = {m: [] for m in exits}
    for c in ctxs:
        if day_filter is not None and not day_filter(c):
            continue
        e = fn(c, **kw)
        if e is None or e.i_sig + 1 >= len(c.bars):
            continue
        i_e = e.i_sig + 1
        px = c.bars[i_e].open
        if e.stop is not None and (px - e.stop) * e.side <= 0:
            continue
        if e.target is not None and (px - e.target) * e.side >= 0:
            continue
        ma10 = [r.get(trail_n) for r in ma_tab[c.day]] if ma_tab and c.day in ma_tab else None
        for m in exits:
            ex, i_x, why = run_exit(c.bars, i_e, e.side, e.stop, e.target, m, ma10, e.width,
                                    (closes or {}).get(c.day), e.level)
            out[m].append(PTrade(sym, c.day, e.setup, e.side, i_e, px, e.stop, e.target, ex, i_x, why,
                                 c.bars[i_e].time(TZ).strftime("%H:%M"), e.note))
    return out


def summary(trades: list[PTrade], costs: Costs = Costs()) -> dict:
    if not trades:
        return {"n": 0}
    by: dict = {}
    for t in trades:
        by.setdefault(t.day, []).append(net_ret(t.entry, t.exit, t.side, costs))
    mu, tt, n, g = cluster_mean_t(by)
    allr = [x for v in by.values() for x in v]
    gross = [(t.exit - t.entry) * t.side / t.entry for t in trades]
    return {"n": n, "days": g, "net": mu, "t": tt, "win": sum(x > 0 for x in allr) / n,
            "gross": st.mean(gross), "gross_win": sum(x > 0 for x in gross) / n,
            "stop": sum(t.reason == "stop" for t in trades) / n}


def fmt(s: dict) -> str:
    if not s.get("n"):
        return "0 筆"
    return (f"{s['n']} 筆（{s['days']} 天），扣成本前勝率 {s['gross_win']:.0%}、平均 {s['gross']:+.2%}；"
            f"扣成本勝率 {s['win']:.0%}、淨 {s['net']:+.2%}/筆（分群 t {s['t']:+.1f}），被停損 {s['stop']:.0%}")


# ---------------------------------------------------------------- 明天的名單

def scan_next_day(sym: str, bars5: list[Bar], daily: list[Bar], min_up: float = 0.01, max_w: float = 3.0,
                  lookback: int = 20) -> dict | None:
    """策略一的盤前名單：最後一個完整交易日收漲 ≥ min_up，就用到那天為止的 lookback 天 15 分 K 畫明天的密集區，
    列出收盤價上方 max_w 個寬度以內的密集區（明天要「從下面碰進來」才會有訊號），附停損價（上緣＋1 檔）。"""
    days = sessions(bars5)
    full = [d for d, v in days.items() if minute_of(v[-1]) >= CONT_END - 10]
    if len(full) < lookback:
        return None
    last = full[-1]
    dmap = {b.time(TZ).date(): b for b in daily}
    prev = [d for d in sorted(dmap) if d < last]
    if last not in dmap or not prev:
        return None
    close, pclose = dmap[last].close, dmap[prev[-1]].close
    chg = close / pclose - 1
    if chg < min_up:
        return None
    past = [b for d in full[-lookback:] for b in resample_day(days[d], 15)]
    z = zones_from_bars(past)
    if not z:
        return None
    width = past[-1].close * 0.017
    above = []
    for lo, hi, n in sorted(z["密集"]):
        if hi > close and lo - close <= max_w * width:
            stop = ceil_tick(hi + tick(hi) * 0.5)
            above.append({"lo": lo, "hi": hi, "n": n, "stop": stop, "dist": max(lo - close, 0) / close,
                          "risk": (stop - lo) / lo, "inside": lo <= close})
    d = dmap[last]
    rng = d.high - d.low
    return {"sym": sym, "day": last, "close": close, "chg": chg, "vol_lots": d.volume / 1000,
            "clv": (d.close - d.low) / rng if rng > 0 else 1.0,   # 收在當天高低的位置（1＝收最高；一字漲停算 1）
            "flat": d.high <= max(d.open, d.close) * (1 + 1e-9),   # 沒有上影線（收在當天最高或開在最高）
            "zones": above, "width": width}


# ---------------------------------------------------------------- 資料

def load_pool(pool_dir: str, index5: str | None = None, index_daily: str | None = None,
              extra: list[tuple[str, str, str]] | None = None) -> dict[str, tuple[list[DayCtx], dict]]:
    """{代號: (ctxs, {日期: 收盤價})}。pool_dir 裡 <代號>_5m_60d.json 配 <代號>_1d_1y.json；extra＝[(代號, 5分K, 日K)]。"""
    idx = load(index5) if index5 else None
    idd = load(index_daily) if index_daily else None
    pairs = list(extra or [])
    for f in sorted(os.listdir(pool_dir)):
        if f.endswith("_5m_60d.json"):
            sym = f[:-len("_5m_60d.json")]
            dp = os.path.join(pool_dir, f"{sym}_1d_1y.json")
            if os.path.exists(dp) and sym not in {p[0] for p in pairs}:
                pairs.append((sym, os.path.join(pool_dir, f), dp))
    out = {}
    for sym, p5, pd in pairs:
        daily = load(pd)
        ctxs = build_ctxs(load(p5), daily, idx, index_daily=idd, min_last=CONT_END - 10)
        out[sym] = (ctxs, {b.time(TZ).date(): b.close for b in daily})
    return out


def _scan(args: argparse.Namespace) -> None:
    rows = []
    for f in sorted(os.listdir(args.pool)):
        if not f.endswith("_5m_60d.json"):
            continue
        sym = f[:-len("_5m_60d.json")]
        bars = {b.ts: b for b in load(os.path.join(args.pool, f))}
        new5 = os.path.join(args.scan, f"{sym}_5m_5d.json")
        if os.path.exists(new5):
            bars.update({b.ts: b for b in load(new5)})
        daily = {b.ts: b for b in load(os.path.join(args.pool, f"{sym}_1d_1y.json"))}
        new1 = os.path.join(args.scan, f"{sym}_1d_5d.json")
        if os.path.exists(new1):
            daily.update({b.ts: b for b in load(new1)})
        r = scan_next_day(sym, [bars[k] for k in sorted(bars)], [daily[k] for k in sorted(daily)])
        if r:
            rows.append(r)
    for sym, m5, d1 in args.extra:          # --extra 代號 5分K[,5分K…] 日K[,日K…]
        bars = {b.ts: b for p in m5.split(",") for b in load(p)}
        daily = {b.ts: b for p in d1.split(",") for b in load(p)}
        r = scan_next_day(sym, [bars[k] for k in sorted(bars)], [daily[k] for k in sorted(daily)])
        if r:
            rows.append(r)
    if not rows:
        print("沒有符合「收漲 1% 以上」的股票")
        return
    print(f"資料日 {rows[0]['day']}，收漲 ≥ 1%：{len(rows)} 檔（下一個交易日的候選）")
    for r in sorted(rows, key=lambda r: -r["chg"]):
        zs = "；".join(f"{z['lo']:.1f}～{z['hi']:.1f}（{z['n']} 個轉折，停損 {z['stop']:g}，"
                       f"{'收盤在區間裡' if z['inside'] else '離下緣 +' + format(z['dist'], '.1%')}）"
                       for z in r["zones"]) or "上方 3 個寬度內沒有密集區"
        print(f"  {r['sym']:8s} 收 {r['close']:g}（{r['chg']:+.1%}，{r['vol_lots']:,.0f} 張）｜{zs}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="使用者的區間＋5 分 K 打法回測（54 檔）")
    ap.add_argument("--pool", required=True, help="資料夾：<代號>_5m_60d.json 配 <代號>_1d_1y.json")
    ap.add_argument("--index", default=None, help="加權 5 分 K")
    ap.add_argument("--index-daily", default=None, help="加權日 K")
    ap.add_argument("--extra", nargs=3, action="append", default=[], metavar=("SYM", "M5", "D1"),
                    help="另外加一檔；--scan 時 M5、D1 可以用逗號接好幾個檔")
    ap.add_argument("--universe", action="store_true", help="套用選股濾網 U")
    ap.add_argument("--scan", default=None, help="資料夾：<代號>_5m_5d.json＋<代號>_1d_5d.json（最新的完整一天）→ 列出明天的名單")
    args = ap.parse_args(argv)
    if args.scan:
        _scan(args)
        return
    pool = load_pool(args.pool, args.index, args.index_daily, [tuple(x) for x in args.extra])
    exits = ("hold", "close", "trail", "half", "be")
    up1 = lambda c: (prev_ret(c) or 0) >= 0.01  # noqa: E731
    uf = universe_ok if args.universe else None
    plans = [
        ("Z 空：碰區間收回下緣", lambda c, zm: setup_zone(c, zm.get(c.day, {}).get("密集", []), -1), None),
        ("Z 空：同上，只做昨天漲 1% 以上", lambda c, zm: setup_zone(c, zm.get(c.day, {}).get("密集", []), -1), up1),
        ("Z 多：碰區間站回上緣", lambda c, zm: setup_zone(c, zm.get(c.day, {}).get("密集", []), 1), None),
        ("R 多：站回路過的區間、目標早盤高", lambda c, zm: setup_reclaim(c, zm.get(c.day, {}).get("密集", [])), None),
        ("M 收盤往區間中心（出場＝收盤價）", lambda c, zm: setup_magnet(c, zm.get(c.day, {}).get("密集", [])), None),
    ]
    for name, fn, flt in plans:
        res: dict[str, list[PTrade]] = {m: [] for m in exits}
        for sym, (cs, closes) in pool.items():
            zm = daily_zones(cs)
            mt = ma_table(cs)
            df = (lambda c, flt=flt: (flt is None or flt(c)) and (uf is None or uf(c)))
            r = run_setup(sym, cs, lambda c, zm=zm: fn(c, zm), exits, closes, mt, df)
            for m in exits:
                res[m] += r[m]
        print(name)
        for m in exits:
            print(f"  出場 {m:5s}：{fmt(summary(res[m]))}")
    for idx_min in (None, 0.005, 0.01):
        res = []
        for sym, (cs, closes) in pool.items():
            mt = ma_table(cs)
            res += run_setup(sym, cs, lambda c, mt=mt: setup_breakout(c, mt[c.day], idx_min=idx_min), ("hold",),
                             closes, mt, uf)["hold"]
        lab = "不看大盤" if idx_min is None else f"加權當下 ≥ +{idx_min:.1%}"
        print(f"B 多：突破早盤高＋放量＋均線多頭（{lab}）：{fmt(summary(res))}")


if __name__ == "__main__":
    main()

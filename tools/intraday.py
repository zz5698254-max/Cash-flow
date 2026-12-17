"""日內（當沖）分析：日內統計、做空訊號回測、等差格線檢定。

只用標準函式庫。K 線用 market_data.load() 讀 Yahoo JSON。5 分 K、1 分 K 都可以：
規則一律用「開盤後第幾分鐘」寫，跟 K 線週期無關。

    # 日內統計（振幅、最高／最低點出現的時間、跳空之後的走勢）
    python3 tools/intraday.py stats data/raw/2026-12-17/2395.TW_5m_60d.json --daily data/raw/2026-12-17/2395.TW_1d_1y.json
    # 等差格線檢定（轉折點離格線多遠、碰線之後擋住幾成，都跟整組平移比）
    python3 tools/intraday.py grid data/raw/2026-12-17/2395.TW_5m_60d.json --step 12 --offset 694
    # 做空訊號回測（含當沖成本）
    python3 tools/intraday.py short data/raw/2026-12-17/2395.TW_5m_60d.json --daily data/raw/2026-12-17/2395.TW_1d_1y.json \
        --index data/raw/2026-12-17/^TWII_5m_60d.json --step 12 --offset 694

台股（2026-12）：09:00～13:25 連續撮合，13:25～13:30 收盤集合競價。Yahoo 的日內 K 不含收盤集合競價
（日 K 的收盤才是競價價），所以「收盤出場」用 13:25 以前最後一根的收盤價。

回測的成交規則（保守）：
- 訊號在 K 棒收盤時確認，**下一根開盤**成交（不偷看）。
- 停損是觸價單：K 棒最高碰到停損價就出場；開盤就跳過停損，用開盤價。
- 停利是限價單：K 棒最低碰到停利價就出場；開盤就跳過停利，用開盤價。
- 同一根 K 同時碰到停損和停利，**當成先停損**。
- 進場時價格已經在停損外（或已經過了停利）就不做。
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import os
import statistics as st
import sys
from dataclasses import dataclass
from typing import Callable

sys.path.insert(0, os.path.dirname(__file__))
from market_data import Bar, load  # noqa: E402

TZ = 8
OPEN_MIN = 9 * 60              # 09:00
CONT_END = 13 * 60 + 25 - OPEN_MIN  # 13:25 連續撮合結束＝開盤後第 265 分鐘


# ---------------------------------------------------------------- 基本工具

def minute_of(b: Bar, tz: int = TZ) -> int:
    """開盤（09:00）後第幾分鐘開始的 K 棒。"""
    t = b.time(tz)
    return t.hour * 60 + t.minute - OPEN_MIN


def sessions(bars: list[Bar], tz: int = TZ, end_min: int = CONT_END) -> dict[dt.date, list[Bar]]:
    """依台北日期分組，只留連續撮合時段（09:00 起、13:25 以前開始的 K 棒）。"""
    out: dict[dt.date, list[Bar]] = {}
    for b in bars:
        m = minute_of(b, tz)
        if 0 <= m < end_min:
            out.setdefault(b.time(tz).date(), []).append(b)
    return {d: sorted(v, key=lambda x: x.ts) for d, v in sorted(out.items())}


def bar_minutes(day: list[Bar]) -> int:
    """K 棒週期（分鐘）：相鄰 K 棒時間差的最小值（1 分 K 偶爾缺幾根，用最小值不會被拉大）。"""
    diffs = [(day[i + 1].ts - day[i].ts) // 60 for i in range(len(day) - 1)]
    diffs = [d for d in diffs if d > 0]
    return min(diffs) if diffs else 5


def tick(price: float) -> float:
    """台股升降單位（2026 現行）。"""
    if price < 10:
        return 0.01
    if price < 50:
        return 0.05
    if price < 100:
        return 0.1
    if price < 500:
        return 0.5
    if price < 1000:
        return 1.0
    return 5.0


def ceil_tick(x: float) -> float:
    """往上取到合法價位（停損價用）。"""
    t = tick(x)
    return round(math.ceil(x / t - 1e-9) * t, 6)


def vwap(day: list[Bar]) -> list[float]:
    """當日累計成交量加權均價（典型價＝(高+低+收)/3）。前面都沒有量時用典型價平均。"""
    out, pv, vv, tps = [], 0.0, 0.0, 0.0
    for k, b in enumerate(day):
        tp = (b.high + b.low + b.close) / 3
        pv += tp * b.volume
        vv += b.volume
        tps += tp
        out.append(pv / vv if vv > 0 else tps / (k + 1))
    return out


@dataclass(frozen=True)
class Costs:
    """當沖成本。手續費兩邊都收（乘折數），證交稅只收賣出那一邊（當沖 0.15%）。"""
    commission: float = 0.001425
    discount: float = 1.0
    tax: float = 0.0015
    slip_ticks: float = 0.0

    def short_net(self, entry: float, exit_: float) -> float:
        """放空一股的淨損益（價格單位）。"""
        fee = self.commission * self.discount * (entry + exit_)
        slip = self.slip_ticks * (tick(entry) + tick(exit_))
        return entry - exit_ - fee - self.tax * entry - slip


# ---------------------------------------------------------------- 回測

@dataclass
class DayCtx:
    day: dt.date
    bars: list[Bar]
    prev_close: float | None = None
    prev_high: float | None = None
    prev_low: float | None = None
    index_bars: list[Bar] | None = None
    hist: list[Bar] | None = None     # 這天以前的日 K（舊到新），趨勢濾網用

    @property
    def bar_min(self) -> int:
        return bar_minutes(self.bars)


@dataclass(frozen=True)
class Signal:
    i_sig: int            # 訊號那根（收盤確認）
    stop: float
    target: float | None
    note: str = ""


@dataclass
class Trade:
    day: dt.date
    name: str
    i_sig: int
    i_entry: int
    entry: float
    stop: float
    target: float | None
    exit: float
    i_exit: int
    reason: str
    note: str = ""
    t_entry: str = ""
    t_exit: str = ""

    @property
    def points(self) -> float:
        return self.entry - self.exit


def simulate_short(day: list[Bar], i_entry: int, stop: float, target: float | None = None,
                   i_last: int | None = None) -> tuple[float, int, str]:
    """在 i_entry 那根開盤放空，逐根檢查停損／停利，最後一根收盤出場。回傳（出場價, 出場那根, 原因）。"""
    i_last = len(day) - 1 if i_last is None else i_last
    for j in range(i_entry, i_last + 1):
        b = day[j]
        if j > i_entry:
            if b.open >= stop:
                return b.open, j, "stop"
            if target is not None and b.open <= target:
                return b.open, j, "target"
        if b.high >= stop:
            return stop, j, "stop"
        if target is not None and b.low <= target:
            return target, j, "target"
    return day[i_last].close, i_last, "time"


SignalFn = Callable[..., "Signal | None"]


def run_signal(ctxs: list[DayCtx], fn: SignalFn, name: str, sequential: bool = False,
               max_per_day: int = 1, use_target: bool = True, **kw) -> list[Trade]:
    """每天跑一次訊號；sequential=True 時，出場之後從下一根繼續找（同一時間只有一筆）。"""
    trades: list[Trade] = []
    for ctx in ctxs:
        start, n = 0, 0
        while n < max_per_day:
            sig = fn(ctx, start_i=start, **kw)
            if sig is None:
                break
            i_e = sig.i_sig + 1
            if i_e >= len(ctx.bars):
                break
            entry = ctx.bars[i_e].open
            tgt = sig.target if use_target else None
            if entry >= sig.stop or (tgt is not None and entry <= tgt):
                if not sequential:
                    break
                start = i_e
                continue
            ex, i_x, why = simulate_short(ctx.bars, i_e, sig.stop, tgt)
            trades.append(Trade(ctx.day, name, sig.i_sig, i_e, entry, sig.stop, tgt, ex, i_x, why, sig.note,
                                ctx.bars[i_e].time(TZ).strftime("%H:%M"), ctx.bars[i_x].time(TZ).strftime("%H:%M")))
            n += 1
            if not sequential:
                break
            start = i_x + 1
    return trades


def summarize(trades: list[Trade], costs: Costs) -> dict:
    """筆數、勝率、平均點數、淨損益（扣成本，% 和點數）、獲利因子、最大連虧、t 值。"""
    if not trades:
        return {"n": 0}
    pts = [t.points for t in trades]
    net = [costs.short_net(t.entry, t.exit) for t in trades]
    pct = [n / t.entry for n, t in zip(net, trades)]
    wins = [x for x in net if x > 0]
    loss = [-x for x in net if x <= 0]
    streak = best = 0
    for x in net:
        streak = streak + 1 if x <= 0 else 0
        best = max(best, streak)
    cum = peak = mdd = 0.0
    for x in net:
        cum += x
        peak = max(peak, cum)
        mdd = max(mdd, peak - cum)
    sd = st.stdev(net) if len(net) > 1 else 0.0
    reasons: dict[str, int] = {}
    for t in trades:
        reasons[t.reason] = reasons.get(t.reason, 0) + 1
    return {
        "n": len(trades),
        "win": len(wins) / len(net),
        "avg_pts": st.mean(pts),
        "med_pts": st.median(pts),
        "avg_net": st.mean(net),
        "avg_net_pct": st.mean(pct),
        "sum_net": sum(net),
        "pf": (sum(wins) / sum(loss)) if loss and sum(loss) > 0 else math.inf,
        "max_losing_streak": best,
        "max_dd": mdd,
        "t": (st.mean(net) / (sd / math.sqrt(len(net)))) if sd > 0 else 0.0,
        "reasons": reasons,
    }


# ---------------------------------------------------------------- 做空訊號（規則事先寫死）

def sig_orb(ctx: DayCtx, start_i: int = 0, or_min: int = 15, last_min: int = 150,
            stop_mode: str = "high") -> Signal | None:
    """S1 開盤區間跌破：開盤前 or_min 分鐘的高低點；之後第一根收盤跌破區間低點 → 放空。
    停損：區間高點＋1 tick（stop_mode="mid" 用區間中間）。"""
    day = ctx.bars
    rng = [b for b in day if minute_of(b) < or_min]
    if not rng:
        return None
    hi, lo = max(b.high for b in rng), min(b.low for b in rng)
    for i, b in enumerate(day):
        m = minute_of(b)
        if i < start_i or m < or_min:
            continue
        if m >= last_min:
            break
        if b.close < lo:
            ref = hi if stop_mode == "high" else (hi + lo) / 2
            return Signal(i, ceil_tick(ref + tick(ref) * 0.5), None, f"開盤{or_min}分 高{hi:g} 低{lo:g}")
    return None


def grid_offset(ctx: DayCtx, offset: float | Callable[[DayCtx], float]) -> float:
    return offset(ctx) if callable(offset) else offset


def sig_grid_reject(ctx: DayCtx, step: float, offset: float | Callable[[DayCtx], float], start_i: int = 0,
                    arrive: float = 0.2, fail: float = 0.8, last_min: int = 210) -> Signal | None:
    """S2 格線壓回：從下面上來碰到格線 L（最高 ≥ L−arrive·s）、沒有失效（最高沒到 L+fail·s），
    收盤又回到 L−arrive·s 以下 → 放空。停損 L+fail·s（取到合法價位）；停利 L−s（下一條線）。"""
    day = ctx.bars
    base = grid_offset(ctx, offset)
    armed: dict[float, bool] = {}
    prev_close: float | None = None
    for i, b in enumerate(day):
        if i < start_i:
            prev_close = b.close
            continue
        if minute_of(b) > last_min:
            break
        ref = prev_close if prev_close is not None else b.open
        # 這根從下面碰到的線：L−a·s 在 (ref, high] 之間
        k0 = math.floor((ref + arrive * step - base) / step) + 1
        k1 = math.floor((b.high + arrive * step - base) / step)
        for k in range(k0, k1 + 1):
            armed[round(base + k * step, 6)] = True
        for L in list(armed):
            if b.high >= L + fail * step:
                del armed[L]
        hits = [L for L in armed if b.close < L - arrive * step]
        if hits:
            L = max(hits)
            return Signal(i, ceil_tick(L + fail * step), round(L - step, 6), f"線{L:g}")
        prev_close = b.close
    return None


def sig_vwap_reject(ctx: DayCtx, start_i: int = 0, first_min: int = 30, last_min: int = 210,
                    below_min: int = 15) -> Signal | None:
    """S3 均價線壓回：連續 below_min 分鐘收在當日均價（VWAP）下面，這根最高碰到均價、收盤又在均價下 → 放空。
    停損：這根最高和均價取高者＋1 tick。"""
    day = ctx.bars
    vw = vwap(day)
    n = max(1, below_min // ctx.bar_min)
    for i in range(max(start_i, n), len(day)):
        m = minute_of(day[i])
        if m < first_min:
            continue
        if m > last_min:
            break
        if all(day[j].close < vw[j] for j in range(i - n, i)):
            b = day[i]
            if b.high >= vw[i - 1] and b.close < vw[i]:
                ref = max(b.high, vw[i])
                return Signal(i, ceil_tick(ref + tick(ref) * 0.5), None, f"均價{vw[i]:.1f}")
    return None


def sig_gap_fade(ctx: DayCtx, start_i: int = 0, gap: float = 0.01) -> Signal | None:
    """S4 跳空上漲收黑：開盤比昨收高 gap 以上，開盤 5 分鐘收黑 → 放空。停損：開盤 5 分鐘最高＋1 tick。"""
    if start_i > 0 or ctx.prev_close is None:
        return None
    day = ctx.bars
    if day[0].open < ctx.prev_close * (1 + gap):
        return None
    first = [b for b in day if minute_of(b) < 5]
    o, c, h = first[0].open, first[-1].close, max(b.high for b in first)
    if c < o:
        return Signal(len(first) - 1, ceil_tick(h + tick(h) * 0.5), None,
                      f"跳空{day[0].open / ctx.prev_close - 1:+.2%}")
    return None


def sig_pdh_fail(ctx: DayCtx, start_i: int = 0, last_min: int = 210) -> Signal | None:
    """S5 過昨高又跌回：盤中漲過昨天最高，之後收盤回到昨高下面 → 放空。停損：過昨高之後的最高＋1 tick。"""
    if ctx.prev_high is None:
        return None
    day = ctx.bars
    crossed, hi = False, -math.inf
    for i, b in enumerate(day):
        if i < start_i:
            continue
        if minute_of(b) > last_min:
            break
        if b.high > ctx.prev_high:
            crossed = True
        if crossed:
            hi = max(hi, b.high)
            if b.close < ctx.prev_high:
                return Signal(i, ceil_tick(hi + tick(hi) * 0.5), None, f"昨高{ctx.prev_high:g}")
    return None


def sig_rel_weak(ctx: DayCtx, start_i: int = 0, at_end: int = 60, edge: float = -0.005) -> Signal | None:
    """S6 比大盤弱：10:00（開盤後 at_end 分鐘）時，個股開盤以來的漲跌比加權少 0.5% 以上、而且在均價下 → 放空。
    停損：當天到目前的最高＋1 tick。加權用同一個時間點以前最後一根的收盤。"""
    if start_i > 0 or not ctx.index_bars:
        return None
    day, bm = ctx.bars, ctx.bar_min
    idx = [i for i, b in enumerate(day) if minute_of(b) + bm <= at_end]
    if not idx:
        return None
    i = idx[-1]
    ib = ctx.index_bars
    ibm = bar_minutes(ib)
    ix = [b for b in ib if minute_of(b) + ibm <= at_end]
    if not ix:
        return None
    vw = vwap(day)
    r_s = day[i].close / day[0].open - 1
    r_i = ix[-1].close / ib[0].open - 1
    if r_s - r_i <= edge and day[i].close < vw[i]:
        hi = max(b.high for b in day[:i + 1])
        return Signal(i, ceil_tick(hi + tick(hi) * 0.5), None, f"比加權{r_s - r_i:+.2%}")
    return None


def sig_open_short(ctx: DayCtx, start_i: int = 0, at_min: int = 5) -> Signal | None:
    """B0（當訊號用）：開盤後 at_min 分鐘那根開盤無條件放空，不設停損，收盤回補。"""
    if start_i > 0:
        return None
    i = next((k for k, b in enumerate(ctx.bars) if minute_of(b) >= at_min), None)
    return None if i is None or i == 0 else Signal(i - 1, math.inf, None, f"開盤後{at_min}分")


def sig_first_red(ctx: DayCtx, start_i: int = 0) -> Signal | None:
    """T1（探索）：開盤 5 分鐘收黑 → 09:05 放空。停損：開盤 5 分鐘最高＋1 tick。"""
    if start_i > 0:
        return None
    first = [b for b in ctx.bars if minute_of(b) < 5]
    o, c, h = first[0].open, first[-1].close, max(b.high for b in first)
    return Signal(len(first) - 1, ceil_tick(h + tick(h) * 0.5), None, "開盤5分收黑") if c < o else None


def sig_or_mid(ctx: DayCtx, start_i: int = 0, or_min: int = 15) -> Signal | None:
    """T2（探索）：09:15 收在開盤 15 分鐘區間的中線下 → 09:15 放空。停損：區間最高＋1 tick。"""
    if start_i > 0:
        return None
    rng = [b for b in ctx.bars if minute_of(b) < or_min]
    hi, lo = max(b.high for b in rng), min(b.low for b in rng)
    if rng[-1].close < (hi + lo) / 2:
        return Signal(len(rng) - 1, ceil_tick(hi + tick(hi) * 0.5), None, f"中線{(hi + lo) / 2:g}")
    return None


def baseline_open_short(ctxs: list[DayCtx], at_min: int = 5) -> list[float]:
    """B0：每天 09:05 開盤放空、收盤（13:25 前最後一根）回補的點數。"""
    out = []
    for c in ctxs:
        i = next((k for k, b in enumerate(c.bars) if minute_of(b) >= at_min), None)
        if i is not None:
            out.append(c.bars[i].open - c.bars[-1].close)
    return out


def baseline_random_short(ctxs: list[DayCtx], first_min: int = 15, last_min: int = 210) -> list[float]:
    """B1：每天在 first_min～last_min 之間每一根開盤都放空一次、收盤回補，取當天平均（＝隨便挑時間放空的期望）。"""
    out = []
    for c in ctxs:
        xs = [b.open - c.bars[-1].close for b in c.bars if first_min <= minute_of(b) <= last_min]
        if xs:
            out.append(st.mean(xs))
    return out


# ---------------------------------------------------------------- 等差格線檢定

def dist_to_grid(x: float, step: float, offset: float) -> float:
    r = (x - offset) % step
    return min(r, step - r)


def day_pivots(day: list[Bar], k: int = 3) -> list[tuple[int, float, str]]:
    """當日波段高低點：左右各 k 根內的最高／最低（不跨日）。回傳（第幾根, 價格, 'H'/'L'）。"""
    out = []
    for i in range(k, len(day) - k):
        win = day[i - k:i + k + 1]
        if day[i].high == max(b.high for b in win):
            out.append((i, day[i].high, "H"))
        if day[i].low == min(b.low for b in win):
            out.append((i, day[i].low, "L"))
    return out


def pivot_scan(ctxs: list[DayCtx], step: float, k: int = 3, kinds: str = "HL",
               offsets: list[float] | None = None) -> list[tuple[float, float]]:
    """每個位移的「轉折點到最近格線的平均距離」，由小到大。均勻分布的期望值是 step/4。"""
    piv = [p for c in ctxs for _, p, t in day_pivots(c.bars, k) if t in kinds]
    if not piv:
        return []
    offs = offsets if offsets is not None else [o for o in range(int(step))]
    return sorted((st.mean(dist_to_grid(p, step, o) for p in piv), o) for o in offs)


def touch_stats(ctxs: list[DayCtx], step: float, offset: float | Callable[[DayCtx], float],
                side: str = "below", arrive: float = 0.2, fail: float = 0.8, hold: float = 1.0) -> dict:
    """每天每條線第一次「到了」之後，先回頭 hold·s（擋住）還是先超過 fail·s（失效）。
    side="below"：從下面漲上來（壓力）；"above"：從上面跌下來（支撐）。同一根兩個都碰到＝不確定。"""
    res = {"hold": 0, "break": 0, "both": 0, "none": 0}
    for c in ctxs:
        base = grid_offset(c, offset)
        day = c.bars
        done: set[float] = set()
        for i, b in enumerate(day):
            ref = day[i - 1].close if i else b.open
            if side == "below":
                k0 = math.floor((ref + arrive * step - base) / step) + 1
                k1 = math.floor((b.high + arrive * step - base) / step)
            else:
                k0 = math.ceil((b.low - arrive * step - base) / step)
                k1 = math.ceil((ref - arrive * step - base) / step) - 1
            for k in range(k0, k1 + 1):
                L = round(base + k * step, 6)
                if L in done:
                    continue
                done.add(L)
                res[_touch_outcome(day, i, L, step, side, fail, hold)] += 1
    n = res["hold"] + res["break"]
    res["hold_rate"] = res["hold"] / n if n else float("nan")
    return res


def _touch_outcome(day: list[Bar], i: int, L: float, step: float, side: str, fail: float, hold: float) -> str:
    up_fail, dn_hold = L + fail * step, L - hold * step
    if side == "above":
        up_fail, dn_hold = L + hold * step, L - fail * step   # 支撐：往上 hold·s 是擋住、往下 fail·s 是失效
    for j in range(i, len(day)):
        b = day[j]
        hit_up, hit_dn = b.high >= up_fail, b.low <= dn_hold
        if j == i:
            # 「到了」那根：價格是從另一邊過來的，那一邊的極值發生在「到了」之前，不能算擋住
            if side == "below":
                hit_dn = False
            else:
                hit_up = False
        if hit_up and hit_dn:
            return "both"
        if side == "below":
            if hit_up:
                return "break"
            if hit_dn:
                return "hold"
        else:
            if hit_dn:
                return "break"
            if hit_up:
                return "hold"
    return "none"


# ---------------------------------------------------------------- 日內統計

def day_stats(ctxs: list[DayCtx]) -> list[dict]:
    rows = []
    for c in ctxs:
        d = c.bars
        hi = max(b.high for b in d)
        lo = min(b.low for b in d)
        i_hi = next(i for i, b in enumerate(d) if b.high == hi)
        i_lo = next(i for i, b in enumerate(d) if b.low == lo)
        rows.append({
            "day": c.day, "open": d[0].open, "high": hi, "low": lo, "close": d[-1].close,
            "range": hi - lo, "range_pct": (hi - lo) / d[0].open,
            "t_high": minute_of(d[i_hi]), "t_low": minute_of(d[i_lo]),
            "gap": (d[0].open / c.prev_close - 1) if c.prev_close else None,
            "oc": d[-1].close - d[0].open,
        })
    return rows


# ---------------------------------------------------------------- 組裝

def build_ctxs(bars: list[Bar], daily: list[Bar] | None = None, index: list[Bar] | None = None,
               skip_locked: bool = True, min_last: int = CONT_END - 10, tz: int = TZ) -> list[DayCtx]:
    """把 K 棒分成每天一段，接上昨收／昨高／昨低（日 K）和同一天的加權。
    跳過：一整天沒有振幅（一字漲跌停）、最後一根在 13:15 以前開始（盤中還沒收；1 分 K 偶爾缺幾分鐘不影響）。"""
    days = sessions(bars, tz)
    dmap = {b.time(tz).date(): b for b in (daily or [])}
    dlist = sorted(dmap)
    imap = sessions(index, tz) if index else {}
    out = []
    for d, v in days.items():
        if minute_of(v[-1], tz) < min_last:
            continue
        if skip_locked and max(b.high for b in v) == min(b.low for b in v):
            continue
        prev = [x for x in dlist if x < d]
        p = dmap[prev[-1]] if prev else None
        out.append(DayCtx(d, v, p.close if p else None, p.high if p else None, p.low if p else None, imap.get(d),
                          [dmap[x] for x in prev[-60:]]))
    return out


# ---------------------------------------------------------------- 趨勢濾網（用前一天以前的日 K，不偷看）

def _ma(hist: list[Bar], n: int) -> float | None:
    return st.mean(b.close for b in hist[-n:]) if hist and len(hist) >= n else None


TREND_FILTERS: dict[str, Callable[[DayCtx], bool | None]] = {
    "F1 昨收<5日均": lambda c: None if _ma(c.hist, 5) is None else c.hist[-1].close < _ma(c.hist, 5),
    "F2 昨收<10日均": lambda c: None if _ma(c.hist, 10) is None else c.hist[-1].close < _ma(c.hist, 10),
    "F3 5日均<20日均": lambda c: None if _ma(c.hist, 20) is None else _ma(c.hist, 5) < _ma(c.hist, 20),
    "F4 昨天收黑": lambda c: None if not c.hist else c.hist[-1].close < c.hist[-1].open,
    "F5 昨收<前天收": lambda c: None if not c.hist or len(c.hist) < 2 else c.hist[-1].close < c.hist[-2].close,
}


def filter_days(ctxs: list[DayCtx], name: str, keep: bool = True) -> list[DayCtx]:
    """留下濾網成立（keep=True）或不成立（keep=False）的日子；資料不夠算的那天不留。"""
    f = TREND_FILTERS[name]
    return [c for c in ctxs if f(c) is not None and f(c) == keep]


SIGNALS: dict[str, tuple[SignalFn, dict]] = {
    "S1 開盤15分跌破（停損區間高）": (sig_orb, {}),
    "S1b 開盤15分跌破（停損區間中）": (sig_orb, {"stop_mode": "mid"}),
    "S3 均價線壓回": (sig_vwap_reject, {}),
    "S4 跳空1%以上開盤收黑": (sig_gap_fade, {}),
    "S5 過昨高又跌回": (sig_pdh_fail, {}),
    "S6 10點比加權弱0.5%且在均價下": (sig_rel_weak, {}),
    "B0 每天09:05無條件空（對照）": (sig_open_short, {}),
    "T1 開盤5分收黑→09:05空（探索）": (sig_first_red, {}),
    "T2 09:15在開盤15分中線下→空（探索）": (sig_or_mid, {}),
}


def _fmt(s: dict) -> str:
    if not s.get("n"):
        return "0 筆"
    return (f"{s['n']:3d} 筆 勝率 {s['win']:.0%} 平均 {s['avg_pts']:+.2f} 點（中位 {s['med_pts']:+.1f}）"
            f" 淨 {s['avg_net_pct']:+.3%}/筆 PF {s['pf']:.2f} t {s['t']:+.2f} 最大連虧 {s['max_losing_streak']}"
            f" 出場 {s['reasons']}")


def _load_ctxs(args: argparse.Namespace) -> list[DayCtx]:
    bars: dict[int, Bar] = {}
    for p in args.path:                      # 1 分 K 分好幾個檔：合併、同一時間只留一根
        for b in load(p):
            bars.setdefault(b.ts, b)
    daily = load(args.daily) if getattr(args, "daily", None) else None
    index = load(args.index) if getattr(args, "index", None) else None
    ctxs = build_ctxs([bars[k] for k in sorted(bars)], daily, index)
    if getattr(args, "since", None):
        ctxs = [c for c in ctxs if c.day >= dt.date.fromisoformat(args.since)]
    if getattr(args, "until", None):
        ctxs = [c for c in ctxs if c.day <= dt.date.fromisoformat(args.until)]
    if getattr(args, "filter", None):
        ctxs = filter_days(ctxs, args.filter, keep=not args.not_filter)
    return ctxs


def _parts(ctxs: list[DayCtx], halves: bool) -> list[tuple[str, list[DayCtx]]]:
    out = [(f"全部 {len(ctxs)} 天 {ctxs[0].day:%m/%d}～{ctxs[-1].day:%m/%d}", ctxs)]
    if halves and len(ctxs) >= 4:
        h = len(ctxs) // 2
        out += [(f"前半 {h} 天 {ctxs[0].day:%m/%d}～{ctxs[h - 1].day:%m/%d}", ctxs[:h]),
                (f"後半 {len(ctxs) - h} 天 {ctxs[h].day:%m/%d}～{ctxs[-1].day:%m/%d}", ctxs[h:])]
    return out


BUCKETS = [(0, 5, "09:00"), (5, 15, "09:05-09:14"), (15, 30, "09:15-09:29"), (30, 60, "09:30-09:59"),
           (60, 120, "10:00-10:59"), (120, 180, "11:00-11:59"), (180, 240, "12:00-12:59"), (240, 265, "13:00-13:24")]


def _stats(args: argparse.Namespace) -> None:
    ctxs = _load_ctxs(args)
    rows = day_stats(ctxs)
    print(f"{len(rows)} 天：{rows[0]['day']} ～ {rows[-1]['day']}")
    rg = [r["range"] for r in rows]
    print(f"日內振幅（13:25 前）中位 {st.median(rg):.1f} 點、平均 {st.mean(rg):.1f}；"
          f"中位 {st.median(r['range_pct'] for r in rows):.2%}；最近 20 天中位 {st.median(rg[-20:]):.1f}、平均 {st.mean(rg[-20:]):.1f}")
    for name, key in (("最高點", "t_high"), ("最低點", "t_low")):
        buckets: dict[str, int] = {}
        for r in rows:
            m = r[key]
            lab = "09:00-09:14" if m < 15 else "09:15-09:29" if m < 30 else "09:30-09:59" if m < 60 else \
                "10:00-10:59" if m < 120 else "11:00-11:59" if m < 180 else "12:00-13:24"
            buckets[lab] = buckets.get(lab, 0) + 1
        print(name, "出現時間：", {k: buckets[k] for k in sorted(buckets)})
    red = [r for r, c in zip(rows, ctxs) if [b for b in c.bars if minute_of(b) < 5][-1].close < c.bars[0].open]
    if red:
        print(f"開盤 5 分鐘收黑 {len(red)} 天：收<開 {sum(r['oc'] < 0 for r in red) / len(red):.0%}、開→收平均 {st.mean(r['oc'] for r in red):+.1f}"
              f"（含開盤 5 分鐘本身那段，不是放空抓得到的）")
    if args.by_trend:
        for keep in (True, False):
            cs = filter_days(ctxs, args.by_trend, keep)
            if not cs:
                continue
            rs = day_stats(cs)
            line = []
            for a, b, lab in BUCKETS:
                xs = [x.open - c.bars[-1].close for c in cs for x in c.bars if a <= minute_of(x) < b]
                line.append(f"{lab} {st.mean(xs):+.1f}")
            print(f"[{args.by_trend}＝{'是' if keep else '否'}] {len(cs)} 天，最高在前 15 分 {sum(r['t_high'] < 15 for r in rs)}，"
                  f"最低在前 15 分 {sum(r['t_low'] < 15 for r in rs)}，開→收平均 {st.mean(r['oc'] for r in rs):+.1f}")
            print("   在這個時段開盤放空、抱到收盤的平均點數：" + "；".join(line))


def _grid(args: argparse.Namespace) -> None:
    ctxs = _load_ctxs(args)
    s, o = args.step, args.offset
    scan = pivot_scan(ctxs, s, args.k)
    rank = [x for _, x in scan].index(o % s) + 1
    mine = next(d for d, x in scan if x == o % s)
    print(f"轉折點（左右各 {args.k} 根）平均距離：位移 {o % s:g} 是 {mine:.2f}（隨機期望 {s / 4:.2f}），"
          f"{len(scan)} 個位移裡排第 {rank}；最好的是位移 {scan[0][1]}（{scan[0][0]:.2f}）")
    for side in ("below", "above"):
        r = touch_stats(ctxs, s, o, side=side)
        ctrl = [touch_stats(ctxs, s, x, side=side)["hold_rate"] for x in range(int(s))]
        better = sum(1 for x in ctrl if x > r["hold_rate"])
        print(f"{'壓力（從下面漲上來）' if side == 'below' else '支撐（從上面跌下來）'}：擋住 {r['hold']}、失效 {r['break']}、"
              f"當天沒結果 {r['none']}、同一根兩邊都碰 {r['both']} → 擋住率 {r['hold_rate']:.3f}；"
              f"{int(s)} 個位移範圍 {min(ctrl):.3f}～{max(ctrl):.3f}，比它高的有 {better} 個")
    if args.anchors:
        for kind in ("open", "prev"):
            for side in ("below", "above"):
                res = [touch_stats(ctxs, s, (lambda c, d=d, k=kind: (c.bars[0].open if k == "open" else c.prev_close) + d),
                                   side=side)["hold_rate"] for d in range(int(s))]
                print(f"錨＝{'今天開盤' if kind == 'open' else '昨收'}＋k×{s:g}（{'壓力' if side == 'below' else '支撐'}）："
                      f"擋住率 {res[0]:.3f}，平移 1～{int(s) - 1} 的範圍 {min(res[1:]):.3f}～{max(res[1:]):.3f}")


def _scan(args: argparse.Namespace) -> None:
    """格距 × 位移：前半挑出轉折點最近的位移，看它在後半排第幾（排名靠前才代表格線有延續性）。"""
    ctxs = _load_ctxs(args)
    h = len(ctxs) // 2
    a, b = ctxs[:h], ctxs[h:]
    print(f"前半 {a[0].day}～{a[-1].day}（{len(a)} 天）挑位移，後半 {b[0].day}～{b[-1].day}（{len(b)} 天）驗證")
    pct = []
    for s in range(args.min_step, args.max_step + 1):
        sa, sb, sall = pivot_scan(a, s, args.k), pivot_scan(b, s, args.k), pivot_scan(ctxs, s, args.k)
        best = sa[0][1]
        r = [x for _, x in sb].index(best) + 1
        pct.append(r / s)
        user = [x for _, x in sall].index(args.offset % s) + 1 if args.offset else 0
        print(f"每格 {s:2d}：前半最好的位移 {best:2d}（距離/期望 {sa[0][0] / (s / 4):.2f}）→ 後半排 {r:2d}/{s}"
              + (f"；位移 {args.offset:g} 全期排 {user}/{s}" if args.offset else ""))
    print(f"後半排名百分位平均 {st.mean(pct):.2f}（沒有延續性時約 0.5）；排在前 20% 的比例 {sum(x <= 0.2 for x in pct) / len(pct):.0%}")


def _short(args: argparse.Namespace) -> None:
    ctxs = _load_ctxs(args)
    costs = [Costs(), Costs(discount=0.3)]
    for label, cs in _parts(ctxs, args.halves):
        b1 = baseline_random_short(cs)
        print(f"== {label}；B1 隨便挑時間放空到收盤平均 {st.mean(b1):+.2f} 點")
        for name, (fn, kw) in SIGNALS.items():
            tr = run_signal(cs, fn, name, **kw)
            print(" ", name, "｜不打折", _fmt(summarize(tr, costs[0])), "｜3折",
                  f"{summarize(tr, costs[1]).get('avg_net_pct', 0):+.3%}")
        if args.step:
            for tgt in (True, False):
                tr = run_signal(cs, sig_grid_reject, "S2", sequential=True, max_per_day=3, use_target=tgt,
                                step=args.step, offset=args.offset)
                print(f"  S2 格線壓回（每格 {args.step:g}、位移 {args.offset:g}、{'停利下一條線' if tgt else '收盤出場'}）｜不打折",
                      _fmt(summarize(tr, costs[0])), "｜3折", f"{summarize(tr, costs[1]).get('avg_net_pct', 0):+.3%}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="日內統計、做空訊號回測、等差格線檢定")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, func in (("stats", _stats), ("grid", _grid), ("short", _short), ("scan", _scan)):
        p = sub.add_parser(name)
        p.add_argument("path", nargs="+", help="5 分 K 或 1 分 K 的 JSON（1 分 K 可以給好幾個檔）")
        p.add_argument("--daily", default=None, help="日 K（昨收、昨高、趨勢濾網用）")
        p.add_argument("--index", default=None, help="加權的日內 K（S6 用）")
        p.add_argument("--since", default=None)
        p.add_argument("--until", default=None)
        p.add_argument("--filter", default=None, choices=list(TREND_FILTERS), help="只看濾網成立的日子")
        p.add_argument("--not-filter", action="store_true", help="改成只看濾網不成立的日子")
        p.add_argument("--halves", action="store_true", help="另外分前半、後半各算一次")
        p.add_argument("--by-trend", default=None, choices=list(TREND_FILTERS), help="stats：依濾網分兩組")
        p.add_argument("--anchors", action="store_true", help="grid：另外檢定以今天開盤／昨收為錨的格線")
        p.add_argument("--step", type=float, default=0.0)
        p.add_argument("--offset", type=float, default=0.0)
        p.add_argument("--k", type=int, default=3, help="轉折點：左右各 k 根")
        p.add_argument("--min-step", type=int, default=6)
        p.add_argument("--max-step", type=int, default=30)
        p.set_defaults(func=func)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

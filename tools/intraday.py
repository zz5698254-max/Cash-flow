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
    index_prev_close: float | None = None   # 加權昨收（給了加權日 K 才有）
    vol_prof: dict[int, float] | None = None  # 前 20 天同一時段（開盤後第幾分鐘開始的那根）的平均量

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


# ---------------------------------------------------------------- 前半盤急拉（拉到昨收 +thr 以上）：事件、特徵、反轉訊號

HALF = 135   # 11:15＝09:00～13:30 的一半
VOL_FROM, VOL_MIN_END = 5, 10   # 量從 09:05 那根起算；最少算到 09:10 那根（5 分 K 就是 09:05、09:10 兩根）


def rally_trigger(ctx: DayCtx, thr: float = 0.03, by_min: int = HALF) -> int | None:
    """by_min 以前，第一根最高價碰到 昨收×(1+thr) 的 K 棒（開盤就在上面＝第 0 根）；沒有就 None。"""
    if not ctx.prev_close:
        return None
    lvl = ctx.prev_close * (1 + thr) - 1e-9
    for i, b in enumerate(ctx.bars):
        if minute_of(b) >= by_min:
            break
        if b.high >= lvl:
            return i
    return None


def index_seen(ctx: DayCtx, i: int) -> list[Bar]:
    """個股第 i 根收盤時，已經收完的加權 K 棒（加權的週期可以比個股長：只取收盤時間不晚於個股那根的）。"""
    if not ctx.index_bars:
        return []
    end = ctx.bars[i].ts + ctx.bar_min * 60
    ip = bar_minutes(ctx.index_bars) * 60
    return [b for b in ctx.index_bars if b.ts + ip <= end]


def rally_features(ctx: DayCtx, i: int) -> dict:
    """第 i 根（觸發那根）收盤時就知道的特徵，不看後面。沒資料的特徵是 None。"""
    d, pc = ctx.bars, ctx.prev_close
    seen = d[:i + 1]
    hi = max(b.high for b in seen)
    m = minute_of(d[i])
    f: dict = {"gap": d[0].open / pc - 1, "t_trig": m, "run": (hi - d[0].open) / pc,
               "up_now": d[i].close / pc - 1, "vwap_dist": d[i].close / vwap(seen)[-1] - 1,
               "rvol": None, "prev_ret": None, "ret5": None, "f3": None,
               "vs_20h": None, "vs_pdh": hi / ctx.prev_high - 1 if ctx.prev_high else None,
               "idx_chg": None, "idx_open": None}
    h = ctx.hist or []
    if len(h) >= 20:
        f["vs_20h"] = hi / max(b.high for b in h[-20:]) - 1
        f["f3"] = _ma(h, 5) < _ma(h, 20)
    if len(h) >= 2:
        f["prev_ret"] = h[-1].close / h[-2].close - 1
    if len(h) >= 6:
        f["ret5"] = h[-1].close / h[-6].close - 1
    if ctx.vol_prof:
        # Yahoo 台股 09:00 那根的量常常是 0（開盤競價量沒進來），所以量一律從 09:05 起算；
        # 觸發得太早的，算到 09:14 為止（這一項會多看到觸發後最多 10 來分鐘的量）
        m_end = max(m, VOL_MIN_END)
        num = sum(b.volume for b in d if VOL_FROM <= minute_of(b) <= m_end)
        base = sum(v for k, v in ctx.vol_prof.items() if VOL_FROM <= k <= m_end)
        f["rvol"] = num / base if base > 0 else None
    ib = index_seen(ctx, i)
    if ib:
        f["idx_open"] = ib[-1].close / ctx.index_bars[0].open - 1
        if ctx.index_prev_close:
            f["idx_chg"] = ib[-1].close / ctx.index_prev_close - 1
    return f


def rally_outcome(ctx: DayCtx, i: int, by_min: int = HALF, giveback: float = 0.5) -> dict:
    """事後結果（只拿來分組、算勝負，不能當訊號）。收盤用 13:25 前最後一根的收盤（＝回測出場價）。
    rev＝當天最高出現在 by_min 以前，而且收盤回吐「昨收→最高」漲幅的 giveback 以上。
    drift＝觸發那根的下一根開盤放空、抱到收盤（不含成本、不設停損）的報酬。"""
    d, pc = ctx.bars, ctx.prev_close
    hi = max(b.high for b in d)
    i_hi = next(k for k, b in enumerate(d) if b.high == hi)
    close = d[-1].close
    gb = (hi - close) / (hi - pc) if hi > pc else 0.0
    o: dict = {"t_high": minute_of(d[i_hi]), "max_up": hi / pc - 1, "close_ret": close / pc - 1, "giveback": gb,
               "early_high": minute_of(d[i_hi]) < by_min, "drift": None, "mae": None}
    o["rev"] = o["early_high"] and gb >= giveback
    if i + 1 < len(d):
        e = d[i + 1].open
        o["drift"] = (e - close) / e
        o["mae"] = max(b.high for b in d[i + 1:]) / e - 1
    return o


def rally_events(ctxs: list[DayCtx], thr: float = 0.03, by_min: int = HALF, giveback: float = 0.5) -> list[dict]:
    """每個前半盤拉到 +thr 的日子一列：日期、觸發那根、特徵（觸發時）、結果（事後）。"""
    rows = []
    for c in ctxs:
        i = rally_trigger(c, thr, by_min)
        if i is None:
            continue
        r: dict = {"day": c.day, "i_trig": i}
        r.update(rally_features(c, i))
        r.update(rally_outcome(c, i, by_min, giveback))
        rows.append(r)
    return rows


def _rally_start(ctx: DayCtx, start_i: int, thr: float, by_min: int) -> int | None:
    i0 = rally_trigger(ctx, thr, by_min)
    return None if i0 is None else max(i0, start_i)


def sig_rally_touch(ctx: DayCtx, start_i: int = 0, thr: float = 0.03, by_min: int = HALF,
                    stop_pct: float | None = None) -> Signal | None:
    """R0：碰到 +thr 那根收盤後就空，抱到收盤。stop_pct=None 不設停損（對照組）；
    給了就用「觸發那根收盤×(1+stop_pct)」當停損。"""
    i0 = rally_trigger(ctx, thr, by_min)
    if i0 is None or i0 < start_i:
        return None
    stop = math.inf if stop_pct is None else ceil_tick(ctx.bars[i0].close * (1 + stop_pct))
    return Signal(i0, stop, None, f"碰+{thr:.0%}")


def sig_rally_vwap(ctx: DayCtx, start_i: int = 0, thr: float = 0.03, by_min: int = HALF,
                   last_min: int = 210) -> Signal | None:
    """R1：觸發之後，第一根收在當日均價線下 → 空。停損：當天到目前的最高＋1 tick。"""
    j0 = _rally_start(ctx, start_i, thr, by_min)
    if j0 is None:
        return None
    d = ctx.bars
    vw = vwap(d)
    hi = max(b.high for b in d[:j0]) if j0 else -math.inf
    for j in range(j0, len(d)):
        hi = max(hi, d[j].high)
        if minute_of(d[j]) >= last_min:
            return None
        if d[j].close < vw[j]:
            return Signal(j, ceil_tick(hi + tick(hi) * 0.5), None, f"均價{vw[j]:.1f}")
    return None


def sig_rally_neck(ctx: DayCtx, start_i: int = 0, thr: float = 0.03, by_min: int = HALF,
                   last_min: int = 210, wait: int = 15) -> Signal | None:
    """R2 頭部頸線：觸發之後，最高點出現後 wait 分鐘沒有再創高 → 這段（含最高那根）的最低點當頸線；
    之後收盤跌破頸線 → 空。中途創新高就重來。停損：最高＋1 tick。"""
    j0 = _rally_start(ctx, start_i, thr, by_min)
    if j0 is None:
        return None
    d = ctx.bars
    hi = max(b.high for b in d[:j0 + 1])
    i_hi = max(k for k in range(j0 + 1) if d[k].high == hi)
    neck = None
    for j in range(j0 + 1, len(d)):
        b = d[j]
        if minute_of(b) >= last_min:
            return None
        if b.high > hi:
            hi, i_hi, neck = b.high, j, None
            continue
        if neck is None:
            if minute_of(b) - minute_of(d[i_hi]) >= wait:
                neck = min(x.low for x in d[i_hi:j + 1])
            continue
        if b.close < neck:
            return Signal(j, ceil_tick(hi + tick(hi) * 0.5), None, f"頸線{neck:g}")
    return None


def sig_rally_stall(ctx: DayCtx, start_i: int = 0, thr: float = 0.03, by_min: int = HALF,
                    last_min: int = 210, wait: int = 30, off: float = 0.01) -> Signal | None:
    """R3 停滯：觸發之後，最高點出現後 wait 分鐘沒有再創高，而且收盤比最高低 off 以上 → 空。停損：最高＋1 tick。"""
    j0 = _rally_start(ctx, start_i, thr, by_min)
    if j0 is None:
        return None
    d = ctx.bars
    hi = max(b.high for b in d[:j0 + 1])
    i_hi = max(k for k in range(j0 + 1) if d[k].high == hi)
    for j in range(j0 + 1, len(d)):
        b = d[j]
        if b.high > hi:
            hi, i_hi = b.high, j
        if minute_of(b) >= last_min:
            return None
        if minute_of(b) - minute_of(d[i_hi]) >= wait and b.close <= hi * (1 - off):
            return Signal(j, ceil_tick(hi + tick(hi) * 0.5), None, f"最高{hi:g}後{minute_of(b) - minute_of(d[i_hi])}分")
    return None


def sig_rally_climax(ctx: DayCtx, start_i: int = 0, thr: float = 0.03, by_min: int = HALF,
                     last_min: int = 210, vol_x: float = 2.5, wick: float = 0.5) -> Signal | None:
    """R4 爆量長上影：觸發之後，某一根創當天新高、量是前 20 天同時段平均的 vol_x 倍以上、
    上影線（最高−實體上緣）佔整根一半以上 → 空。停損：這根最高＋1 tick。
    沒有同時段均量就不做；09:00 那根不看（Yahoo 那根的量常常是 0）。"""
    j0 = _rally_start(ctx, start_i, thr, by_min)
    if j0 is None or not ctx.vol_prof:
        return None
    d = ctx.bars
    prev_hi = max(b.high for b in d[:j0]) if j0 else -math.inf
    for j in range(j0, len(d)):
        b = d[j]
        if minute_of(b) >= last_min:
            return None
        new_high = b.high > prev_hi
        prev_hi = max(prev_hi, b.high)
        rng = b.high - b.low
        base = ctx.vol_prof.get(minute_of(b))
        if (minute_of(b) >= VOL_FROM and new_high and rng > 0 and base and b.volume >= vol_x * base
                and b.high - max(b.open, b.close) >= wick * rng):
            return Signal(j, ceil_tick(b.high + tick(b.high) * 0.5), None, f"量{b.volume / base:.1f}倍")
    return None


def sig_rally_giveback(ctx: DayCtx, start_i: int = 0, thr: float = 0.03, by_min: int = HALF,
                       last_min: int = 210, frac: float = 1 / 3) -> Signal | None:
    """R5 回吐：觸發之後，收盤回吐「昨收→當天到目前最高」漲幅的 frac 以上 → 空。停損：最高＋1 tick。"""
    j0 = _rally_start(ctx, start_i, thr, by_min)
    if j0 is None:
        return None
    d, pc = ctx.bars, ctx.prev_close
    hi = max(b.high for b in d[:j0]) if j0 else -math.inf
    for j in range(j0, len(d)):
        hi = max(hi, d[j].high)
        if minute_of(d[j]) >= last_min:
            return None
        if d[j].close <= hi - frac * (hi - pc):
            return Signal(j, ceil_tick(hi + tick(hi) * 0.5), None, f"回吐到{d[j].close:g}")
    return None


# ---------------------------------------------------------------- 區間（頸線）檢定：一條手畫的區間，碰到之後擋住還是穿過

def resample_day(day: list[Bar], minutes: int = 15) -> list[Bar]:
    """把同一天的 K 棒合成 minutes 分 K（從 09:00 對齊）。"""
    out: list[Bar] = []
    key = None
    for b in day:
        k = minute_of(b) // minutes
        if k != key:
            out.append(Bar(b.ts - (minute_of(b) % minutes) * 60, b.open, b.high, b.low, b.close, b.volume))
            key = k
        else:
            x = out[-1]
            out[-1] = Bar(x.ts, x.open, max(x.high, b.high), min(x.low, b.low), b.close, x.volume + b.volume)
    return out


def zone_visits(bars: list[Bar], lo: float, hi: float, hold: float | None = None) -> list[dict]:
    """價格每一次碰進區間 [lo, hi] 的結果（bars 是連續的 K 棒，可以跨日）。
    碰進來之前一根收在 lo 以下＝測壓力：先出現「最低 ≤ lo−hold」＝擋住，先出現「收盤 > hi」＝穿過。
    之前一根收在 hi 以上＝測支撐：先出現「最高 ≥ hi+hold」＝擋住，先出現「收盤 < lo」＝跌破。
    hold 預設＝區間寬度。碰進來那根不算擋住（那一邊的極值可能發生在碰到之前），但收盤穿過算穿過。
    一次有結果之後，要等價格收在區間外、再碰進來，才算下一次。資料結束還沒結果＝none。"""
    w = hold if hold is not None else hi - lo
    out: list[dict] = []
    cur: dict | None = None
    for i in range(1, len(bars)):
        b, pc = bars[i], bars[i - 1].close
        if cur is None:
            if pc < lo and b.high >= lo:
                cur = {"i": i, "ts": b.ts, "side": "壓力", "closes_in": 0}
            elif pc > hi and b.low <= hi:
                cur = {"i": i, "ts": b.ts, "side": "支撐", "closes_in": 0}
            else:
                continue
        res = None
        if cur["side"] == "壓力":
            if b.close > hi:
                res = "穿過"
            elif i > cur["i"] and b.low <= lo - w:
                res = "擋住"
        else:
            if b.close < lo:
                res = "跌破"
            elif i > cur["i"] and b.high >= hi + w:
                res = "擋住"
        if lo <= b.close <= hi:
            cur["closes_in"] += 1
        if res:
            cur.update(outcome=res, j=i, ts_end=b.ts)
            out.append(cur)
            cur = None
    if cur is not None:
        cur.update(outcome="none", j=len(bars) - 1, ts_end=bars[-1].ts)
        out.append(cur)
    return out


def zone_hold_rate(visits: list[dict]) -> tuple[int, int, float]:
    """（擋住次數, 有結果的次數, 擋住率）。"""
    h = sum(v["outcome"] == "擋住" for v in visits)
    n = sum(v["outcome"] != "none" for v in visits)
    return h, n, (h / n if n else float("nan"))


def series_pivots(bars: list[Bar], k: int = 2) -> list[tuple[int, float, str]]:
    """連續 K 棒（可跨日）的波段高低點：左右各 k 根內的最高／最低。"""
    out = []
    for i in range(k, len(bars) - k):
        win = bars[i - k:i + k + 1]
        if bars[i].high == max(b.high for b in win):
            out.append((i, bars[i].high, "H"))
        if bars[i].low == min(b.low for b in win):
            out.append((i, bars[i].low, "L"))
    return out


def pick_zones(prices: list[float], width: float, lo_bound: float, hi_bound: float, keep: Callable[[int], bool],
               taken: list[tuple[float, float]] | None = None, step_frac: float = 0.25) -> list[tuple[float, float, int]]:
    """在 [lo_bound, hi_bound] 裡，用寬度 width 的區間去數裡面有幾個轉折價（prices），
    挑出 keep(個數) 成立、彼此不重疊、也不和 taken 重疊的區間（個數多的先挑；個數一樣挑低的）。回傳（下緣, 上緣, 個數）。"""
    step = width * step_frac
    cands = []
    x = lo_bound
    while x + width <= hi_bound + 1e-9:
        n = sum(1 for p in prices if x <= p <= x + width)
        if keep(n):
            cands.append((n, x))
        x += step
    cands.sort(key=lambda t: (-t[0], t[1]))
    used = list(taken or [])
    out = []
    for n, a in cands:
        b_ = a + width
        if any(a < u_hi and b_ > u_lo for u_lo, u_hi in used):
            continue
        used.append((a, b_))
        out.append((a, b_, n))
    return out


def zone_method_test(ctxs: list[DayCtx], minutes: int = 15, lookback: int = 20, width_pct: float = 0.017,
                     min_count: int = 4, k: int = 2, horizon: int = 3) -> dict[str, list[dict]]:
    """「密集轉折區」畫法的檢定（不偷看）：每天開盤前，用前 lookback 天的 minutes 分 K 找轉折點，
    寬度＝前一天收盤×width_pct 的區間裡有 min_count 個以上轉折＝密集區；只有 0～1 個轉折的區間＝對照組。
    記錄當天第一次碰到每個區間之後（最多看 horizon 天）擋住還是穿過。"""
    days = [resample_day(c.bars, minutes) for c in ctxs]
    zmap = daily_zones(ctxs, minutes, lookback, width_pct, min_count, k)
    out: dict[str, list[dict]] = {"密集": [], "對照": []}
    for d in range(lookback, len(days)):
        if ctxs[d].day not in zmap:
            continue
        fwd = [days[d - 1][-1]] + [b for x in days[d:d + horizon] for b in x]
        n_today = len(days[d])
        for kind, zones in zmap[ctxs[d].day].items():
            for a, b_, n in zones:
                vs = [v for v in zone_visits(fwd, a, b_) if v["i"] <= n_today]
                if vs:
                    v = dict(vs[0], day=ctxs[d].day, lo=a, hi=b_, count=n)
                    out[kind].append(v)
    return out


def daily_zones(ctxs: list[DayCtx], minutes: int = 15, lookback: int = 20, width_pct: float = 0.017,
                min_count: int = 4, k: int = 2) -> dict[dt.date, dict[str, list[tuple[float, float, int]]]]:
    """每天開盤前（只用前 lookback 天）自動畫的區間：{日期: {"密集": [...], "對照": [...]}}。
    密集＝寬度（前一天收盤×width_pct）裡有 min_count 個以上 minutes 分 K 轉折點；對照＝0～1 個、不和密集區重疊。"""
    days = [resample_day(c.bars, minutes) for c in ctxs]
    out: dict = {}
    for d in range(lookback, len(days)):
        z = zones_from_bars([b for x in days[d - lookback:d] for b in x], width_pct, min_count, k)
        if z:
            out[ctxs[d].day] = z
    return out


def zones_from_bars(past: list[Bar], width_pct: float = 0.017, min_count: int = 4,
                    k: int = 2) -> dict[str, list[tuple[float, float, int]]] | None:
    """用一段 K 棒（例如前 20 天的 15 分 K）畫區間：{"密集": [...], "對照": [...]}。daily_zones 每天呼叫一次；
    要畫「明天」的區間，就把到今天為止的 20 天丟進來。"""
    piv = [p for _, p, _ in series_pivots(past, k)]
    if not piv:
        return None
    width = past[-1].close * width_pct
    lo_b, hi_b = min(b.low for b in past), max(b.high for b in past)
    dense = pick_zones(piv, width, lo_b, hi_b, lambda n: n >= min_count)
    ctrl = pick_zones(piv, width, lo_b, hi_b, lambda n: n <= 1, taken=[(a, b) for a, b, _ in dense])
    return {"密集": dense, "對照": ctrl}


def sig_zone_reject(ctx: DayCtx, start_i: int = 0, zones: list | Callable[[DayCtx], list] = (),
                    mode: str = "reject", stop_mode: str = "high", target_w: float | None = None,
                    last_min: int = 210, fake_min: int = 60, stop_buf: float = 0.0,
                    nth: int = 1, max_inside: int | None = None, min_inside: int = 0) -> Signal | None:
    """區間壓回放空（zones：[(下緣, 上緣[, …]), …]，或 callable(ctx) 回傳這個 list）。
    從下面碰進區間＝前一根收盤（第一根用昨收）在下緣以下、這根最高 ≥ 下緣 → 這個區間「到了」。
    mode="reject"：到了之後、還沒收在上緣以上，就收回下緣以下 → 空。收在上緣以上＝突破，這次不做。
    mode="fake"：到了之後先收在上緣以上（突破），fake_min 分鐘內又收回下緣以下（假突破）→ 空。
    stop_mode="high"：停損＝到了以來的最高＋1 tick；"zone"：再至少放到上緣＋1 tick。
    stop_buf：停損再往上加 stop_buf×區間寬（只用在 stop_mode="zone"）。
    target_w：停利＝下緣−target_w×區間寬（None＝13:20 收盤出場）。訊號要在 last_min 以前。
    nth：同一個區間當天第 nth 次壓回才空（2＝「二衝不過」：第一次壓回之後又從下面碰進來、又收回下緣以下）。
    max_inside／min_inside：這一次碰進來以後收在區間裡的 K 棒數要 ≤ max_inside、≥ min_inside 才做
    （「盤整超過幾根就觀望」）；不符合的這一次照樣算進 nth 的次數。"""
    zs = zones(ctx) if callable(zones) else zones
    if not zs:
        return None
    d = ctx.bars
    state: dict[int, dict] = {}
    count: dict[int, int] = {}
    for i, b in enumerate(d):
        if minute_of(b) >= last_min:
            return None
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        for z, zone in enumerate(zs):
            lo, hi = zone[0], zone[1]
            stt = state.get(z)
            if stt is None:
                if ref < lo <= b.high:
                    stt = state[z] = {"i": i, "high": b.high, "broke": None, "inside": 0}
                else:
                    continue
            stt["high"] = max(stt["high"], b.high)
            if lo <= b.close <= hi:
                stt["inside"] += 1
            if b.close > hi and stt["broke"] is None:
                stt["broke"] = i
                if mode == "reject":
                    continue
            if b.close < lo:
                ok = (mode == "reject" and stt["broke"] is None) or \
                     (mode == "fake" and stt["broke"] is not None and minute_of(b) - minute_of(d[stt["broke"]]) <= fake_min)
                if ok and mode == "reject":
                    count[z] = count.get(z, 0) + 1
                    ok = count[z] == nth
                if ok and (max_inside is not None and stt["inside"] > max_inside or stt["inside"] < min_inside):
                    ok = False
                if ok and i >= start_i:
                    ref_stop = stt["high"] if stop_mode == "high" else max(stt["high"], hi + stop_buf * (hi - lo))
                    tgt = None if target_w is None else round(lo - target_w * (hi - lo), 6)
                    return Signal(i, ceil_tick(ref_stop + tick(ref_stop) * 0.5), tgt,
                                  f"區間{lo:g}～{hi:g}{'假突破' if mode == 'fake' else '壓回'}")
                del state[z]       # 收回下緣以下：這次結束，要再從下面碰進來才重新算
    return None


def sig_zone_mtop(ctx: DayCtx, start_i: int = 0, zones: list | Callable[[DayCtx], list] = (),
                  pull_w: float = 0.3, near_w: float = 0.25, strict: bool = True, stop_mode: str = "high",
                  last_min: int = 210, max_inside: int | None = None) -> Signal | None:
    """區間裡的「二衝不過」（M 頭）放空。從下面碰進區間以後：
    1. 第一衝：到了以來的最高＝H1。
    2. 拉回：收盤 ≤ H1−pull_w×寬 → 記下拉回的最低（頸線）。
    3. 第二衝：最高回到 H1−near_w×寬 以上。strict=True 時第二衝的最高不能超過 H1（超過就把它當新的第一衝重來）。
    4. 第二衝之後收盤跌破頸線 → 下一根開盤空。停損＝兩衝最高＋1 tick（stop_mode="zone"：至少上緣＋1 tick）。
    任何時候收在上緣以上＝突破，這一次作廢；收在下緣−1 個寬度以下也作廢。max_inside：收在區間裡的根數上限。"""
    zs = zones(ctx) if callable(zones) else zones
    if not zs:
        return None
    d = ctx.bars
    state: dict[int, dict] = {}
    for i, b in enumerate(d):
        if minute_of(b) >= last_min:
            return None
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        for z, zone in enumerate(zs):
            lo, hi = zone[0], zone[1]
            w = hi - lo
            stt = state.get(z)
            if stt is None:
                if ref < lo <= b.high:
                    stt = state[z] = {"ph": 0, "h1": b.high, "top": b.high, "neck": None, "inside": 0}
                else:
                    continue
            if b.close > hi or b.close < lo - w:
                del state[z]
                continue
            if lo <= b.close <= hi:
                stt["inside"] += 1
            stt["top"] = max(stt["top"], b.high)
            if stt["ph"] == 0:
                stt["h1"] = max(stt["h1"], b.high)
                if b.close <= stt["h1"] - pull_w * w:
                    stt["ph"], stt["neck"] = 1, b.low
            elif stt["ph"] == 1:
                if strict and b.high > stt["h1"]:
                    stt.update(ph=0, h1=b.high, neck=None)
                elif b.high >= stt["h1"] - near_w * w:
                    stt["ph"] = 2
                else:
                    stt["neck"] = min(stt["neck"], b.low)
            elif stt["ph"] == 2:
                if strict and b.high > stt["h1"]:
                    stt.update(ph=0, h1=b.high, neck=None)
                elif b.close < stt["neck"]:
                    if i >= start_i and (max_inside is None or stt["inside"] <= max_inside):
                        ref_stop = stt["top"] if stop_mode == "high" else max(stt["top"], hi)
                        return Signal(i, ceil_tick(ref_stop + tick(ref_stop) * 0.5), None,
                                      f"區間{lo:g}～{hi:g}二衝不過")
                    del state[z]
    return None


RALLY_SIGNALS: dict[str, tuple[SignalFn, dict]] = {
    "R0 碰到門檻就空（不設停損，對照）": (sig_rally_touch, {}),
    "R1 跌破均價線": (sig_rally_vwap, {}),
    "R2 高點後15分沒創高、跌破這段低點": (sig_rally_neck, {}),
    "R3 高點後30分沒創高、離高點1%": (sig_rally_stall, {}),
    "R4 創高爆量長上影": (sig_rally_climax, {}),
    "R5 漲幅回吐三分之一": (sig_rally_giveback, {}),
}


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
               skip_locked: bool = True, min_last: int = CONT_END - 10, tz: int = TZ,
               index_daily: list[Bar] | None = None, prof_days: int = 20) -> list[DayCtx]:
    """把 K 棒分成每天一段，接上昨收／昨高／昨低（日 K）和同一天的加權。
    跳過：一整天沒有振幅（一字漲跌停）、最後一根在 13:15 以前開始（盤中還沒收；1 分 K 偶爾缺幾分鐘不影響）。
    vol_prof：前 prof_days 個完整交易日、同一時段的平均量（前面不到 5 天就不算）。"""
    days = sessions(bars, tz)
    dmap = {b.time(tz).date(): b for b in (daily or [])}
    dlist = sorted(dmap)
    imap = sessions(index, tz) if index else {}
    idmap = {b.time(tz).date(): b for b in (index_daily or [])}
    idlist = sorted(idmap)
    out = []
    full: list[list[Bar]] = []      # 之前的完整交易日（算同時段均量）
    for d, v in days.items():
        if minute_of(v[-1], tz) < min_last:
            continue
        prof = None
        if len(full) >= 5:
            past = full[-prof_days:]
            mins = sorted({minute_of(b, tz) for day in past for b in day})
            vols = [{minute_of(b, tz): b.volume for b in day} for day in past]
            prof = {m: st.mean(x.get(m, 0.0) for x in vols) for m in mins}
        full.append(v)
        if skip_locked and max(b.high for b in v) == min(b.low for b in v):
            continue
        prev = [x for x in dlist if x < d]
        p = dmap[prev[-1]] if prev else None
        iprev = [x for x in idlist if x < d]
        out.append(DayCtx(d, v, p.close if p else None, p.high if p else None, p.low if p else None, imap.get(d),
                          [dmap[x] for x in prev[-60:]], idmap[iprev[-1]].close if iprev else None, prof))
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
    "F6 昨天漲1%以上": lambda c: None if not c.hist or len(c.hist) < 2 else c.hist[-1].close >= c.hist[-2].close * 1.01,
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


def cluster_mean_t(xs_by_date: dict) -> tuple[float, float, int, int]:
    """每筆平均和「依日期分群」的 t 值（同一天很多檔一起急拉，彼此不獨立）。回傳（平均, t, 筆數, 天數）。"""
    allx = [x for v in xs_by_date.values() for x in v]
    n, g = len(allx), len(xs_by_date)
    if n < 2 or g < 2:
        return (st.mean(allx) if allx else float("nan")), 0.0, n, g
    mu = st.mean(allx)
    var = sum(sum(x - mu for x in v) ** 2 for v in xs_by_date.values()) / n ** 2 * g / (g - 1)
    return mu, (mu / math.sqrt(var) if var > 0 else 0.0), n, g


def _net_by_date(trades: list[Trade], costs: Costs) -> dict:
    d: dict = {}
    for t in trades:
        d.setdefault(t.day, []).append(costs.short_net(t.entry, t.exit) / t.entry)
    return d


def _pool_ctxs(args: argparse.Namespace, min_last: int = CONT_END - 10) -> dict[str, list[DayCtx]]:
    """rally / zone：單一檔（path＋--daily）或整個資料夾（--pool：<代號>_5m_60d.json 配 <代號>_1d_1y.json）。
    zone 用 min_last=0：盤中還沒收的今天也算進去。"""
    index = load(args.index) if args.index else None
    idaily = load(args.index_daily) if args.index_daily else None
    out: dict[str, list[DayCtx]] = {}
    if args.path:
        bars: dict[int, Bar] = {}
        for p in args.path:
            for b in load(p):
                bars.setdefault(b.ts, b)
        name = os.path.basename(args.path[0]).split("_")[0]
        out[name] = build_ctxs([bars[k] for k in sorted(bars)], load(args.daily) if args.daily else None, index,
                               min_last=min_last, index_daily=idaily)
    if args.pool:
        for f in sorted(os.listdir(args.pool)):
            if f.endswith("_5m_60d.json"):
                sym = f[:-len("_5m_60d.json")]
                dpath = os.path.join(args.pool, f"{sym}_1d_1y.json")
                if os.path.exists(dpath) and sym not in out:
                    out[sym] = build_ctxs(load(os.path.join(args.pool, f)), load(dpath), index, min_last=min_last,
                                          index_daily=idaily)
    return out


def _rally(args: argparse.Namespace) -> None:
    pool = _pool_ctxs(args)
    costs = [Costs(), Costs(discount=0.3)]
    rows = []
    for sym, cs in pool.items():
        for r in rally_events(cs, args.thr, args.by_min):
            r["sym"] = sym
            rows.append(r)
    if not rows:
        print("沒有事件")
        return
    print(f"{len(pool)} 檔、{len(rows)} 個事件（{args.by_min // 60 + 9}:{args.by_min % 60:02d} 以前碰到昨收 +{args.thr:.0%}），"
          f"{len({r['day'] for r in rows})} 個交易日")
    if len(pool) == 1:
        print(" 日期        跳空   觸發  均價距  昨漲跌 5日均<20日 | 最高時間  最高   收盤  回吐 反轉 觸發後空到收盤")
        for r in rows:
            print(f" {r['day']} {r['gap']:+6.2%} {r['t_trig']:4d}分 {r['vwap_dist']:+6.2%} {r['prev_ret'] or 0:+6.2%}"
                  f" {'是' if r['f3'] else '否':>4}     | {r['t_high']:4d}分 {r['max_up']:+6.2%} {r['close_ret']:+6.2%}"
                  f" {r['giveback']:4.0%} {'是' if r['rev'] else '－':>2} {r['drift'] or 0:+7.2%}")

    def grp(label: str, rr: list[dict]) -> None:
        if not rr:
            print(f"  {label}：0")
            return
        d: dict = {}
        for r in rr:
            if r["drift"] is not None:
                d.setdefault(r["day"], []).append(r["drift"] - (2 * 0.001425 + 0.0015))
        mu, t, n, g = cluster_mean_t(d)
        print(f"  {label}：{len(rr)} 個，高點在前半 {sum(r['early_high'] for r in rr) / len(rr):.0%}，"
              f"反轉 {sum(r['rev'] for r in rr) / len(rr):.0%}；碰到就空抱到收盤 淨 {mu:+.2%}/筆（不打折，分群 t {t:+.2f}）")
    early_up = lambda r: (r["prev_ret"] or 0) >= 0.01 and r["t_trig"] < 30
    grp("全部", rows)
    grp("昨天漲 1% 以上、09:30 前觸發", [r for r in rows if early_up(r)])
    grp("其他", [r for r in rows if not early_up(r)])
    grp("09:30 以後才觸發", [r for r in rows if r["t_trig"] >= 30])
    for name, (fn, kw) in RALLY_SIGNALS.items():
        tr = [t for cs in pool.values() for t in run_signal(cs, fn, name, thr=args.thr, by_min=args.by_min, **kw)]
        if not tr:
            print(" ", name, "0 筆")
            continue
        a = cluster_mean_t(_net_by_date(tr, costs[0]))
        b = cluster_mean_t(_net_by_date(tr, costs[1]))
        stop = sum(t.reason == "stop" for t in tr) / len(tr)
        print(f"  {name}：{len(tr)} 筆，被停損 {stop:.0%}，淨 {a[0]:+.2%}/筆（分群 t {a[1]:+.2f}）｜3折 {b[0]:+.2%}（t {b[1]:+.2f}）")
    if args.csv:
        keys = list(rows[0])
        with open(args.csv, "w", encoding="utf-8") as f:
            f.write(",".join(keys) + "\n")
            for r in rows:
                f.write(",".join("" if r[k] is None else (f"{r[k]:.6g}" if isinstance(r[k], float) else str(r[k]))
                                 for k in keys) + "\n")
        print("事件表寫到", args.csv)


def _zone(args: argparse.Namespace) -> None:
    pool = _pool_ctxs(args, min_last=0)
    if args.lo and args.hi:
        for sym, cs in pool.items():
            bars = [b for c in cs for b in resample_day(c.bars, args.tf)]
            vs = zone_visits(bars, args.lo, args.hi)
            print(f"{sym}：{args.tf} 分 K 碰 {args.lo:g}～{args.hi:g} 的每一次")
            for v in vs:
                print(f"  {bars[v['i']].time(TZ):%m/%d %H:%M} 測{v['side']} → {v['outcome']}"
                      f"（{bars[v['j']].time(TZ):%m/%d %H:%M}；收在區間內 {v['closes_in']} 根）")
            h, n, r = zone_hold_rate(vs)
            w = args.hi - args.lo
            ctrl = [zone_hold_rate(zone_visits(bars, args.lo + k * w / 2, args.hi + k * w / 2)) for k in range(-20, 21) if k]
            ctrl = [x for x in ctrl if x[1] >= 3]
            print(f"  擋住 {h}/{n}（{r:.0%}）；平移半個寬度的 {len(ctrl)} 個區間（至少 3 次有結果）："
                  f"中位 {st.median(x[2] for x in ctrl):.0%}，比它高的 {sum(x[2] > r for x in ctrl)} 個" if ctrl else "")
    if args.signal or args.zones:
        _zone_signal(args, pool)
    if args.method:
        agg: dict[str, list[dict]] = {"密集": [], "對照": []}
        for cs in pool.values():
            for k, v in zone_method_test(cs, args.tf).items():
                agg[k] += v
        for side in ("壓力", "支撐", None):
            parts = []
            for k in agg:
                h, n, r = zone_hold_rate([v for v in agg[k] if side is None or v["side"] == side])
                parts.append(f"{k} {h}/{n}＝{r:.1%}")
            print(f"  {'全部' if side is None else side}：" + "；".join(parts))


def _parse_zones(text: str) -> list[tuple[float, float]]:
    """「680-686,694-706」→ [(680, 686), (694, 706)]。"""
    out = []
    for part in text.split(","):
        lo, hi = part.split("-")
        out.append((float(lo), float(hi)))
    return out


def _zone_signal(args: argparse.Namespace, pool: dict[str, list[DayCtx]]) -> None:
    """區間壓回空單：從下面碰進區間、收不上上緣、收回下緣以下 → 下一根開盤空；停損區間上緣＋1 檔，抱到最後一根。
    有 --zones：用手畫的區間，逐筆列出；沒有：用 daily_zones 自動畫（密集 vs 對照），
    跑第一次壓回、第二次壓回、二衝不過（M 頭）三種，並列「09:05 直接空」基準。"""
    costs = [Costs(), Costs(discount=0.3)]
    up = TREND_FILTERS["F6 昨天漲1%以上"]

    def line(label: str, tr: list[Trade]) -> None:
        if not tr:
            print(f"  {label}：0 筆")
            return
        a = cluster_mean_t(_net_by_date(tr, costs[0]))
        b = cluster_mean_t(_net_by_date(tr, costs[1]))
        win = sum(costs[0].short_net(t.entry, t.exit) > 0 for t in tr) / len(tr)
        stop = sum(t.reason == "stop" for t in tr) / len(tr)
        print(f"  {label}：{len(tr)} 筆（{a[3]} 天），勝率 {win:.0%}，被停損 {stop:.0%}，"
              f"淨 {a[0]:+.3%}/筆（分群 t {a[1]:+.1f}）｜3折 {b[0]:+.3%}（t {b[1]:+.1f}）")

    if args.zones:
        zones = _parse_zones(args.zones)
        for sym, cs in pool.items():
            tr = run_signal(cs, sig_zone_reject, "Z", zones=zones, stop_mode="zone")
            print(f"{sym}：區間 {args.zones} 壓回空（停損區間上緣＋1 檔、抱到最後一根）")
            for t in tr:
                c = next(x for x in cs if x.day == t.day)
                prev = c.hist[-1].close / c.hist[-2].close - 1 if c.hist and len(c.hist) >= 2 else 0.0
                print(f"  {t.day} 昨{prev:+.1%} {t.note} 進 {t.t_entry} {t.entry:g} 停損 {t.stop:g}"
                      f" → {t.reason} {t.t_exit} {t.exit:g}  {t.points:+.0f} 點")
            line("全部", tr)
            line("昨天漲 1% 以上", [t for t in tr if up(next(x for x in cs if x.day == t.day))])
        return
    variants = {"第一次壓回": (sig_zone_reject, {}), "第二次壓回": (sig_zone_reject, {"nth": 2}),
                "二衝不過（M 頭）": (sig_zone_mtop, {})}
    groups = {f"{kind}區間｜{v}｜{lab}": [] for kind in ("密集", "對照") for v in variants
              for lab in ("全部", "昨天漲 1% 以上", "昨天沒漲 1%")}
    base: dict = {}
    for cs in pool.values():
        zm = daily_zones(cs)
        day_up = {c.day: bool(up(c)) for c in cs}
        for kind in ("密集", "對照"):
            for v, (fn, kw) in variants.items():
                tr = run_signal(cs, fn, "Z", zones=lambda c, zm=zm, kind=kind: zm.get(c.day, {}).get(kind, []),
                                stop_mode="zone", **kw)
                groups[f"{kind}區間｜{v}｜全部"] += tr
                groups[f"{kind}區間｜{v}｜昨天漲 1% 以上"] += [t for t in tr if day_up[t.day]]
                groups[f"{kind}區間｜{v}｜昨天沒漲 1%"] += [t for t in tr if not day_up[t.day]]
        for c in cs:                                   # 基準：同期、昨天漲 1% 以上的每一檔，09:05 開盤空到最後一根
            if c.day in zm and up(c) and minute_of(c.bars[-1]) >= CONT_END - 10:
                b0 = next((b for b in c.bars if minute_of(b) >= 5), None)
                if b0:
                    base.setdefault(c.day, []).append(costs[0].short_net(b0.open, c.bars[-1].close) / b0.open)
    for label, tr in groups.items():
        line(label, tr)
    mu, t, n, _ = cluster_mean_t(base)
    print(f"  基準：同期、昨天漲 1% 以上的每一檔，09:05 開盤直接空、不設停損抱到最後一根：{n} 筆，"
          f"淨 {mu:+.3%}/筆（分群 t {t:+.1f}）")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="日內統計、做空訊號回測、等差格線檢定、急拉反轉、區間（頸線）檢定")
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
    for name, func in (("rally", _rally), ("zone", _zone)):
        p = sub.add_parser(name)
        p.add_argument("path", nargs="*", help="單一檔的 5 分 K（或 1 分 K 好幾個檔）")
        p.add_argument("--daily", default=None, help="單一檔的日 K")
        p.add_argument("--pool", default=None, help="資料夾：<代號>_5m_60d.json 配 <代號>_1d_1y.json，全部一起算")
        p.add_argument("--index", default=None, help="加權的日內 K")
        p.add_argument("--index-daily", default=None, help="加權日 K（算加權漲跌用）")
        p.add_argument("--thr", type=float, default=0.03, help="rally：前半盤碰到昨收 +thr")
        p.add_argument("--by-min", type=int, default=HALF, help="rally：開盤後幾分鐘以前（預設 135＝11:15）")
        p.add_argument("--csv", default=None, help="rally：事件表輸出")
        p.add_argument("--lo", type=float, default=0.0, help="zone：區間下緣")
        p.add_argument("--hi", type=float, default=0.0, help="zone：區間上緣")
        p.add_argument("--tf", type=int, default=15, help="zone：用幾分 K")
        p.add_argument("--method", action="store_true", help="zone：檢定「密集轉折區」畫法（對照：沒有轉折的區間）")
        p.add_argument("--signal", action="store_true", help="zone：自動畫的密集區壓回空單回測（對照區間＋09:05 基準）")
        p.add_argument("--zones", default=None, help="zone：手畫區間壓回空單逐筆，例如 680-686,694-706,716-725")
        p.set_defaults(func=func)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

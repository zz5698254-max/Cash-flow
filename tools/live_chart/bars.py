"""K 線的純運算（不碰網路）：合併、依交易時段聚合、江波轉折、交易日歸屬。

時間一律用 epoch 秒（UTC）存；台北時間 = UTC+8（沒有夏令時間）。
美東時間要算夏令時間（3 月第二個週日 02:00 ～ 11 月第一個週日 02:00），只用標準函式庫自己算，
這樣 Windows 沒裝 tzdata 也能跑。
"""

from __future__ import annotations

import datetime as dt
from typing import Callable, Iterable

TPE = dt.timezone(dt.timedelta(hours=8))
UTC = dt.timezone.utc

# 一根 K：dict(t=開始時間 epoch 秒, o, h, l, c, v)
Bar = dict


# ---------------------------------------------------------------- 時區
def _nth_sunday(year: int, month: int, n: int) -> dt.date:
    d = dt.date(year, month, 1)
    first = d + dt.timedelta(days=(6 - d.weekday()) % 7)
    return first + dt.timedelta(weeks=n - 1)


def et_offset_hours(ts: int) -> int:
    """美東時間相對 UTC 的時差（-4 夏令／-5 標準）。"""
    u = dt.datetime.fromtimestamp(ts, UTC)
    y = u.year
    start = dt.datetime.combine(_nth_sunday(y, 3, 2), dt.time(7, 0), UTC)    # 02:00 EST = 07:00 UTC
    end = dt.datetime.combine(_nth_sunday(y, 11, 1), dt.time(6, 0), UTC)     # 02:00 EDT = 06:00 UTC
    return -4 if start <= u < end else -5


def to_et(ts: int) -> dt.datetime:
    return dt.datetime.fromtimestamp(ts, dt.timezone(dt.timedelta(hours=et_offset_hours(ts))))


def to_tpe(ts: int) -> dt.datetime:
    return dt.datetime.fromtimestamp(ts, TPE)


def tpe_ts(y: int, mo: int, d: int, h: int = 0, mi: int = 0) -> int:
    return int(dt.datetime(y, mo, d, h, mi, tzinfo=TPE).timestamp())


def et_ts(y: int, mo: int, d: int, h: int = 0, mi: int = 0) -> int:
    """美東當地時間 → epoch（先猜標準時間再修正）。"""
    guess = int(dt.datetime(y, mo, d, h, mi, tzinfo=dt.timezone(dt.timedelta(hours=-5))).timestamp())
    off = et_offset_hours(guess)
    return int(dt.datetime(y, mo, d, h, mi, tzinfo=dt.timezone(dt.timedelta(hours=off))).timestamp())


def date_ts(d: dt.date) -> int:
    """日 K／週 K 的時間鍵：那一天 00:00 UTC（畫面上只顯示日期）。"""
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp())


# ---------------------------------------------------------------- 基本運算
def merge(bars: Iterable[Bar], key: Callable[[Bar], int] | None = None) -> list[Bar]:
    """依時間排序，同一個鍵的 K 合併（開取第一根、收取最後一根、高低取極值、量相加）。

    key 預設是 t 本身；給 key 就等於「聚合成更大的週期」，新 K 的 t 是鍵值。
    """
    key = key or (lambda b: b["t"])
    out: dict[int, Bar] = {}
    for b in sorted(bars, key=lambda x: x["t"]):
        k = key(b)
        cur = out.get(k)
        if cur is None:
            out[k] = {"t": k, "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b.get("v", 0) or 0}
        else:
            cur["h"] = max(cur["h"], b["h"])
            cur["l"] = min(cur["l"], b["l"])
            cur["c"] = b["c"]
            cur["v"] += b.get("v", 0) or 0
    return [out[k] for k in sorted(out)]


def upsert(store: dict[int, Bar], bars: Iterable[Bar]) -> None:
    """用新資料覆蓋同一個時間的 K（即時更新用：最新一根會一直變）。"""
    for b in bars:
        store[b["t"]] = dict(b)


# ---------------------------------------------------------------- 台指期時段
DAY_OPEN, DAY_CLOSE = (8, 45), (13, 45)
NIGHT_OPEN, NIGHT_CLOSE = (15, 0), (5, 0)


def tx_session(ts: int) -> tuple[str, int] | None:
    """回傳 (時段, 時段開始 epoch)；不在交易時間回 None。時段：'day' 日盤／'night' 夜盤。"""
    t = to_tpe(ts)
    hm = (t.hour, t.minute)
    if DAY_OPEN <= hm < DAY_CLOSE:
        return "day", tpe_ts(t.year, t.month, t.day, *DAY_OPEN)
    if hm >= NIGHT_OPEN:
        return "night", tpe_ts(t.year, t.month, t.day, *NIGHT_OPEN)
    if hm < NIGHT_CLOSE:
        p = t.date() - dt.timedelta(days=1)
        return "night", tpe_ts(p.year, p.month, p.day, *NIGHT_OPEN)
    return None


def next_weekday(d: dt.date) -> dt.date:
    d += dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d


def tx_trade_date(ts: int) -> tuple[dt.date, str] | None:
    """台指期的交易日：夜盤屬於下一個交易日（假日不知道，只跳週末；日行情下載的資料會蓋過去）。"""
    s = tx_session(ts)
    if s is None:
        return None
    kind, start = s
    d = to_tpe(start).date()
    return (d if kind == "day" else next_weekday(d)), kind


def tx_bucket(minutes: int) -> Callable[[Bar], int]:
    """台指期分 K 聚合鍵：從時段開盤起算（日盤 08:45、夜盤 15:00），所以 60 分是 08:45、09:45…"""
    step = minutes * 60

    def key(b: Bar) -> int:
        s = tx_session(b["t"])
        if s is None:
            return b["t"] - b["t"] % step
        start = s[1]
        return start + (b["t"] - start) // step * step
    return key


def clamp_tx_minute(ts: int) -> int:
    """收盤那一秒（13:45:00、05:00:00）的成交併進最後一根（13:44、04:59）。"""
    t = to_tpe(ts)
    if (t.hour, t.minute) == DAY_CLOSE or (t.hour, t.minute) == NIGHT_CLOSE:
        return ts - 60
    return ts


# ---------------------------------------------------------------- NQ（CME）時段
def cme_trade_date(ts: int) -> dt.date:
    """CME 交易日：美東 18:00 之後算下一天；週末算到週一。"""
    e = to_et(ts)
    d = e.date()
    if e.hour >= 18:
        d += dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d


def cme_bucket(minutes: int) -> Callable[[Bar], int]:
    """NQ 分 K 聚合鍵：從美東 18:00 開盤起算（4 小時 = 18、22、02、06、10、14 點）。"""
    step = minutes * 60

    def key(b: Bar) -> int:
        e = to_et(b["t"])
        d = e.date() if e.hour >= 18 else e.date() - dt.timedelta(days=1)
        start = et_ts(d.year, d.month, d.day, 18, 0)
        return start + (b["t"] - start) // step * step
    return key


def daily_key(trade_date: Callable[[int], dt.date]) -> Callable[[Bar], int]:
    return lambda b: date_ts(trade_date(b["t"]))


def week_key(b: Bar) -> int:
    """日 K（t = 日期 00:00 UTC）→ 那一週週一。"""
    d = dt.datetime.fromtimestamp(b["t"], UTC).date()
    return date_ts(d - dt.timedelta(days=d.weekday()))


# ---------------------------------------------------------------- 江波（轉折線）
def zigzag(bars: list[Bar], threshold: float) -> list[dict]:
    """用每根的高低點找轉折：從目前極值反向走到 threshold 點以上，才確認這個極值是轉折。

    回傳 [{t, p, kind:'H'|'L'}]；最後一點是還沒確認的極值（線畫到現在）。
    """
    if not bars or threshold <= 0:
        return []
    pts: list[dict] = []
    d = 0
    hi = {"t": bars[0]["t"], "p": bars[0]["h"]}
    lo = {"t": bars[0]["t"], "p": bars[0]["l"]}
    ext = None
    for b in bars[1:]:
        if d == 0:
            if b["h"] > hi["p"]:
                hi = {"t": b["t"], "p": b["h"]}
            if b["l"] < lo["p"]:
                lo = {"t": b["t"], "p": b["l"]}
            if hi["p"] - lo["p"] >= threshold:
                if lo["t"] <= hi["t"]:
                    pts.append({**lo, "kind": "L"})
                    d, ext = 1, dict(hi)
                else:
                    pts.append({**hi, "kind": "H"})
                    d, ext = -1, dict(lo)
        elif d == 1:
            if b["h"] > ext["p"]:
                ext = {"t": b["t"], "p": b["h"]}
            elif ext["p"] - b["l"] >= threshold:
                pts.append({**ext, "kind": "H"})
                d, ext = -1, {"t": b["t"], "p": b["l"]}
        else:
            if b["l"] < ext["p"]:
                ext = {"t": b["t"], "p": b["l"]}
            elif b["h"] - ext["p"] >= threshold:
                pts.append({**ext, "kind": "L"})
                d, ext = 1, {"t": b["t"], "p": b["h"]}
    if ext is not None:
        pts.append({**ext, "kind": "H" if d == 1 else "L"})
    out: list[dict] = []
    for p in pts:  # 時間要遞增（同一根 K 的高低點只留後面那個）
        if out and p["t"] <= out[-1]["t"]:
            out[-1] = p
            continue
        out.append(p)
    return out


# ---------------------------------------------------------------- 均線
def sma(values: list[float], n: int) -> list[float | None]:
    out: list[float | None] = []
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


# ---------------------------------------------------------------- 即時成交疊加（券商推送的 NQ）
def ticks_to_1m(store: dict[int, Bar], ticks: Iterable[dict]) -> None:
    """逐筆成交 {t: epoch 秒（可帶小數）, p: 價, v: 量} 併進 1 分 K（store 以分鐘開始時間為鍵）。
    同一分鐘裡要照時間順序送；收盤價取最後送到的那筆。"""
    for tk in ticks:
        t = int(tk["t"]) // 60 * 60
        p, v = float(tk["p"]), float(tk.get("v", 0) or 0)
        b = store.get(t)
        if b is None:
            store[t] = {"t": t, "o": p, "h": p, "l": p, "c": p, "v": v}
        else:
            b["h"], b["l"], b["c"] = max(b["h"], p), min(b["l"], p), p
            b["v"] += v


def overlay_realtime(base: list[Bar], m1: list[Bar], rt: list[Bar],
                     key: Callable[[Bar], int]) -> list[Bar]:
    """把即時 1 分 K（rt）疊到延遲的資料上。

    base：這個週期原本的 K（Yahoo，延遲）；m1：Yahoo 1 分 K；key：這個週期的聚合鍵。
    從即時資料開始的那一根起，用「Yahoo 1 分 K ∪ 即時 1 分 K（同一分鐘以即時為準）」重新聚合，
    之前的保留 base。"""
    if not rt:
        return base
    combined = {b["t"]: b for b in m1}
    combined.update({b["t"]: b for b in rt})
    cut = key(min(rt, key=lambda b: b["t"]))
    tail = [combined[t] for t in sorted(combined) if key(combined[t]) >= cut]
    return [b for b in base if b["t"] < cut] + merge(tail, key)


def basis_check(m1: list[Bar], rt: list[Bar]) -> float | None:
    """同一分鐘 Yahoo 和即時收盤價差的中位數；差很大代表兩邊的合約月份不同。"""
    y = {b["t"]: b["c"] for b in m1}
    diffs = sorted(b["c"] - y[b["t"]] for b in rt if b["t"] in y)
    if not diffs:
        return None
    return diffs[len(diffs) // 2]

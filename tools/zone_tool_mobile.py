"""區間工具・手機版（單一檔案，不需要其他檔、不需要裝套件）。

跟 tools/zone_tool.py 畫法完全一樣（測試會比對兩邊結果），只是把要用到的函式都收進這一個檔：
  - 最近 20 個交易日的 15 分 K（Yahoo 5 分 K 合成），轉折＝左右各 2 根的最高／最低；
  - 區間寬＝收盤 × 1.7%，1/4 寬度滑動，≥4 個轉折＝密集區；只列收盤上下 10% 內的。
  - 另外用 250 天 60 分 K 找長期密集區（≥8 個轉折），跟 20 天的不重疊才加，標「長」。
  - 再用約兩年 60 分 K 找「遠期」區間（≥8 個轉折），前兩種都沒蓋到才加，標「遠(參考)」：只看不出訊號、沒有停損。
  - 低於 50 元、套牢重（離半年高跌超過 25%，或半年成交量一半以上在收盤上方）的會標出來，盯盤時跳過；急漲股（5 日漲 ≥30% 或 3 天內 ≥2 個跳空）盯盤時會標出來，不跳過。

手機上怎麼跑：
  iPhone：App Store 裝「a-Shell」（免費），把這個檔放進去，輸入  python3 zone_tool_mobile.py
  Android：Google Play 裝「Pydroid 3」（免費），打開這個檔按執行。
  直接執行會問你要查哪幾檔（空白隔開，直接按 Enter＝沿用上次）；也可以  python3 zone_tool_mobile.py 2368 3105
跑完會在同一個資料夾寫出 zones.html（價格梯＋表格），並試著用瀏覽器打開。
盤中盯空單訊號：選 2，或  python3 zone_tool_mobile.py --watch 3026 3167
  09:00～11:00 每分鐘抓一次 5 分 K（App 要留在前景）。高週轉股用「二攻不過」進場：
  第一次收回區間下緣先響一聲「◎ 預備」，印出二攻的條件價位；二攻不過才響「★ 進場」，印出進場與停損。
  加 --first＝舊版：09:00～10:00 第一次收回下緣就進（週轉沒那麼高的股票用這個）。
僅供研究討論，不構成投資建議。
"""
from __future__ import annotations

import datetime as dt
import gzip
import html
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
import webbrowser
from typing import NamedTuple

UA = "Mozilla/5.0"
TZ = dt.timezone(dt.timedelta(hours=8))
HERE = os.path.dirname(os.path.abspath(__file__))
if not os.access(HERE, os.W_OK):  # 有些手機 App 從唯讀位置執行，就寫到目前資料夾
    HERE = os.getcwd()
DAYS, BAND, WIDTH, MIN_COUNT = 20, 0.10, 0.017, 4


class Bar(NamedTuple):
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0

    def time(self) -> dt.datetime:
        return dt.datetime.fromtimestamp(self.ts, TZ)


# ---------- 價位 ----------
def tick(p: float) -> float:
    """台股升降單位。"""
    for lim, t in ((10, 0.01), (50, 0.05), (100, 0.1), (500, 0.5), (1000, 1.0)):
        if p < lim:
            return t
    return 5.0


def ceil_tick(x: float) -> float:
    t = tick(x)
    return round(math.ceil(x / t - 1e-9) * t, 6)


def below_tick(x: float) -> float:
    """比 x 低的最高一檔（「收在 x 以下」＝收盤 ≤ 這個價）。"""
    t = tick(x - 1e-9)
    return round((math.ceil(x / t - 1e-9) - 1) * t, 6)


def shadow_tags(d, chg: float) -> tuple[bool, bool]:
    """前一天日 K d、漲幅 chg → (無上影線, 漲停沒鎖)。只是標記，不篩股票、不改訊號。
    無上影線：漲 3%～9.5%、收在當天最高（3～9.5% 組盲空 +0.67%（t 2.5，218 天）、二攻 +0.33%（t 1.2，82 筆））。
    漲停沒鎖：漲 ≥9.5% 但收在當天最高以下（56 天盲空 −0.82%，別盲空）。validation/2026-12-21_昨日上影線分組.md"""
    flat = d.high <= max(d.open, d.close) * (1 + 1e-9)
    return 0.03 <= chg < 0.095 and flat, chg >= 0.095 and not flat


def round_zone(lo: float, hi: float) -> tuple[float, float]:
    t = tick(lo)
    return round(int(lo / t + 1e-9) * t, 2), round(ceil_tick(hi), 2)


# ---------- K 線 ----------
def minute_of(b: Bar) -> int:
    t = b.time()
    return t.hour * 60 + t.minute - 9 * 60


def resample_day(day: list[Bar], minutes: int = 15) -> list[Bar]:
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


def by_day(bars: list[Bar]) -> list[list[Bar]]:
    days: dict = {}
    for b in bars:
        days.setdefault(b.time().date(), []).append(b)
    return [days[k] for k in sorted(days)]


def series_pivots(bars: list[Bar], k: int = 2) -> list[float]:
    out = []
    for i in range(k, len(bars) - k):
        win = bars[i - k:i + k + 1]
        if bars[i].high == max(b.high for b in win):
            out.append(bars[i].high)
        if bars[i].low == min(b.low for b in win):
            out.append(bars[i].low)
    return out


def collapse_flat(bars: list[Bar]) -> list[Bar]:
    """連續一字 K 棒（鎖漲停）只留第一根：最高＝最低、前一根已經碰到同一個價就跳過（同 sj_backtest.collapse_flat）。"""
    out: list[Bar] = []
    for b in bars:
        if not (out and b.high == b.low and (out[-1].high == b.high or out[-1].low == b.low)):
            out.append(b)
    return out


def recount(zones: list, bars: list[Bar]) -> list:
    """顯示用的轉折次數：鎖漲停的一字 K 只算一次。區間位置不變（使用者 12/24：2395 的 839 是新高，哪來的 21 次）。"""
    ps = series_pivots(collapse_flat(bars), 2)
    return [(z[0], z[1], sum(z[0] <= p <= z[1] for p in ps), *z[3:]) for z in zones]


def pick_zones(prices, width, lo_bound, hi_bound, keep, step_frac=0.25):
    step = width * step_frac
    cands = []
    x = lo_bound
    while x + width <= hi_bound + 1e-9:
        n = sum(1 for p in prices if x <= p <= x + width)
        if keep(n):
            cands.append((n, x))
        x += step
    cands.sort(key=lambda t: (-t[0], t[1]))
    used, out = [], []
    for n, a in cands:
        b_ = a + width
        if any(a < u_hi and b_ > u_lo for u_lo, u_hi in used):
            continue
        used.append((a, b_))
        out.append((a, b_, n))
    return out


LONG_DAYS, LONG_MIN, CONT_END = 250, 8, 265   # 長期區間：250 天 60 分 K、≥8 個轉折；13:25 以後是收盤競價


def overhead(daily: list[Bar], n: int = 120):
    h = daily[-n:]
    if len(h) < 60:
        return None
    c = h[-1].close
    vol = sum(b.volume for b in h) or 1
    return {"dd": c / max(b.high for b in h) - 1,
            "above": sum(b.volume for b in h if (b.high + b.low + b.close) / 3 > c) / vol}


def trapped(ov, max_dd: float = 0.25, max_above: float = 0.5) -> bool:
    """嚴重套牢／上方壓力太大：離 120 日高跌超過 25%，或半年成交量一半以上在收盤價上方。"""
    return ov is not None and (ov["dd"] < -max_dd or ov["above"] > max_above)


def surged(daily) -> bool:
    """急漲股：只標記、不篩掉（使用者 12/22 先說不列入，當晚改成列入、自己肉眼篩）：5 日漲 ≥30%，或最近 3 天有 ≥2 個跳空缺口（最低 > 前一天最高）。
    daily＝到昨天（訊號日前一天）為止的日 K。二攻停損率 34%，其他 25%（validation/2026-12-22_強勢股排除.md）。
    zone_tool.py 和 zone_tool_mobile.py 各有一份，要一起改。"""
    if len(daily) < 6:
        return False
    gaps = sum(daily[k].low > daily[k - 1].high for k in (-3, -2, -1))
    return daily[-1].close / daily[-6].close - 1 >= 0.30 or gaps >= 2


def long_past(bars60: list[Bar], days: int = LONG_DAYS) -> list[Bar]:
    return [b for d in by_day([b for b in bars60 if 0 <= minute_of(b) < CONT_END])[-days:] for b in d]


def long_zones(bars60: list[Bar], close: float, days: int = LONG_DAYS, width_pct: float = WIDTH,
               min_count: int = LONG_MIN):
    past = long_past(bars60, days)
    if len(past) < 50:
        return []
    piv = series_pivots(past, 2)
    w = close * width_pct
    return pick_zones(piv, w, min(b.low for b in past), max(b.high for b in past) + w / 4,
                      lambda n: n >= min_count)


FAR_DAYS = 500   # 遠期區間（參考，不出訊號）：60 分 K 用到約兩年（Yahoo 2y 抓得到的全部）


def far_zones(bars60: list[Bar], close: float, existing, days: int = FAR_DAYS, width_pct: float = WIDTH,
              min_count: int = LONG_MIN):
    """遠期區間（只當參考，不出訊號、不當停損）：約兩年 60 分 K，跟 existing（20 天／長期）不重疊的才留。"""
    return [(a, b, n) for a, b, n in long_zones(bars60, close, days, width_pct, min_count)
            if not any(a < y and b > x for x, y, *_ in existing)]


def merge_zones(short, long_):
    out = [(a, b, n, "20天") for a, b, n in short]
    out += [(a, b, n, "長期") for a, b, n in long_ if not any(a < y and b > x for x, y, _ in short)]
    return out


def build_zones(bars5: list[Bar], close: float, days: int = DAYS, band: float = BAND,
                width_pct: float = WIDTH, min_count: int = MIN_COUNT, bars60=None, far: bool = True) -> dict:
    ds = [resample_day(d, 15) for d in by_day(bars5)][-days:]
    past = [b for d in ds for b in d]
    lo_b, hi_b = close * (1 - band), close * (1 + band)
    out = {"close": close, "width": close * width_pct, "lo": lo_b, "hi": hi_b, "days": len(ds),
           "first": ds[0][0].time().date().isoformat() if ds else None, "zones": []}
    if len(past) < 5:
        return out
    piv = series_pivots(past, 2)
    w = close * width_pct
    dense = pick_zones(piv, w, min(b.low for b in past), max(b.high for b in past) + w / 4,
                       lambda n: n >= min_count)
    dense = merge_zones(recount(dense, past), recount(long_zones(bars60, close, width_pct=width_pct), long_past(bars60)) if bars60 else [])
    if bars60 and far:  # 遠期（兩年）只畫出來參考：沒有停損，不出訊號
        dense += [(a, b, n, "遠期") for a, b, n in recount(far_zones(bars60, close, dense, width_pct=width_pct), long_past(bars60, FAR_DAYS))]
    for a, b, n, src in dense:
        if b < lo_b or a > hi_b:
            continue
        zl, zh = round_zone(a, b)
        if src == "遠期":
            side = "上方" if a > close else "下方" if b < close else "收盤所在"
            stop, dist = None, (a / close - 1 if a > close else b / close - 1 if b < close else 0.0)
        elif a > close:
            side, stop, dist = "上方", round(zh + tick(zh), 2), a / close - 1
        elif b < close:
            side, stop, dist = "下方", round(zl - tick(zl - 1e-9), 2), b / close - 1
        else:
            side, stop, dist = "收盤所在", None, 0.0
        out["zones"].append({"lo": zl, "hi": zh, "n": n, "side": side, "stop": stop, "dist": dist, "src": src})
    out["zones"].sort(key=lambda z: -z["lo"])
    return out


# ---------- 盤中空單訊號（回測：validation/2026-12-17_user_zone_5m_playbook.md §7.4） ----------
SIG_FIRST, SIG_LAST = 0, 60       # 訊號時段：開盤後第 0～60 分鐘開始的 5 分 K（09:00～10:00）
SECOND_LAST = 120                 # 二攻不過（高週轉股的進場，§7.13）：訊號找到 11:00


def sessions(bars: list[Bar]) -> dict:
    out: dict = {}
    for b in bars:
        if 0 <= minute_of(b) < CONT_END:
            out.setdefault(b.time().date(), []).append(b)
    return {d: out[d] for d in sorted(out)}


def signal_past(bars5: list[Bar], today: dt.date, days: int = DAYS) -> list[Bar]:
    """today 以前最近 days 個完整交易日（排除一字漲跌停）的 15 分 K；不夠就空的。"""
    full = [v for d, v in sessions(bars5).items()
            if d < today and minute_of(v[-1]) >= CONT_END - 10 and max(b.high for b in v) != min(b.low for b in v)]
    return [b for v in full[-days:] for b in resample_day(v, 15)] if len(full) >= days else []


def signal_zones(bars5: list[Bar], today: dt.date, days: int = DAYS) -> list[tuple[float, float, int]]:
    """今天開盤前的密集區：today 以前最近 days 個完整交易日（排除一字漲跌停）的 15 分 K。跟回測的 daily_zones 一樣。"""
    past = signal_past(bars5, today, days)
    if len(past) < 5:
        return []
    piv = series_pivots(past, 2)
    return pick_zones(piv, past[-1].close * WIDTH, min(b.low for b in past), max(b.high for b in past),
                      lambda n: n >= MIN_COUNT)


def signal_zones_all(bars5: list[Bar], bars60: list[Bar], today: dt.date, prev_close: float):
    """訊號用的區間＝20 天的（同回測）＋長期 60 分 K 不重疊的（§7.6）。都只用今天以前的資料。"""
    z20 = signal_zones(bars5, today)
    zl = long_zones([b for b in bars60 if b.time().date() < today], prev_close) if bars60 else []
    return [(a, b, n) for a, b, n, _ in merge_zones(z20, zl)]


def short_signal(day: list[Bar], prev_close: float | None, zones, first_min: int = SIG_FIRST,
                 last_min: int = SIG_LAST):
    """回測的「區間反壓空」：前一根收在下緣以下、這根最高碰到下緣（到了）；還沒收過上緣就收回下緣以下 → 空。
    停損＝max(到了以來最高, 上緣)＋1 檔。只看 first_min～last_min 開始的 K 棒。回傳 (第幾根, 停損, 區間) 或 None。"""
    state: dict = {}
    for i, b in enumerate(day):
        m = minute_of(b)
        if m >= last_min:
            return None
        if m < first_min:
            continue
        ref = day[i - 1].close if i else (prev_close if prev_close is not None else b.open)
        for z, (lo, hi, *_) in enumerate(zones):
            if z not in state:
                if not (ref < lo <= b.high):
                    continue
                state[z] = b.high
            state[z] = max(state[z], b.high)
            if b.close > hi:
                del state[z]
            elif b.close < lo:
                ext = max(state.pop(z), hi)
                return i, ceil_tick(ext + tick(ext) * 0.5), (lo, hi)
    return None


def _second(day: list[Bar], prev_close: float | None, zones, mode: str, last_min: int):
    """和 zone_tactics.setup_second 的 RH／RN 同一套規則。回傳 (進場 or None, 預備中的區間 list)。
    進場＝(第幾根, 停損, (下緣, 上緣), 種類)；預備＝第一次收破下緣以後、還沒取消的區間，附一攻高、第一次收破那根的低點。"""
    st: dict = {}
    for i, b in enumerate(day):
        if minute_of(b) >= last_min:
            break
        ref = day[i - 1].close if i else (prev_close if prev_close is not None else b.open)
        for z, (lo, hi, *_) in enumerate(zones):
            w = hi - lo
            s_ = st.get(z)
            if s_ is None:
                if not (ref < lo <= b.high):
                    continue
                s_ = st[z] = {"ph": "in", "ext": b.high, "h1": None, "low1": None, "att": False, "i1": None}
            else:
                s_["ext"] = max(s_["ext"], b.high)
            if b.close > hi:
                del st[z]
                continue
            ref_s = max(s_["ext"], hi)
            stop = ceil_tick(ref_s + tick(ref_s) * 0.5)
            if s_["ph"] == "in":
                if b.close < lo:
                    s_.update(ph="out", h1=s_["ext"], low1=b.low, i1=i)
                continue
            if mode == "RH":
                if b.high >= lo:
                    if b.high > s_["h1"]:
                        del st[z]
                        continue
                    s_["att"] = True
                if s_["att"] and b.close < lo:
                    return (i, stop, (lo, hi), "脫離後二攻不過"), []
            else:
                if b.high >= lo:
                    del st[z]
                    continue
                if b.high >= lo - 0.5 * w and b.close >= s_["low1"]:
                    s_["att"] = True
                elif s_["att"] and b.close < s_["low1"]:
                    return (i, stop, (lo, hi), "下緣下二攻不過"), []
    pend = [dict(lo=zones[z][0], hi=zones[z][1], h1=v["h1"], low1=v["low1"], i1=v["i1"], ext=v["ext"])
            for z, v in st.items() if v["ph"] == "out"]
    return None, pend


def second_signal(day: list[Bar], prev_close: float | None, zones, last_min: int = SECOND_LAST):
    """高週轉股的進場（§7.13 的 RH＋RN）：碰進區間、第一次收回下緣以下先不做（＝預備）；
    之後 ① 又碰回區間、沒過一攻高、再收回下緣以下，或 ② 反彈到下緣下方半個寬內、沒碰回區間、再收破第一次那根的低點 → 空。
    停損＝max(碰進來以來最高, 上緣)＋1 檔。回傳 (進場 or None, 預備中的區間)。"""
    e1, p1 = _second(day, prev_close, zones, "RH", last_min)
    e2, p2 = _second(day, prev_close, zones, "RN", last_min)
    es = [e for e in (e1, e2) if e]
    if es:
        return min(es, key=lambda e: e[0]), []
    return None, p1


def parse_par_ban(d: dict) -> dict | None:
    """證交所「平盤下得融(借)券賣出之證券名單」→ {"all": 全面禁空中？, "codes": 今天不能在平盤下空的上市代號}；沒有資料回 None。
    全面＝一般股票（四碼、不是 0 開頭的 ETF）超過一半被標；平常只有前一天跌停的幾檔。"""
    rows = [(r[0].strip(), bool(r[4].strip())) for r in d.get("data") or [] if len(r) >= 5]
    st = [b for c, b in rows if len(c) == 4 and c[0] != "0"]
    return {"all": sum(st) * 2 > len(st), "codes": {c for c, b in rows if b}} if len(st) > 100 else None


def par_ban(day: dt.date) -> dict | None:
    """day 那天哪些不能在平盤下空；抓不到或還沒公布回 None。"""
    req = urllib.request.Request(f"https://www.twse.com.tw/rwd/zh/marginTrading/TWT92U?date={day:%Y%m%d}&response=json", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return parse_par_ban(json.loads(r.read()))
    except Exception:  # noqa: BLE001
        return None


def par_banned(ban: dict | None, sym: str) -> bool:
    """這檔今天能不能在平盤（昨收）以下空：查不到名單先當作不能；上櫃沒有名單，跟著上市的全面禁空走。"""
    return ban is None or ban["all"] and sym[:1] != "0" or sym.split(".")[0] in ban["codes"]


def par_room(lo: float, pc: float) -> bool:
    """禁空期間，做在下緣 lo 的二攻有沒有可能空得到：要收在下緣以下才成立，下緣的下一檔還在平盤以上才行。"""
    return below_tick(lo) >= pc - 1e-9


def watch(codes: list[str], poll: int = 30, first_min: int = SIG_FIRST, last_min: int | None = None,
          min_up: float = 0.03, second: bool = True) -> None:
    """盤中盯盤：每 poll 秒抓一次今天的 5 分 K，只用收完的 K 棒判斷；出現訊號就響鈴＋印出。
    second＝True（預設，高週轉股）：二攻不過才進場，第一次收回下緣先發「預備」；False：第一次收回下緣就進（舊版 Z）。"""
    if last_min is None:
        last_min = SECOND_LAST if second else SIG_LAST
    now = dt.datetime.now(TZ)
    today = now.date()
    print(("進場方式：二攻不過（高週轉股）。第一次收回下緣會先發「預備」，二攻不過才發「進場」。\n" if second else
           "進場方式：第一次收回下緣就進。\n") + f"盯盤 {len(codes)} 檔，訊號時段 {9 + first_min // 60:02d}:{first_min % 60:02d}～"
          f"{9 + last_min // 60:02d}:{last_min % 60:02d}（台北時間）。手機要保持 App 在前景。")
    ban = par_ban(today)
    if ban is None or ban["all"]:
        print("平盤下禁空中：平盤（昨收）以下的空單訊號不通知。" if ban else "查不到證交所的平盤下禁空名單，先當作禁空中：平盤（昨收）以下的空單訊號不通知。")
    plan = {}
    for c in codes:
        try:
            sym, b5, _ = get_data(c)
            d1 = chart(sym, "1y", "1d")
            b60 = chart(sym, "2y", "60m")
        except Exception as e:  # noqa: BLE001
            print(f"{c}：抓不到（{e}）")
            continue
        prev = [b for b in d1 if b.time().date() < today]
        if len(prev) < 2:
            print(f"{c}：日 K 不夠")
            continue
        pc, ppc = prev[-1].close, prev[-2].close
        chg = pc / ppc - 1
        ov = overhead(prev)
        if pc < 50 or trapped(ov):
            why = "股價低於 50" if pc < 50 else f"套牢重（離半年高 {ov['dd']:+.0%}、半年量 {ov['above']:.0%} 在上方）"
            print(f"{sym}：{why}，跳過")
            continue
        zs = signal_zones_all(b5, b60, today, pc)
        if chg < min_up:
            print(f"{sym}：昨天 {chg:+.1%}，沒漲 {min_up:.0%} 以上，回測條件不符，跳過（兩年回測：昨漲 1～3% 每筆是虧的）")
            continue
        if not zs:
            print(f"{sym}：沒有密集區，跳過")
            continue
        near = [z for z in sorted(zs) if z[1] > pc][:3]
        d = prev[-1]
        hc = d.high == d.low or (d.close - d.low) / (d.high - d.low) >= 0.95   # 收最高（漲停的只說漲停）
        nsh, lbrk = shadow_tags(d, chg)
        print(f"{sym}：昨收 {fp(pc)}（{chg:+.1%}{'，昨天漲停，優先' if chg >= 0.095 else '，昨天收最高，優先' if hc else ''}"
              f"{'，無上影線' if nsh else ''}{'，漲停沒鎖：別盲空' if lbrk else ''}{'，急漲股：停損率較高' if surged(prev) else ''}），上方的區 " +
              "、".join(f"{fp(round_zone(a, b)[0])}～{fp(round_zone(a, b)[1])}" for a, b, _ in near))
        plan[sym] = (pc, zs)
        time.sleep(1)
    done: set = set()
    warned: set = set()
    while plan and len(done) < len(plan):
        now = dt.datetime.now(TZ)
        mnow = now.hour * 60 + now.minute - 9 * 60
        if mnow >= last_min + 30:      # 萬一退回國際版（晚約 20 分鐘），多等一下才看得到最後一根
            break
        lag = []
        batch = tw_live_batch([s_ for s_ in plan if s_ not in done], now.timestamp())   # 一次抓全部（很輕）
        for sym, (pc, zs) in plan.items():
            if sym in done:
                continue
            live = batch.get(sym) or tw_live_5m(sym, now.timestamp())   # 先用 Yahoo 奇摩（即時）
            if live and live[0]:
                bars, t_data = live
                bars = [b for b in bars if b.time().date() == today]
            else:                                      # 抓不到才退回 Yahoo 國際版（台股晚約 20 分鐘）
                try:
                    bars = [b for b in chart(sym, "1d", "5m") if b.time().date() == today]
                except Exception:  # noqa: BLE001
                    continue
                t_data = LAST_TRADE.get(sym) or now.timestamp()
            # 只用已經收完的 K 棒：用資料的最新成交時間判斷（國際版晚約 20 分鐘，最新那根其實只有一兩分鐘的資料）；
            # 時間不在 5 分鐘整點上的那根是國際版的「進行中」K 棒，不用。
            closed = [b for b in bars if b.ts % 300 == 0 and b.ts + 300 <= t_data + 5]
            lag.append(now.timestamp() - t_data)
            if second:
                hit, pend = second_signal(closed, pc, zs, last_min)
                if par_banned(ban, sym):                   # 平盤下不能空：這種訊號和預備都不通知
                    pend = [p_ for p_ in pend if par_room(p_["lo"], pc)]
                    if hit and closed[hit[0]].close < pc - 1e-9:
                        done.add(sym)
                        hit = None
                for p_ in pend:
                    key = (sym, p_["lo"])
                    if key in warned:
                        continue
                    warned.add(key)
                    lo, hi, h1, low1 = p_["lo"], p_["hi"], p_["h1"], p_["low1"]
                    w = hi - lo
                    ref_s = max(p_["ext"], hi)
                    print(f"\a\n◎ {now:%H:%M:%S} {sym} 預備：{closed[p_['i1']].time():%H:%M} 那根第一次收回區間下緣"
                          f"（區間 {fp(ceil_tick(lo))}～{fp(below_tick(hi))}，一攻高 {fp(h1)}）。先不進，盯二攻：\n"
                          f"   ① 反彈碰到 {fp(ceil_tick(lo))} 以上、最高不超過 {fp(h1)}，5 分 K 再收在 {fp(below_tick(lo))} 以下 → 進\n"
                          f"   ② 反彈到 {fp(ceil_tick(lo - 0.5 * w))}～{fp(below_tick(lo))}（沒碰到 {fp(ceil_tick(lo))}），"
                          f"5 分 K 收在 {fp(below_tick(low1))} 以下 → 進\n"
                          f"   盤中超過 {fp(h1)}（只取消 ①）或 5 分 K 收在 {fp(ceil_tick(hi))} 以上＝取消。"
                          f"停損（目前）{fp(ceil_tick(ref_s + tick(ref_s) * 0.5))}\n")
                if hit:
                    i, stop, (lo, hi), kind = hit
                    b = closed[i]
                    done.add(sym)
                    print(f"\a\n★ {now:%H:%M:%S} {sym} 進場（{kind}）：{b.time():%H:%M} 那根收 {fp(b.close)}"
                          f"（區間 {fp(lo)}～{fp(hi)}）→ 下一根開盤空，停損 {fp(stop)}，抱到 13:20\n")
            else:
                hit = short_signal(closed, pc, zs, first_min, last_min)
                if hit and par_banned(ban, sym) and closed[hit[0]].close < pc - 1e-9:
                    done.add(sym)
                    hit = None
                if hit:
                    i, stop, (lo, hi) = hit
                    b = closed[i]
                    done.add(sym)
                    print(f"\a\n★ {now:%H:%M:%S} {sym} 空單訊號：{b.time():%H:%M} 那根收 {fp(b.close)} 收回下緣 {fp(lo)}"
                          f"（區間 {fp(lo)}～{fp(hi)}）→ 下一根開盤空，停損 {fp(stop)}，抱到 13:20\n")
            time.sleep(0.5)
        if lag:
            lg = max(0, max(lag)) / 60
            print(f"{now:%H:%M:%S} 掃描完，資料最慢的一檔比現在晚 {lg:.0f} 分鐘" + ("（Yahoo 奇摩抓不到，用了國際版：通知會晚這麼多，進場請看券商即時圖）" if lg >= 3 else "（即時）"))
        time.sleep(poll)
    print("訊號時段結束。" if plan else "沒有可以盯的股票。")


# ---------- 抓資料 ----------
def _get(url: str, tries: int = 3) -> bytes:
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                return gzip.decompress(body) if r.headers.get("Content-Encoding") == "gzip" else body
        except Exception:  # noqa: BLE001
            if k == tries - 1:
                raise
            time.sleep(3 * (k + 1))
    return b""


LAST_TRADE: dict = {}   # 代號 → Yahoo 最新成交時間（meta.regularMarketTime；台股盤中約晚 20 分鐘）


def chart(sym: str, range_: str, interval: str) -> list[Bar]:
    q = urllib.parse.urlencode({"range": range_, "interval": interval})
    last = None
    for host in ("query1", "query2"):
        try:
            d = json.loads(_get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}?{q}", 2))
            break
        except Exception as e:  # noqa: BLE001
            last = e
    else:
        raise RuntimeError(last)
    r = (d.get("chart", {}).get("result") or [None])[0]
    if not r:
        return []
    LAST_TRADE[sym] = (r.get("meta") or {}).get("regularMarketTime")
    qt = r["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(r.get("timestamp") or []):
        o, h, l, c = qt["open"][i], qt["high"][i], qt["low"][i], qt["close"][i]
        if None not in (o, h, l, c):
            out.append(Bar(t, float(o), float(h), float(l), float(c), float((qt.get("volume") or [0] * (i + 1))[i] or 0)))
    return out


def _bucket_5m(o: dict, now_ts: float | None = None) -> tuple[list[Bar], float]:
    """Yahoo 奇摩的當天 1 分 K（{meta, timestamp, indicators}）合成 5 分 K。
    1 分 K 的時間標的是「那一分鐘結束」（標 09:01 的是 09:00～09:01），成交量單位是張。
    回傳（5 分 K，開始時間在 5 分鐘整點上；資料時間＝min(現在, 最新成交時間)）。"""
    q = o["indicators"]["quote"][0]
    now_ts = now_ts or time.time()
    t_data = min(now_ts, float((o.get("meta") or {}).get("regularMarketTime") or now_ts))
    buck: dict[int, list] = {}
    for i, t in enumerate(o.get("timestamp") or []):
        op, hi, lo, cl = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (op, hi, lo, cl):
            continue
        st = t - 60
        b0 = st - st % 300
        v = float(q["volume"][i] or 0) * 1000
        if b0 not in buck:
            buck[b0] = [float(op), float(hi), float(lo), float(cl), v]
        else:
            x = buck[b0]
            x[1], x[2], x[3], x[4] = max(x[1], hi), min(x[2], lo), float(cl), x[4] + v
    return [Bar(t, *x) for t, x in sorted(buck.items())], t_data


TW_CHART = ("https://tw.stock.yahoo.com/_td-stock/api/resource/FinanceChartService.ApacLibraCharts;"
            "symbols={};type=tick?lang=zh-Hant-TW&region=TW&site=finance&returnMeta=true")


def tw_live_batch(syms: list[str], now_ts: float | None = None, chunk: int = 10) -> dict:
    """Yahoo 奇摩的圖表資料（JSON，和報價頁內嵌的是同一份 1 分 K）：一次抓好幾檔，每檔壓縮後約 1.5 KB
    （報價頁整頁約 320 KB）。回傳 {代號: (今天的 5 分 K, 資料時間)}，抓不到的代號不在裡面。"""
    out: dict = {}
    for k in range(0, len(syms), chunk):
        part = syms[k:k + chunk]
        q = urllib.parse.quote(json.dumps(part, separators=(",", ":")), safe="")
        try:
            d = json.loads(_get(TW_CHART.format(q), 2))
        except Exception:  # noqa: BLE001
            continue
        for x in d.get("data") or []:
            try:
                ch = x["chart"]
                if (ch.get("meta") or {}).get("symbol", x.get("symbol")) not in part:
                    continue
                out[ch["meta"]["symbol"]] = _bucket_5m(ch, now_ts)
            except (KeyError, TypeError, IndexError):
                continue
    return out


def tw_live_5m(sym: str, now_ts: float | None = None) -> tuple[list[Bar], float] | None:
    """Yahoo 奇摩股市（tw.stock.yahoo.com）的當天 1 分 K（即時，約晚十幾秒），合成 5 分 K。
    先用圖表 JSON（tw_live_batch，很輕），抓不到再用報價頁內嵌的資料（整頁約 320 KB）。
    回傳（今天的 5 分 K，開始時間在 5 分鐘整點上；資料時間＝min(現在, 最新成交時間)），抓不到回 None。"""
    got = tw_live_batch([sym], now_ts).get(sym)
    if got and got[0]:
        return got
    try:
        s = _get(f"https://tw.stock.yahoo.com/quote/{sym}", 2).decode("utf-8", "replace")
        k = s.find('"libra":{"' + sym + '":')
        k = s.find("{", k + 10) if k >= 0 else s.rfind('{"meta":', 0, s.index('"timestamp":['))
        o, _ = json.JSONDecoder().raw_decode(s[k:])
        if (o.get("meta") or {}).get("symbol", sym) != sym:
            return None
        return _bucket_5m(o, now_ts)
    except Exception:  # noqa: BLE001
        return None


def get_data(code: str):
    syms = [code] if "." in code else [f"{code}.TW", f"{code}.TWO"]
    for s in syms:
        try:
            b5, d1 = chart(s, "60d", "5m"), chart(s, "5d", "1d")
        except Exception:  # noqa: BLE001
            continue
        if b5 and d1:
            close = d1[-1].close if d1[-1].time().date() == b5[-1].time().date() else b5[-1].close
            return s, b5, close
    raise RuntimeError(f"{code}：Yahoo 抓不到（代號對嗎？網路通嗎？）")


def stock_name(sym: str) -> str | None:
    try:
        s = _get(f"https://tw.stock.yahoo.com/quote/{sym}/profile", 1).decode("utf-8", "ignore")
    except Exception:  # noqa: BLE001
        return None
    i = s.find('"symbolName":"')
    return s[i + 14:s.index('"', i + 14)] if i >= 0 else None


# ---------- 輸出 ----------
def fp(x: float) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".")


def text_report(title: str, r: dict) -> str:
    """手機螢幕窄，一行一區。"""
    lines = [f"■ {title}  收 {fp(r['close'])}", f"  ±10%：{fp(r['lo'])}～{fp(r['hi'])}"]
    if not r["zones"]:
        lines.append("  ±10% 裡沒有密集區")
    shown = False
    for z in r["zones"]:
        if not shown and z["side"] == "下方":
            lines.append(f"  ---- 收盤 {fp(r['close'])} ----")
            shown = True
        tag = {"上方": "上壓", "下方": "下撐", "收盤所在": "收在"}[z["side"]]
        stop = f" 停{fp(z['stop'])}" if z["stop"] else ""
        src = {"長期": "長", "遠期": "遠(參考)"}.get(z.get("src"), "")
        lines.append(f"  {tag}{src} {fp(z['lo'])}～{fp(z['hi'])} ×{z['n']} {z['dist']:+.1%}{stop}")
    if not shown:
        lines.append(f"  ---- 收盤 {fp(r['close'])} ----")
    return "\n".join(lines)


def html_report(items) -> str:
    now = dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    cards = []
    for title, r in items:
        rows, shown = [], False
        for z in r["zones"]:
            if not shown and z["side"] == "下方":
                rows.append(f'<div class="cl">收盤 {fp(r["close"])}</div>')
                shown = True
            cls = {"上方": "up", "下方": "dn"}.get(z["side"], "in")
            name = {"上方": "上方反壓", "下方": "下方支撐", "收盤所在": "收盤在內"}[z["side"]] + \
                {"長期": "（長期）", "遠期": "（遠期・參考，不出訊號）"}.get(z.get("src"), "")
            dist = "－" if z["side"] == "收盤所在" else f'{z["dist"]:+.1%}'
            stop = f'停損 {fp(z["stop"])}' if z["stop"] else ""
            rows.append(f'<div class="z {cls}"><b>{name}</b><span>{fp(z["lo"])}～{fp(z["hi"])}</span>'
                        f'<i>轉折 {z["n"]}</i><span>{dist}</span><i>{stop}</i></div>')
        if not shown:
            rows.append(f'<div class="cl">收盤 {fp(r["close"])}</div>')
        if not r["zones"]:
            rows.insert(0, '<p class="m">±10% 裡沒有密集區</p>')
        cards.append(f'<section><h2>{html.escape(title)}</h2>{"".join(rows)}'
                     f'<p class="m">±10%：{fp(r["lo"])}～{fp(r["hi"])}｜{r["days"]} 天 15 分 K（{r["first"]} 起）</p></section>')
    return f"""<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>區間 {now}</title>
<style>:root{{color-scheme:light dark}}body{{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:640px;padding:12px}}
h1{{font-size:22px;margin:4px 0}}h2{{font-size:18px;margin:0 0 6px}}section{{border:1px solid #8885;border-radius:12px;padding:10px 12px;margin:12px 0}}
.z{{display:grid;grid-template-columns:4.6em 1fr auto 4em;gap:6px;align-items:center;padding:5px 8px;margin:3px 0;border-left:5px solid #8886;border-radius:4px;font-variant-numeric:tabular-nums}}
.z i{{font-style:normal;color:#888;font-size:14px}}.z i:last-child{{grid-column:2/-1}}.z i:last-child:empty{{display:none}}
.up{{border-color:#e5333b}}.dn{{border-color:#16a34a}}.in{{border-color:#2580e6;background:#2580e622}}
.cl{{border-top:2px dashed currentColor;margin:6px 0;padding-top:2px;font-weight:700}}.m{{color:#888;font-size:14px}}</style>
<h1>區間 {now}</h1><p class="m">紅＝上方反壓（空單停損＝上緣＋1 檔）　綠＝下方支撐（多單停損＝下緣−1 檔）　藍＝收盤在內。
回測只驗過「上方反壓、碰進來收回下緣再空」；下方支撐做多在回測期間是虧的，只當參考。</p>
{''.join(cards)}<p class="m">僅供研究討論，不構成投資建議。</p></html>"""


def _ask_mode() -> str:
    try:
        return input("1＝查區間　2＝盤中盯空單（二攻不過，09:00～11:00）　選 1 或 2（Enter＝1）：").strip() or "1"
    except EOFError:
        return "1"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    last_f = os.path.join(HERE, "zone_last.txt")
    codes = [a for a in argv if not a.startswith("-")]
    if "--watch" in argv or (not codes and _ask_mode() == "2"):
        if not codes:
            last = open(last_f, encoding="utf-8").read().split() if os.path.exists(last_f) else []
            codes = input(f"要盯哪幾檔？{'（Enter＝上次：' + ' '.join(last) + '）' if last else ''}：").split() or last
        if codes:
            with open(last_f, "w", encoding="utf-8") as f:
                f.write(" ".join(codes))
            watch(codes, second="--first" not in argv)
        print("僅供研究討論，不構成投資建議。")
        return
    if not codes:
        last = open(last_f, encoding="utf-8").read().split() if os.path.exists(last_f) else []
        hint = f"（Enter＝沿用上次：{' '.join(last)}）" if last else ""
        try:
            codes = input(f"要查哪幾檔？空白隔開{hint}：").split() or last
        except EOFError:
            codes = last
    if not codes:
        print("沒有輸入代號。")
        return
    with open(last_f, "w", encoding="utf-8") as f:
        f.write(" ".join(codes))
    items = []
    for i, c in enumerate(codes):
        if i:
            time.sleep(1)  # Yahoo 會限流，一次一檔
        try:
            sym, b5, close = get_data(c)
        except RuntimeError as e:
            print(e)
            continue
        try:
            b60, d1 = chart(sym, "2y", "60m"), chart(sym, "1y", "1d")
        except Exception:  # noqa: BLE001
            b60, d1 = None, []
        r = build_zones(b5, close, bars60=b60)
        nm = stock_name(sym)
        title = f"{sym.split('.')[0]} {nm}" if nm else sym
        ov = overhead(d1) if d1 else None
        if close < 50:
            title += "（低於 50 元，名單不收）"
        elif trapped(ov):
            title += f"（套牢重：離半年高 {ov['dd']:+.0%}、半年量 {ov['above']:.0%} 在上方，名單不收）"
        items.append((title, r))
        print(text_report(title, r))
        print()
    if items:
        out = os.path.join(HERE, "zones.html")
        with open(out, "w", encoding="utf-8") as f:
            f.write(html_report(items))
        print("已寫出", out)
        if "--no-open" not in argv:
            try:
                webbrowser.open("file://" + out)
            except Exception:  # noqa: BLE001
                pass
    print("僅供研究討論，不構成投資建議。")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:      # Ctrl-C 正常結束（a-Shell 裡 Python 被硬中斷，下一次執行可能閃退）
        print("\n已停止。a-Shell 要換股票重盯：建議先把 a-Shell 從背景完全關掉再打開。")

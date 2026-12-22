"""開低後的「二站」做多（使用者 12/22：反過來，不限前一天漲跌，開低超過 1% 之後的二站做多有沒有正期望值）。

二站＝把二攻（zone_tactics.setup_second 的 RH、RN，哪個先成立做哪個）上下倒過來，直接用同一段程式跑「價格取負號」的 K 棒：
  從上面碰進密集區 → 第一次收回上緣以上（一站，不做）→ 再回測沒破一站低（RH），或沒碰回區間、再收過一站高（RN）→ 下一根開盤買。
  收破下緣＝支撐破了，取消。訊號 11:00 以前。停損＝min(碰進來以來最低, 下緣)−1 檔，盤中碰到就出；沒停損 13:20 那根收盤出。
開低＝當天第一根開盤 ÷ 昨收 − 1。成本 0.435%（多單的證交稅收在出場那邊）。
選股＝當時的全市場名單（pit_lists.csv 名單 A），≥50 元；「非套牢」另外分（名單的非套牢條件是替放空設的，兩種都列）。
用法：python tools/long_second_study.py --out <報告> [--cache data/raw/long_rows.pkl]
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import os
import pickle
import sys
from bisect import bisect_left, bisect_right
from dataclasses import replace
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import sj_backtest as B  # noqa: E402
import vwap_study as V  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402
from daily_zone_study import _half, features  # noqa: E402
from market_data import Bar, load  # noqa: E402

EPOCH = dt.date(1970, 1, 1).toordinal()

RULES = (("long", "二站做多（RH、RN 先成立的）"), ("lH", "　其中 RH 先成立"), ("lN", "　其中 RN 先成立"),
         ("nostop", "二站做多，不設停損"), ("blind", "對照：09:05 盲多（同一批股票日）"),
         ("blindS", "對照：09:05 盲多（只算有二站的日子）"))


def floor_tick(x: float) -> float:
    t = I.tick(x)
    return round(math.floor(x / t + 1e-9) * t, 6)


def flip(c):
    """整天的價格取負號：高低互換，做多變做空。"""
    bars = [replace(b, open=-b.open, high=-b.low, low=-b.high, close=-b.close) for b in c.bars]
    return replace(c, bars=bars, prev_close=None if c.prev_close is None else -c.prev_close)


def setup_long(c, zs, mode: str, last_min: int = 120):
    """setup_second 的鏡像。檔位函式只在這裡換成原樣傳回，停損最後才用真實價格往下取 1 檔。"""
    keep = T.ceil_tick, T.tick
    T.ceil_tick, T.tick = (lambda x: x), (lambda x: 0.0)
    try:
        e = T.setup_second(flip(c), [(-z[1], -z[0]) for z in zs], mode, last_min)
    finally:
        T.ceil_tick, T.tick = keep
    if e is None:
        return None
    ref = -e.stop
    return replace(e, side=1, stop=floor_tick(ref - I.tick(ref) * 0.5), level=-e.level)


def day_long(c, zs) -> dict:
    d = c.bars
    if len(d) < 3:
        return {}
    out = {"blind": Z.net_ret(d[1].open, d[-1].close, 1)}
    e = B._first(setup_long(c, zs, "RH"), setup_long(c, zs, "RN"))
    t = T.trade(c, e) if e else None
    if t:
        out["long"] = t["ret"]
        out["lH" if e.setup == "S2H" else "lN"] = t["ret"]
        out["nostop"] = Z.net_ret(t["entry"], d[-1].close, 1)
        out["blindS"] = out["blind"]
        out["_"] = {"why": t["why"], "px": t["entry"] / c.prev_close - 1, "risk": 1 - t["stop"] / t["entry"]}
    return out


def _day_min(b) -> tuple[int, int]:
    """(台北日期序號, 開盤後第幾分鐘)，直接用秒數算；和 intraday.minute_of 同值，快很多。"""
    x = b.ts + 8 * 3600
    return x // 86400, x % 86400 // 60 - I.OPEN_MIN


class _Zones:
    """整檔的轉折點只算一次，每天用切片取。結果和 intraday.zones_from_bars（密集）、zone_tool.long_zones 完全一樣：
    轉折只看左右各 2 根，所以一段 [a, b) 的轉折＝整串轉折裡落在 [a+2, b−2) 的。"""

    def __init__(self, days: list):
        self.start = [0]
        for d in days:
            self.start.append(self.start[-1] + len(d))
        flat = [b for d in days for b in d]
        piv = I.series_pivots(flat, 2)
        self.ix, self.px = [p[0] for p in piv], [p[1] for p in piv]
        self.lo, self.hi = [min(b.low for b in d) for d in days], [max(b.high for b in d) for d in days]
        self.last = [d[-1].close for d in days]

    def pick(self, a: int, b: int, width: float, extra: float, min_count: int):
        """第 a～b−1 天。沒有轉折回 None。"""
        i0, i1 = bisect_left(self.ix, self.start[a] + 2), bisect_left(self.ix, self.start[b] - 2)
        ps = sorted(self.px[i0:i1])
        if not ps:
            return None
        x, hi = min(self.lo[a:b]), max(self.hi[a:b]) + extra
        cands = []
        while x + width <= hi + 1e-9:
            n = bisect_right(ps, x + width) - bisect_left(ps, x)
            if n >= min_count:
                cands.append((n, x))
            x += width * 0.25
        cands.sort(key=lambda t: (-t[0], t[1]))
        out = []
        for n, y in cands:
            if not any(y < v and y + width > u for u, v, _ in out):
                out.append((y, y + width, n))
        return out


def collect_one(job: tuple) -> list[dict]:
    path, daily_path, sym, end, udays, fn = job
    e_no = end.toordinal() - EPOCH
    raw, sess = {}, {}
    for b in load(path):
        d, m = _day_min(b)
        if d <= e_no:
            raw.setdefault(d, []).append(b)
            if 0 <= m < I.CONT_END:
                sess.setdefault(d, []).append(b)
    if not raw:
        return []
    to_date = lambda d: dt.date.fromordinal(d + EPOCH)                            # noqa: E731
    rd = {to_date(d): (Bar(v[0].ts, v[0].open, max(b.high for b in v), min(b.low for b in v), v[-1].close,
                           sum(b.volume for b in v) * 1000), _day_min(v[-1])[1] >= I.CONT_END) for d, v in sorted(raw.items())}
    daily, _ = B.fix_daily([b for b in load(daily_path) if b.time(8).date() <= end], rd)
    didx = {b.time(8).date(): i for i, b in enumerate(daily)}
    full = [(d, v) for d, v in sorted(sess.items()) if _day_min(v[-1])[1] >= I.CONT_END - 10
            and max(b.high for b in v) != min(b.low for b in v)]                  # 同 build_ctxs：沒收完、一字鎖死的不要
    z15 = _Zones([I.resample_day(v, 15) for _, v in full])
    rk = sorted(raw)
    z60 = _Zones([I.resample_day(raw[d], 60) for d in rk])
    rows = []
    for k, (d, v) in enumerate(full):
        day = to_date(d)
        i = didx.get(day)
        if k < 20 or i is None or i < 121 or daily[i - 1].time(8).date() not in udays:
            continue
        h = daily[i - 120:i]
        pc = h[-1].close
        if pc < 50:
            continue
        short = z15.pick(k - 20, k, z15.last[k - 1] * 0.017, 0.0, 4)
        if short is None:
            continue
        j = bisect_left(rk, d)
        j0 = max(0, j - ZT.LONG_DAYS)
        w = pc * 0.017
        long_ = (z60.pick(j0, j, w, w / 4, ZT.LONG_MIN) or []) if z60.start[j] - z60.start[j0] >= 50 else []
        rows.append({"day": day, "sym": sym, "prev": pc / daily[i - 2].close - 1, "gap": v[0].open / pc - 1,
                     "trap": ZT.trapped(ZT.overhead(h)),
                     "r": fn(I.DayCtx(day, v, pc, hist=h), ZT.merge_zones(short, long_))})
        if fn is not day_long:
            rows[-1].update(features(daily, i), h=[(b.open, b.high, b.low, b.close) for b in h[-7:]],
                            top=max(b.high for b in h[:-1]))
    return rows


def collect(sj: str, daily_dir: str, end: dt.date, universe: set, jobs: int = 1, fn=day_long) -> list[dict]:
    """fn(c, zs) → 當天結果；要放在模組最外層（多行程要能傳）。不是 day_long 時另附 features 和前 7 根日 K。"""
    by: dict = {}
    for d, s in universe:
        by.setdefault(s, set()).add(d)
    todo = []
    for f in sorted(f for f in os.listdir(sj) if f.endswith("_5m_sj.json")):
        sym = f[:-len("_5m_sj.json")]
        p = os.path.join(daily_dir, f"{sym}_1d_5y.json")
        if sym in by and os.path.exists(p):
            todo.append((os.path.join(sj, f), p, sym, end, by[sym], fn))
    if jobs <= 1:
        return [r for t in todo for r in collect_one(t)]
    with Pool(jobs) as pool:
        return [r for rs in pool.imap(collect_one, todo, chunksize=4) for r in rs]


def _vs(rs: list, a: str, b: str) -> str:
    by: dict = {}
    for r in rs:
        if a in r["r"] and b in r["r"]:
            by.setdefault(r["day"], []).append(r["r"][a] - r["r"][b])
    mu, t, n, _ = I.cluster_mean_t(by)
    return f"{mu:+.2%}（{t:.1f}）" if n >= 10 else "—"


def _tab(groups: list, first: str) -> list[str]:
    o = [f"| {first} | 股票日 | 二站筆數 | 二站每筆淨（t） | 勝率 | 被停損 | 最差一筆 | 同日 09:05 盲多 | 二站−盲多（配對 t） | 全部股票日盲多（t） |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for nm, rs in groups:
        s, b, bs = V._stats(rs, "long"), V._stats(rs, "blind"), V._stats(rs, "blindS")
        w = [r["r"]["_"]["why"] == "stop" for r in rs if "_" in r["r"]]
        o.append(f"| {nm} | {len(rs)} | {s[0]} | {s[1]} | {s[3]} | {sum(w) / len(w) if w else 0:.0%} | {s[4]} | {bs[1]} | {_vs(rs, 'long', 'blindS')} | {b[1]} |")
    return o + [""]


def report(rows: list) -> str:
    days = sorted({r["day"] for r in rows})
    main_ = [r for r in rows if r["gap"] < -0.01]
    nt = [r for r in main_ if not r["trap"]]
    o = ["#### 開低超過 1% 後的二站做多（使用者 12/22）", "",
         f"期間 {days[0]}～{days[-1]}（{len(days)} 天），{len({r['sym'] for r in rows})} 檔，名單 A＋≥50 元共 {len(rows)} 個股票日。規則見 tools/long_second_study.py 開頭。", ""]
    for nm, rs in (("開低 >1%，不限前一天漲跌、不管套牢", main_), ("開低 >1%，非套牢", nt)):
        o += [f"**{nm}**（{len(rs)} 個股票日）", "", "| 規則 | 筆數 | 每筆淨（t） | 2026-09-20 以前 | 勝率 | 最差一筆 | 累積 | 最大回落 |", "|---|---|---|---|---|---|---|---|"]
        o += [f"| {lab} | " + " | ".join(V._stats(rs, k)) + " |" for k, lab in RULES] + [""]
    g = lambda a, b: [r for r in rows if a <= r["gap"] < b]                       # noqa: E731
    o += ["**依開盤跳空幅度**", ""] + _tab([("開低 >5%", g(-1, -.05)), ("開低 3～5%", g(-.05, -.03)), ("開低 2～3%", g(-.03, -.02)),
                                  ("開低 1～2%", g(-.02, -.01)), ("對照：−1%～+1%", g(-.01, .01)), ("對照：開高 ≥1%", g(.01, 1))], "開盤")
    p = lambda a, b: [r for r in main_ if a <= r["prev"] < b]                     # noqa: E731
    o += ["**開低 >1%：依前一天漲跌**", ""] + _tab([("昨跌 >5%", p(-1, -.05)), ("昨跌 1～5%", p(-.05, -.01)), ("−1%～+3%", p(-.01, .03)),
                                          ("昨漲 3～9.5%", p(.03, .095)), ("昨漲 ≥9.5%（漲停）", p(.095, 1))], "前一天")
    q = lambda a, b: [r for r in rows if "_" in r["r"] and a <= r["r"]["_"]["px"] < b]   # noqa: E731
    o += ["**另一種讀法：不看開盤，看二站進場那一刻的價格離昨收多少**", ""] + _tab(
        [("進場價低於昨收 1% 以上（全部）", q(-1, -.01)), ("低 5% 以上", q(-1, -.05)), ("低 3～5%", q(-.05, -.03)), ("低 1～3%", q(-.03, -.01))], "進場價")
    halves = sorted({_half(r["day"]) for r in rows}, key=lambda x: (x[:4], x[4] != "上"))
    o += ["**開低 >1%：每半年**", ""] + _tab([(h, [r for r in main_ if _half(r["day"]) == h]) for h in halves], "期間")
    by: dict = {}
    for r in main_:
        if "long" in r["r"]:
            by.setdefault(r["day"], []).append(r["r"]["long"])
    top = sorted(by, key=lambda d: -sum(by[d]))[:5]
    rest = {d: v for d, v in by.items() if d not in top}
    mu, t, n, _ = I.cluster_mean_t(rest)
    o += [f"集中度：{len(by)} 天有訊號；拿掉貢獻最大的 5 天（" + "、".join(f"{d}：{len(by[d])} 筆 {sum(by[d]):+.1%}" for d in top)
          + f"）後，每筆 {mu:+.2%}（t {t:.1f}，{n} 筆）。", ""]
    mu, t, n, g_ = I.cluster_mean_t({d: [sum(v) / len(v)] for d, v in by.items()})
    o += [f"每天等權（同一天的訊號先平均成一筆）：{mu:+.2%}（t {t:.1f}，{g_} 天）。", ""]
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sj", default=f"{B.ROOT}/data/raw/sj5m")
    ap.add_argument("--daily", default=f"{B.ROOT}/data/raw/daily5y")
    ap.add_argument("--universe", default=f"{B.ROOT}/data/universe/pit_lists.csv")
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--cache")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cache and os.path.exists(a.cache):
        rows = pickle.load(open(a.cache, "rb"))
    else:
        rows = collect(a.sj, a.daily, dt.date.fromisoformat(a.end), B.load_universe(a.universe, "A"), a.jobs)
        if a.cache:
            pickle.dump(rows, open(a.cache, "wb"))
    open(a.out, "w", encoding="utf-8").write(report(rows) + "\n")


if __name__ == "__main__":
    main()

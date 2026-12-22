"""長紅突破後高檔橫盤、留長上影線，之後 1～3 天會不會噴（使用者 12/22 截圖：右邊倒數第二根那種）。

收盤後就知道的條件（T＝訊號那天）：
  1. 長紅：T 的 3～8 天前有一根收盤漲 ≥4%、收紅、收盤站上 20 日和 60 日均線（取最近的一根）
  2. 守住：長紅之後到 T，每天收盤都 ≥ 長紅實體的一半（(開＋收)÷2），而且離長紅收盤不超過 +12%（還在橫盤、沒噴）
  3. 長上影：T 的上影線 > 振幅 1/2 且 ≥ 股價 2%，實體 ≤ 振幅 35%（紅、綠 K 都算；另外分）
  4. 均線：10 日 > 20 日，收盤在 20 日、60 日之上
噴＝之後 3 天內有任何一天收盤漲 ≥5%；崩＝有任何一天收盤跌 ≥5%。
報酬＝T 收盤買、T+1／T+2／T+3 收盤賣；T+1 開盤買、T+3 收盤賣；3 天內過 T 的最高＋1 檔才買、T+3 收盤賣。
成本 0.585%（手續費 0.1425%×2＋證交稅 0.3%，抱過夜不能用當沖稅率）。
樣本：hot＝T 前 8 天內（含 T）進過當時全市場名單 A（沒有事後挑股）；all＝daily5y 全部股票 5 年（現在還熱門的股票，有存活者偏差，只看「和同一天其他股票的差」）。
兩份都要 T 收 ≥50 元、20 日均量 ≥1,000 張。
用法：python tools/shadow_swing_study.py --out <報告>
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import sj_backtest as B  # noqa: E402
from daily_zone_study import _half, limit_up  # noqa: E402
from market_data import load  # noqa: E402

COST = 0.00585
RET = (("c1", "抱 1 天"), ("c2", "抱 2 天"), ("c3", "抱 3 天"), ("o3", "隔天開盤買、第 3 天收"), ("b3", "過上影線高點才買、第 3 天收"))


def impulse(d: list, i: int, ma: dict, lo: int = 3, hi: int = 8) -> int | None:
    """最近一根長紅的位置；之後沒守住或已經噴出去就回 None。"""
    for k in range(i - lo, i - hi - 1, -1):
        b = d[k]
        if b.close / d[k - 1].close - 1 >= 0.04 and b.close > b.open and b.close > ma[20][k] and b.close > ma[60][k]:
            mid = (b.open + b.close) / 2
            return k if all(mid <= x.close <= b.close * 1.12 for x in d[k + 1:i + 1]) else None
    return None


def long_upper(b, frac: float = 0.5, size: float = 0.02, body: float = 0.35) -> bool:
    r = b.high - b.low
    top = b.high - max(b.open, b.close)
    return r > 0 and top / r > frac and top / b.close >= size and abs(b.close - b.open) / r <= body


def outcome(d: list, i: int) -> dict:
    c, f = d[i].close, d[i + 1:i + 4]
    chg = [d[i + k].close / d[i + k - 1].close - 1 for k in (1, 2, 3)]
    o = {"pop": max(chg) >= .05, "lim": max(chg) >= .095, "drop": min(chg) <= -.05, "hi": max(b.high for b in f) / c - 1, "lo": min(b.low for b in f) / c - 1}
    for k in (1, 2, 3):
        o[f"c{k}"] = d[i + k].close / c - 1 - COST
    if f[0].open < limit_up(c) - 1e-9:
        o["o3"] = f[2].close / f[0].open - 1 - COST
    trig = d[i].high + I.tick(d[i].high)
    for k, b in enumerate(f):
        if b.high >= trig:
            px = max(b.open, trig)
            if px < limit_up(d[i + k].close) - 1e-9:
                o["b3"] = f[2].close / px - 1 - COST
            break
    return o


def collect(daily_dir: str, uni: set, end: dt.date) -> list[dict]:
    rows = []
    hot_by: dict = {}
    for day, s in uni:
        hot_by.setdefault(s, set()).add(day)
    for f in sorted(os.listdir(daily_dir)):
        if not f.endswith("_1d_5y.json"):
            continue
        sym = f[:-len("_1d_5y.json")]
        d = [b for b in load(os.path.join(daily_dir, f)) if b.close and b.open and b.volume and b.time(8).date() <= end]
        days, cum, vol = [b.time(8).date() for b in d], [0.0], [0.0]
        for b in d:
            cum.append(cum[-1] + b.close)
            vol.append(vol[-1] + b.volume)
        ma = {n: [(cum[k + 1] - cum[k + 1 - n]) / n if k + 1 >= n else float("inf") for k in range(len(d))] for n in (10, 20, 60)}
        hot = hot_by.get(sym, set())
        for i in range(70, len(d) - 3):
            b = d[i]
            if b.close < 50 or (vol[i + 1] - vol[i - 19]) / 20 < 1e6 or b.close >= limit_up(d[i - 1].close) - 1e-9:
                continue
            if any(abs(d[k].close / d[k - 1].close - 1) > .105 for k in range(i - 8, i + 4)):
                continue                                    # 減資、分割、資料錯
            up = ma[10][i] > ma[20][i] and b.close > ma[20][i] and b.close > ma[60][i]
            k = impulse(d, i, ma) if up else None
            rows.append({"day": days[i], "sym": sym, "hot": any(x in hot for x in days[i - 8:i + 1]), "imp": k is not None, "n": i - k if k is not None else 0,
                         "up": up, "red": b.close > b.open, "us": long_upper(b), "us3": long_upper(b, .5, .03), "us6": long_upper(b, .6),
                         "us2": sum(long_upper(x, .4, .015, .5) for x in d[i - 3:i + 1]) >= 2 and long_upper(b), **outcome(d, i)})
    return rows


def by_day(rs: list, k: str) -> dict:
    o: dict = {}
    for r in rs:
        if k in r:
            o.setdefault(r["day"], []).append(float(r[k]))
    return o


def excess(rs: list, base: dict, k: str) -> str:
    """每筆減掉同一天整個樣本的平均。"""
    by = {d: [x - base[k][d] for x in v] for d, v in by_day(rs, k).items()}
    mu, t, n, _ = I.cluster_mean_t(by)
    return f"{mu:+.2%}（{t:.1f}）" if n >= 10 else "—"


def line(nm: str, rs: list, base: dict) -> str:
    if len(rs) < 10:
        return f"| {nm} | {len(rs)} |" + " — |" * 9
    p = lambda k: f"{sum(r[k] for r in rs) / len(rs):.0%}"                       # noqa: E731
    o = [p("pop"), p("lim"), p("drop")]
    for k in ("c1", "c3", "o3", "b3"):
        by = by_day(rs, k)
        mu, t, n, _ = I.cluster_mean_t(by) if by else (0, 0, 0, 0)
        o.append(f"{mu:+.2%}（{t:.1f}，{n}）" if n >= 10 else "—")
    return f"| {nm} | {len(rs)} | " + " | ".join(o) + f" | {excess(rs, base, 'c3')} | {excess(rs, base, 'pop')} |"


HEAD = ["| 條件 | 次數 | 3 天內噴（≥5%） | 有漲停 | 3 天內崩（≤−5%） | 收盤買抱 1 天 | 收盤買抱 3 天 | 隔天開盤買、第 3 天收 | 過上影線高點才買 | 抱 3 天 − 同日平均 | 噴的機率 − 同日平均 |",
        "|---" * 11 + "|"]


def report(rows: list) -> str:
    o = ["#### 長紅後高檔橫盤留長上影，之後 1～3 天會不會噴（使用者 12/22）", ""]
    for nm, rs in (("當時的熱門股（名單 A，沒有事後挑股）", [r for r in rows if r["hot"]]), ("現有 743 檔、5 年（有存活者偏差，看右邊兩欄）", rows)):
        ds = sorted({r["day"] for r in rs})
        base = {k: {d: sum(v) / len(v) for d, v in by_day(rs, k).items()} for k in ("c3", "pop")}
        sig = [r for r in rs if r["imp"] and r["us"]]
        o += [f"**{nm}**：{ds[0]}～{ds[-1]}，{len(rs)} 個股票日，訊號 {len(sig)} 次、{len({r['sym'] for r in sig})} 檔、{len({r['day'] for r in sig})} 天", ""] + HEAD
        L = [("對照：全部股票日", rs), ("對照：同樣結構、沒有長上影", [r for r in rs if r["imp"] and not r["us"]]),
             ("對照：有長上影、沒有這個結構", [r for r in rs if r["us"] and not r["imp"]]), ("**截圖那種（四個條件）**", sig),
             ("　紅 K", [r for r in sig if r["red"]]), ("　綠 K／平", [r for r in sig if not r["red"]]),
             ("　長紅後 3～5 天", [r for r in sig if r["n"] <= 5]), ("　長紅後 6～8 天", [r for r in sig if r["n"] > 5]),
             ("　上影 ≥3%", [r for r in sig if r["us3"]]), ("　上影 >60%（圖上那兩根）", [r for r in sig if r["us6"]]),
             ("　最近 4 天至少 2 根留上影（像圖）", [r for r in sig if r["us2"]])]
        L += [(f"　{h}", [r for r in sig if _half(r["day"]) == h]) for h in sorted({_half(r["day"]) for r in rs}, key=lambda x: (x[:4], x[4] != "上"))]
        o += [line(a, b, base) for a, b in L] + [""]
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = collect(f"{B.ROOT}/data/raw/daily5y", B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"), dt.date.fromisoformat(a.end))
    first = min(d for d, _ in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"))
    for r in rows:
        r["hot"] = r["hot"] and r["day"] >= first
    open(a.out, "w", encoding="utf-8").write(report(rows) + "\n")


if __name__ == "__main__":
    main()

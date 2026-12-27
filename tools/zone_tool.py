"""區間工具：輸入股票代號，畫出「收盤價上下 10%（漲跌停範圍）」裡的密集區，不用再問 Claude。

畫法跟回測（validation/2026-12-17_user_zone_5m_playbook.md）的自動區間完全一樣：
  - 最近 20 個交易日的 15 分 K（Yahoo 5 分 K 合成，從 09:00 對齊）；
  - 轉折點＝左右各 2 根裡的最高／最低；
  - 區間寬＝收盤 × 1.7%，用 1/4 寬度滑動，裡面有 4 個以上轉折點＝密集區，個數多的先挑、彼此不重疊；
  - 區間往外取到合法檔位。
上方的區（下緣在收盤以上）：反壓，空單停損＝上緣＋1 檔。下方的區（上緣在收盤以下）：支撐，多單停損＝下緣−1 檔。
收盤落在裡面的標「收盤所在」。

用法（自己電腦上要有 Python 3、能連 Yahoo Finance；只用標準函式庫）：
  python3 tools/zone_tool.py 3105 2368 2344                # 上市、上櫃自動判斷
  python3 tools/zone_tool.py 2395 --days 40 --html zones.html
  python3 tools/zone_tool.py 2395 --band 0.05 --min-count 3
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(__file__))
import intraday as I  # noqa: E402
import tw_rank  # noqa: E402
from market_data import Bar, fetch, load  # noqa: E402


def round_zone(lo: float, hi: float) -> tuple[float, float]:
    """下緣往下、上緣往上取到合法檔位。"""
    t = I.tick(lo)
    return round(int(lo / t + 1e-9) * t, 2), round(I.ceil_tick(hi), 2)


def by_day(bars: list[Bar]) -> list[list[Bar]]:
    days: dict[dt.date, list[Bar]] = {}
    for b in bars:
        days.setdefault(b.time().date(), []).append(b)
    return [days[k] for k in sorted(days)]


LONG_DAYS, LONG_MIN = 250, 8     # 長期區間：前 250 個交易日的 60 分 K，≥8 個轉折（§7.6 回測）


def overhead(daily: list[Bar], n: int = 120) -> dict | None:
    """套牢程度（用最近 n 根日 K，最後一根＝今天）：dd＝收盤離 n 日最高幾 %；above＝n 日成交量有幾成成交在收盤價上方
    （用每天的 (高+低+收)/3 當那天的成交價）。"""
    h = daily[-n:]
    if len(h) < 60:
        return None
    c = h[-1].close
    vol = sum(b.volume for b in h) or 1
    return {"dd": c / max(b.high for b in h) - 1,
            "above": sum(b.volume for b in h if (b.high + b.low + b.close) / 3 > c) / vol}


def trapped(ov: dict | None, max_dd: float = 0.25, max_above: float = 0.5) -> bool:
    """使用者的「嚴重套牢／上方壓力太大」：離 120 日高跌超過 25%，或半年成交量一半以上在收盤價上方。"""
    return ov is not None and (ov["dd"] < -max_dd or ov["above"] > max_above)


def surged(daily) -> bool:
    """急漲股：只標記、不篩掉（使用者 12/22 先說不列入，當晚改成列入、自己肉眼篩）：5 日漲 ≥30%，或最近 3 天有 ≥2 個跳空缺口（最低 > 前一天最高）。
    daily＝到昨天（訊號日前一天）為止的日 K。二攻停損率 34%，其他 25%（validation/2026-12-22_強勢股排除.md）。
    zone_tool.py 和 zone_tool_mobile.py 各有一份，要一起改。"""
    if len(daily) < 6:
        return False
    gaps = sum(daily[k].low > daily[k - 1].high for k in (-3, -2, -1))
    return daily[-1].close / daily[-6].close - 1 >= 0.30 or gaps >= 2


def collapse_flat(bars: list) -> list:
    """連續一字 K 棒（鎖漲停）只留第一根：最高＝最低、前一根已經碰到同一個價就跳過（同 sj_backtest.collapse_flat）。"""
    out: list = []
    for b in bars:
        if not (out and b.high == b.low and (out[-1].high == b.high or out[-1].low == b.low)):
            out.append(b)
    return out


def recount(zones: list, bars: list) -> list:
    """顯示用的轉折次數：鎖漲停的一字 K 只算一次，區間位置不變。zone_tool_mobile.py 有同一份，要一起改。"""
    ps = [p for _, p, _ in I.series_pivots(collapse_flat(bars), 2)]
    return [(z[0], z[1], sum(z[0] <= p <= z[1] for p in ps), *z[3:]) for z in zones]


def long_past(bars60: list[Bar], days: int = LONG_DAYS) -> list[Bar]:
    return [b for d in by_day([b for b in bars60 if 0 <= I.minute_of(b) < I.CONT_END])[-days:] for b in d]


def long_zones(bars60: list[Bar], close: float, days: int = LONG_DAYS, width_pct: float = 0.017,
               min_count: int = LONG_MIN) -> list[tuple[float, float, int]]:
    """長期密集區：最近 days 個交易日的 60 分 K（09:00～13:25），轉折點 ≥ min_count 個。"""
    past = long_past(bars60, days)
    if len(past) < 50:
        return []
    piv = [p for _, p, _ in I.series_pivots(past, 2)]
    w = close * width_pct
    return I.pick_zones(piv, w, min(b.low for b in past), max(b.high for b in past) + w / 4,
                        lambda n: n >= min_count)


FAR_DAYS = 500   # 遠期區間（參考，不出訊號）：60 分 K 用到約兩年（Yahoo 2y 抓得到的全部）


def far_zones(bars60: list[Bar], close: float, existing: list, days: int = FAR_DAYS, width_pct: float = 0.017,
              min_count: int = LONG_MIN) -> list[tuple[float, float, int]]:
    """遠期區間（只當參考，不出訊號、不當停損）：最近 days 個交易日（約兩年）的 60 分 K，轉折 ≥ min_count 個，
    跟 existing（20 天／長期）不重疊的才留。例：8234 長期 250 天裡最高 81.7，去年在 78～86 盤的區間畫不到（§7.25）。"""
    return [(a, b, n) for a, b, n in long_zones(bars60, close, days, width_pct, min_count)
            if not any(a < y and b > x for x, y, *_ in existing)]


def merge_zones(short: list, long_: list) -> list[tuple[float, float, int, str]]:
    """20 天的區間優先；長期的只加不重疊的。回傳 (下緣, 上緣, 轉折數, 來源)。"""
    out = [(a, b, n, "20天") for a, b, n in short]
    out += [(a, b, n, "長期") for a, b, n in long_ if not any(a < y and b > x for x, y, _ in short)]
    return out


def near_zone(close: float, zones: list, widths: float = 3, width_pct: float = 0.017) -> tuple[str, tuple | None]:
    """離收盤 widths 個寬度（3×1.7%＝5.1%）以內有沒有區間：("上", 區)＝上方或收盤所在、("下", 最近的區)＝只有下方、("", None)＝都沒有。
    zones：[(下緣, 上緣, …)]。每晚選股（nightly）和 zone_near_study.py 共用。"""
    d = widths * width_pct * close
    up = [z for z in zones if z[1] >= close and z[0] - close <= d]
    if up:
        return "上", min(up, key=lambda z: z[0])
    dn = [z for z in zones if z[1] < close and close - z[1] <= d]
    return ("下", max(dn, key=lambda z: z[1])) if dn else ("", None)


def build_zones(bars5: list[Bar], close: float, days: int = 20, band: float = 0.10,
                width_pct: float = 0.017, min_count: int = 4, bars60: list[Bar] | None = None,
                far: bool = True) -> dict:
    """bars5：到今天收盤為止的 5 分 K；close：今天的收盤價。回傳 {close, width, lo, hi, days, zones}。
    zones 由高到低，每個有 lo、hi、n（轉折點數）、side（上方／收盤所在／下方）、stop、dist（離收盤）。"""
    ds = [I.resample_day(d, 15) for d in by_day(bars5)][-days:]
    past = [b for d in ds for b in d]
    lo_b, hi_b = close * (1 - band), close * (1 + band)
    out = {"close": close, "width": close * width_pct, "lo": lo_b, "hi": hi_b, "days": len(ds),
           "first": ds[0][0].time().date().isoformat() if ds else None, "zones": []}
    if len(past) < 5:
        return out
    piv = [p for _, p, _ in I.series_pivots(past, 2)]
    w = close * width_pct
    # 上界多放 1/4 寬：回測版的滑動窗最後一格可能差一點蓋不到期間最高點，這裡多滑一格，最上面的反壓才不會漏掉
    dense = I.pick_zones(piv, w, min(b.low for b in past), max(b.high for b in past) + w / 4,
                         lambda n: n >= min_count)
    dense = merge_zones(recount(dense, past), recount(long_zones(bars60, close, width_pct=width_pct), long_past(bars60)) if bars60 else [])
    if bars60 and far:  # 遠期（兩年）只畫出來參考：src＝遠期，沒有停損，名單的區間／停損欄不用它
        dense += [(a, b, n, "遠期") for a, b, n in recount(far_zones(bars60, close, dense, width_pct=width_pct), long_past(bars60, FAR_DAYS))]
    for a, b, n, src in dense:
        if b < lo_b or a > hi_b:
            continue
        zl, zh = round_zone(a, b)
        # 上方／下方用取整前的邊界判斷（取整往外擴，會讓相鄰兩區都「包住」收盤）
        if src == "遠期":
            side = "上方" if a > close else "下方" if b < close else "收盤所在"
            stop, dist = None, (a / close - 1 if a > close else b / close - 1 if b < close else 0.0)
        elif a > close:
            side, stop, dist = "上方", round(zh + I.tick(zh), 2), a / close - 1
        elif b < close:
            side, stop, dist = "下方", round(zl - I.tick(zl - 1e-9), 2), b / close - 1
        else:
            side, stop, dist = "收盤所在", None, 0.0
        out["zones"].append({"lo": zl, "hi": zh, "n": n, "side": side, "stop": stop, "dist": dist, "src": src})
    out["zones"].sort(key=lambda z: -z["lo"])
    return out


def get_data(code: str, tmp: str) -> tuple[str, list[Bar], float]:
    """先試 .TW（上市）再試 .TWO（上櫃）。回傳（Yahoo 代號, 5 分 K, 最後收盤）。"""
    syms = [code] if "." in code else [f"{code}.TW", f"{code}.TWO"]
    last = None
    for s in syms:
        try:
            b5 = load(fetch(s, "60d", "5m", tmp, tries=3, base_wait=10))
            d1 = load(fetch(s, "5d", "1d", tmp, tries=3, base_wait=10))
        except Exception as e:  # noqa: BLE001 — 換下一個市場試
            last = e
            continue
        if b5 and d1:
            # 收盤用日 K（含收盤競價）；5 分 K 只到 13:25 之前
            last_day = b5[-1].time().date()
            close = d1[-1].close if d1[-1].time().date() == last_day else b5[-1].close
            return s, b5, close
    raise RuntimeError(f"{code}：Yahoo 抓不到（{last}）")


def fmt_p(x: float) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".")


def text_report(sym: str, r: dict) -> str:
    lines = [f"{sym}  收盤 {fmt_p(r['close'])}  範圍 {fmt_p(r['lo'])}～{fmt_p(r['hi'])}（±10%）  "
             f"用 {r['days']} 天（{r['first']} 起）  區間寬 {r['width']:.2f}"]
    if not r["zones"]:
        lines.append("  這個範圍裡沒有密集區（可以加 --days 拉長天數，或 --min-count 3）")
    for z in r["zones"]:
        stop = f"停損 {fmt_p(z['stop'])}" if z["stop"] else ""
        side = {"上方": "上方    ", "下方": "下方    ", "收盤所在": "收盤所在"}[z["side"]]
        lines.append(f"  {side} {fmt_p(z['lo']):>8}～{fmt_p(z['hi']):<8} 轉折 {z['n']:>2} 個  "
                     f"離收盤 {z['dist']:+.1%}  {stop}")
    return "\n".join(lines)


def html_report(items: list[tuple[str, dict]], args) -> str:
    """一頁 HTML：每檔一個價格梯（±10% 範圍、收盤線、密集區），加一張表。"""
    def ladder(r):
        W, H, pad = 120, 360, 14
        y = lambda p: pad + (r["hi"] - p) / (r["hi"] - r["lo"]) * (H - 2 * pad)  # noqa: E731
        s = [f'<svg viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="價格梯">',
             f'<rect x="30" y="{pad}" width="60" height="{H - 2 * pad}" fill="none" stroke="#8885"/>']
        for z in r["zones"]:
            c = "#d9534f" if z["side"] == "上方" else "#2e9e6b" if z["side"] == "下方" else "#c9a227"
            y1, y2 = y(min(z["hi"], r["hi"])), y(max(z["lo"], r["lo"]))
            s.append(f'<rect x="30" y="{y1:.1f}" width="60" height="{max(y2 - y1, 2):.1f}" fill="{c}" opacity=".55"/>')
        yc = y(r["close"])
        s.append(f'<line x1="20" x2="100" y1="{yc:.1f}" y2="{yc:.1f}" stroke="currentColor" stroke-width="2"/>')
        s.append(f'<text x="60" y="{yc - 4:.1f}" text-anchor="middle" font-size="11" fill="currentColor">'
                 f'{fmt_p(r["close"])}</text></svg>')
        return "".join(s)

    cards = []
    for sym, r in items:
        rows = "".join(
            f'<tr class="{ {"上方": "up", "下方": "dn"}.get(z["side"], "in") }"><td>{z["side"]}</td>'
            f'<td>{fmt_p(z["lo"])}～{fmt_p(z["hi"])}</td><td>{z["n"]}</td><td>{z["dist"]:+.1%}</td>'
            f'<td>{fmt_p(z["stop"]) if z["stop"] else "－"}</td></tr>' for z in r["zones"]
        ) or '<tr><td colspan="5">±10% 裡沒有密集區</td></tr>'
        cards.append(
            f'<section><h2>{html.escape(sym)} <small>收盤 {fmt_p(r["close"])}</small></h2><div class="row">'
            f'{ladder(r)}<div style="overflow-x:auto;max-width:100%"><table><thead><tr><th>位置</th><th>區間</th><th>轉折數</th><th>離收盤</th><th>停損</th>'
            f'</tr></thead><tbody>{rows}</tbody></table></div></div>'
            f'<p class="m">±10%：{fmt_p(r["lo"])}～{fmt_p(r["hi"])}｜{r["days"]} 天 15 分 K（{r["first"]} 起）｜'
            f'區間寬 {r["width"]:.2f}</p></section>')
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    return f"""<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>區間工具 {now}</title>
<style>:root{{color-scheme:light dark}}body{{font:16px/1.6 system-ui,"Noto Sans TC",sans-serif;max-width:900px;margin:auto;padding:16px}}
section{{border:1px solid #8884;border-radius:12px;padding:12px 16px;margin:16px 0}}.row{{display:flex;gap:16px;flex-wrap:wrap;align-items:flex-start}}
table{{border-collapse:collapse;font-variant-numeric:tabular-nums}}td,th{{white-space:nowrap;padding:5px 10px;border-bottom:1px solid #8883;text-align:right}}
td:first-child,th:first-child{{text-align:left}}tr.up td:first-child{{color:#d9534f}}tr.dn td:first-child{{color:#2e9e6b}}tr.in td:first-child{{color:#c9a227}}
.m,small{{color:#888;font-size:14px}}</style>
<h1>區間工具</h1><p class="m">{now} 產生。最近 {args.days} 個交易日的 15 分 K，轉折點 ≥ {args.min_count} 個的密集區，範圍＝收盤 ±{args.band:.0%}。
紅＝上方（反壓，空單停損＝上緣＋1 檔），綠＝下方（支撐，多單停損＝下緣−1 檔），黃＝收盤所在。電腦照規則畫的，要等盤中真的碰到、收回才算訊號。</p>
{''.join(cards)}<p class="m">僅供研究討論，不構成投資建議。</p></html>"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("codes", nargs="+", help="股票代號，例如 2395 3105（可加 .TW／.TWO）")
    ap.add_argument("--days", type=int, default=20, help="用幾個交易日畫（預設 20，最多約 55）")
    ap.add_argument("--band", type=float, default=0.10, help="收盤上下幾 %%（預設 0.10）")
    ap.add_argument("--min-count", type=int, default=4, help="密集區至少幾個轉折點（預設 4）")
    ap.add_argument("--width", type=float, default=0.017, help="區間寬＝收盤×width（預設 0.017）")
    ap.add_argument("--html", help="另外輸出一頁 HTML")
    a = ap.parse_args(argv)
    items = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, c in enumerate(a.codes):
            if i:
                time.sleep(1)  # Yahoo 會限流，一次抓一檔
            try:
                sym, b5, close = get_data(c, tmp)
            except RuntimeError as e:
                print(e)
                continue
            r = build_zones(b5, close, a.days, a.band, a.width, a.min_count)
            try:  # 中文股名（Yahoo 奇摩基本資料頁；抓不到就只顯示代號）
                name, _ = tw_rank.parse_profile(tw_rank._get(f"{tw_rank.BASE}/quote/{sym}/profile", tries=1))
            except Exception:  # noqa: BLE001
                name = None
            if name:
                sym = f"{sym} {name}"
            items.append((sym, r))
            print(text_report(sym, r))
            print()
    if a.html and items:
        with open(a.html, "w", encoding="utf-8") as f:
            f.write(html_report(items, a))
        print("HTML：", a.html)


if __name__ == "__main__":
    main()

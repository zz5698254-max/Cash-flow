"""行情資料：從 Yahoo Finance chart API 抓 K 線，存成 JSON，讀回成 Bar。

這個環境目前只開放 query1/query2.finance.yahoo.com（證交所、期交所、stooq 都被擋）。
Yahoo 會限流（HTTP 429），所以一次只抓一個、失敗就等久一點再試。

    python3 tools/market_data.py fetch NQ=F --range 6mo --interval 1d --out data/raw/
    python3 tools/market_data.py show data/raw/NQ=F_1d_6mo.json --since 2026-11-18

代號：NQ=F（小那）、^TWII（加權）、2330.TW（台積電）、8358.TWO（金居，上櫃）、
      2382.TW（廣達）、2882.TW（國泰金）、2881.TW（富邦金）、NVDA、TSLA、TWD=X（美元/台幣）。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

# 2026-12-11：原本用完整的 Safari 字串，從 12/10 起兩台都一直回 429；同一時間用通用的「Mozilla/5.0」回 200
# → 被擋的是那組 User-Agent，不是請求太多。改用通用字串（一次還是只抓一個）。
UA = "Mozilla/5.0"


@dataclass(frozen=True)
class Bar:
    ts: int            # epoch 秒（K 線開始時間）
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0  # 成交量（Yahoo 沒給就是 0）

    def time(self, tz_hours: int = 8) -> dt.datetime:
        """預設轉成台北時間。"""
        return dt.datetime.fromtimestamp(self.ts, dt.timezone(dt.timedelta(hours=tz_hours)))


def fetch(symbol: str, range_: str = "6mo", interval: str = "1d", out_dir: str = "data/raw",
          tries: int = 5, base_wait: int = 30) -> str:
    """下載一個代號的 K 線，回傳存檔路徑。429 就用遞增等待重試。"""
    q = urllib.parse.urlencode({"range": range_, "interval": interval})
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{symbol}_{interval}_{range_}.json")
    last_err: Exception | None = None
    for attempt in range(1, tries + 1):
        # query1 和 query2 的限流是分開算的，輪流用
        host = "query1" if attempt % 2 else "query2"
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?{q}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = r.read()
            json.loads(data)  # 確認是 JSON
            with open(path, "wb") as f:
                f.write(data)
            return path
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code != 429:
                raise
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
        time.sleep(base_wait * attempt)
    raise RuntimeError(f"抓不到 {symbol}：{last_err}")


def load(path: str) -> list[Bar]:
    """讀 Yahoo chart JSON（含成交量），略過空 K。"""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)["chart"]["result"][0]
    q = d["indicators"]["quote"][0]
    vols = q.get("volume") or []
    bars = []
    for i, t in enumerate(d.get("timestamp", [])):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        v = vols[i] if i < len(vols) and vols[i] is not None else 0
        bars.append(Bar(t, float(o), float(h), float(l), float(c), float(v)))
    return bars


def _show(args: argparse.Namespace) -> None:
    since = dt.date.fromisoformat(args.since) if args.since else None
    for b in load(args.path):
        t = b.time(args.tz)
        if since and t.date() < since:
            continue
        print(f"{t:%Y-%m-%d %H:%M} O{b.open:10.2f} H{b.high:10.2f} L{b.low:10.2f} C{b.close:10.2f}")


def _fetch(args: argparse.Namespace) -> None:
    print(fetch(args.symbol, args.range, args.interval, args.out))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Yahoo K 線下載／檢視")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("symbol")
    f.add_argument("--range", default="6mo")
    f.add_argument("--interval", default="1d")
    f.add_argument("--out", default="data/raw")
    f.set_defaults(func=_fetch)
    s = sub.add_parser("show")
    s.add_argument("path")
    s.add_argument("--since", default=None, help="YYYY-MM-DD")
    s.add_argument("--tz", type=int, default=-5, help="時區小時數；美股期貨日線用 -5，台股用 8")
    s.set_defaults(func=_show)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

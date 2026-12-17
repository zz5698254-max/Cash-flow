"""Yahoo 奇摩股市（tw.stock.yahoo.com）排行榜與基本資料：中文股名、已發行股數、週轉率。

Yahoo 奇摩沒有「週轉率排行」（rank/turnover-ratio 回 404），證交所、櫃買中心也連不到，
所以週轉率前 100 名只能在「候選池」裡排：
  候選池 = 上市、上櫃各自的「成交量前 100」＋「成交值前 100」（rank/volume、rank/turnover，
           exchange=TAI／TWO），去掉 ETF（代號 00 開頭），再加上呼叫端指定的股票。
  週轉率 = 當日成交股數 ÷ 已發行普通股數（基本資料頁 /quote/<代號>/profile）。
候選池外的小型股可能週轉率更高，所以這裡的「前 100」是候選池內的前 100，不是全市場。

用法：
  python3 tools/tw_rank.py --out data/raw/2026-12-17/tw_rank [--extra 2377.TW 6415.TW ...]
  python3 tools/tw_rank.py --out DIR --html-dir 已下載的頁面目錄   # 不連網，只解析
"""
from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.request

BASE = "https://tw.stock.yahoo.com"
UA = "Mozilla/5.0"
RANKS = [("volume", "TAI"), ("volume", "TWO"), ("turnover", "TAI"), ("turnover", "TWO")]

_REC = re.compile(r'\{"change":.*?"volK":[0-9]+\}')
_SHARES = re.compile(r'<span>已發行普通股數</span></span><div[^>]*>([0-9,]+)<')
_NAME = re.compile(r'"symbolName":"([^"]+)"')


def parse_rank(html: str) -> list[dict]:
    """排行頁內嵌 JSON 的每一列：symbol、symbolName、volume（股）、price、changePercent、rank。"""
    out = []
    for m in _REC.finditer(html):
        try:
            r = json.loads(m.group(0))
        except ValueError:
            continue
        if "symbol" in r and "volume" in r:
            out.append({"symbol": r["symbol"], "name": r.get("symbolName") or r.get("name"),
                        "volume": int(float(r["volume"])), "price": r.get("price"),
                        "chg_pct": r.get("changePercent"), "rank": r.get("rank")})
    return out


def parse_profile(html: str) -> tuple[str | None, int | None]:
    """基本資料頁：（中文股名, 已發行普通股數）。抓不到就回 None。"""
    n = _NAME.search(html)
    s = _SHARES.search(html)
    return (n.group(1) if n else None, int(s.group(1).replace(",", "")) if s else None)


def is_etf(sym: str) -> bool:
    return sym.split(".")[0].startswith("00")


def turnover_table(volumes: dict[str, int], profiles: dict[str, dict], n: int = 100) -> list[dict]:
    """volumes: 代號 → 當日成交股數；profiles: 代號 → {name, shares}。回傳依週轉率排好的表，前 n 名 top=True。"""
    rows = []
    for sym, vol in volumes.items():
        p = profiles.get(sym) or {}
        sh = p.get("shares")
        if not sh or is_etf(sym):
            continue
        rows.append({"symbol": sym, "name": p.get("name"), "volume": vol, "shares": sh, "turnover": vol / sh})
    rows.sort(key=lambda r: -r["turnover"])
    for i, r in enumerate(rows):
        r["rank"] = i + 1
        r["top"] = i < n
    return rows


def _get(url: str, tries: int = 3) -> str:
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8")
        except Exception:  # noqa: BLE001 — 網路錯誤就退避重試
            if k == tries - 1:
                raise
            time.sleep(3 * (k + 1))
    return ""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--extra", nargs="*", default=[], help="一定要算的代號（含 .TW／.TWO）")
    ap.add_argument("--html-dir", help="已下載頁面的目錄：<種類>_<市場>.html 與 prof/<代號>.html")
    ap.add_argument("--top", type=int, default=100)
    a = ap.parse_args(argv)

    def page(kind, ex):
        if a.html_dir:
            return open(os.path.join(a.html_dir, f"{kind}_{ex}.html"), encoding="utf-8").read()
        return _get(f"{BASE}/rank/{kind}?exchange={ex}")

    def prof(sym):
        if a.html_dir:
            p = os.path.join(a.html_dir, "prof", f"{sym}.html")
            return open(p, encoding="utf-8").read() if os.path.exists(p) else ""
        time.sleep(0.4)
        return _get(f"{BASE}/quote/{sym}/profile")

    ranks, volumes = {}, {}
    for kind, ex in RANKS:
        rs = parse_rank(page(kind, ex))
        ranks[f"{kind}_{ex}"] = rs
        for r in rs:
            volumes[r["symbol"]] = r["volume"]
    cands = [s for s in volumes if not is_etf(s)] + [s for s in a.extra if s not in volumes]
    profiles = {}
    for s in cands:
        name, shares = parse_profile(prof(s))
        profiles[s] = {"name": name, "shares": shares}
    table = turnover_table(volumes, profiles, a.top)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "tw_rank.json"), "w", encoding="utf-8") as f:
        json.dump({"source": BASE, "ranks": ranks, "profiles": profiles, "turnover": table},
                  f, ensure_ascii=False, indent=0)
    print(f"候選 {len(cands)} 檔，有週轉率 {len(table)} 檔；第 {a.top} 名週轉率 "
          f"{table[min(a.top, len(table)) - 1]['turnover']:.2%}" if table else "沒有資料")


if __name__ == "__main__":
    main()

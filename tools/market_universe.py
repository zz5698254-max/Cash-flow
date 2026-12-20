"""當時的全市場名單（使用者 12/21：樣本池是「現在熱門的 227 檔」，2025 年的標籤可能失去意義）。

每天收盤後，用證交所（上市）＋櫃買中心（上櫃）的全部個股成交量，配上已發行股數，排出全市場的名單：
  名單 A（和 case_book.tag_table 同一個定義）：週轉率（量÷已發行股數）在全市場普通股前 100 名，而且量 ≥5,000 張。
  名單 B：量 ≥5,000 張的股票裡，週轉率前 100 名。
再量現在的股票池（data/raw/daily5y）、永豐 5 分 K（data/raw/sj5m）蓋到名單的幾成，列出缺的股票。

已發行股數：上櫃用櫃買中心每天行情附的「發行股數」（當時的值）；上市只有現在的值（證交所 OpenAPI t187ap03_L），
減資、增資、配股的股票舊日子的週轉率會有誤差。
普通股＝4 碼、第一碼不是 0（排除 ETF、權證、特別股、TDR 以外的 4 碼都算；9 開頭的 TDR 也算進去，報告裡標出來）。

用法：
  python tools/market_universe.py fetch [--start 2024-11-01] [--end 今天]   # 每天約 2 個請求，抓過的不重抓
  python tools/market_universe.py report [--out validation/xxx.md]        # 覆蓋率、缺的股票（寫 data/universe/）
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "data/raw/mkt_daily")
OUT = os.path.join(ROOT, "data/universe")
UA = "Mozilla/5.0"
MIN_LOTS = 5000
TOP = 100


def _get(url: str, tries: int = 4) -> dict | list:
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:                              # noqa: BLE001
            if k == tries - 1:
                raise
            print(f"  重試 {k + 1}：{type(e).__name__}: {e}", file=sys.stderr, flush=True)
            time.sleep(10 * (k + 1))
    raise RuntimeError("unreachable")


def _num(s) -> float | None:
    s = str(s).replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def is_common(code: str) -> bool:
    return len(code) == 4 and code.isdigit() and code[0] != "0"


def parse_twse(j: dict) -> dict:
    """證交所 MI_INDEX（type=ALLBUT0999）→ {代號.TW: [成交股數, 收盤]}；休市回傳 {}。"""
    for tb in j.get("tables", []) or []:
        f = tb.get("fields") or []
        if "證券代號" in f and "成交股數" in f:
            ic, iv, ip = f.index("證券代號"), f.index("成交股數"), f.index("收盤價")
            return {r[ic].strip() + ".TW": [_num(r[iv]) or 0.0, _num(r[ip])] for r in tb.get("data", []) if is_common(r[ic].strip())}
    return {}


def parse_tpex(j: dict) -> dict:
    """櫃買中心 dailyQuotes → {代號.TWO: [成交股數, 收盤, 發行股數]}；休市回傳 {}。"""
    for tb in j.get("tables", []) or []:
        f = tb.get("fields") or []
        if "代號" in f and "成交股數" in f:
            ic, iv, ip, ish = f.index("代號"), f.index("成交股數"), f.index("收盤"), f.index("發行股數")
            return {r[ic].strip() + ".TWO": [_num(r[iv]) or 0.0, _num(r[ip]), _num(r[ish])]
                    for r in tb.get("data", []) if is_common(r[ic].strip())}
    return {}


def fetch_day(day: dt.date) -> dict | None:
    """抓一天（快取在 data/raw/mkt_daily/YYYY-MM-DD.json）；休市回傳 None（也記下來，不重抓）。"""
    path = os.path.join(CACHE, f"{day}.json")
    if os.path.exists(path):
        d = json.load(open(path, encoding="utf-8"))
        return d or None
    tw = parse_twse(_get(f"https://www.twse.com.tw/exchangeReport/MI_INDEX?response=json&date={day:%Y%m%d}&type=ALLBUT0999"))
    time.sleep(2.5)
    tp = {}
    if tw:
        q = urllib.parse.quote(f"{day:%Y/%m/%d}")
        tp = parse_tpex(_get(f"https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date={q}&response=json"))
        time.sleep(2.5)
        if not tp:
            raise SystemExit(f"{day} 證交所有資料、櫃買中心沒有，先停（不存檔）")
    d = {**tw, **tp}
    os.makedirs(CACHE, exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, separators=(",", ":"))
    os.replace(path + ".tmp", path)
    return d or None


def listed_shares() -> dict:
    """上市普通股現在的已發行股數（證交所 OpenAPI），快取在 data/raw/mkt_daily/_shares_L.json。"""
    path = os.path.join(CACHE, "_shares_L.json")
    if not os.path.exists(path):
        j = _get("https://openapi.twse.com.tw/v1/opendata/t187ap03_L")
        d = {r["公司代號"].strip() + ".TW": _num(r.get("已發行普通股數或TDR原股發行股數")) for r in j}
        os.makedirs(CACHE, exist_ok=True)
        json.dump(d, open(path, "w", encoding="utf-8"))
    return json.load(open(path, encoding="utf-8"))


def load_days(start: dt.date, end: dt.date) -> list[tuple[dt.date, dict]]:
    out = []
    for f in sorted(os.listdir(CACHE)):
        if f.startswith("_") or not f.endswith(".json"):
            continue
        day = dt.date.fromisoformat(f[:-5])
        if start <= day <= end:
            d = json.load(open(os.path.join(CACHE, f), encoding="utf-8"))
            if d:
                out.append((day, d))
    return out


def build_lists(days: list, shares_l: dict, top: int = TOP, min_lots: int = MIN_LOTS) -> list[dict]:
    """每天的全市場名單。回傳 [{day, rows: {代號: {to, rank, vol, close, chg, A, B}}}]；
    chg＝當天漲跌幅（用前一個交易日的收盤算），名單是當天收盤後產生、給下一個交易日用。"""
    out, prev = [], {}
    for day, d in days:
        t = {}
        for s, v in d.items():
            sh = v[2] if len(v) > 2 and v[2] else shares_l.get(s)
            if not sh or v[1] is None:
                continue
            t[s] = (v[0] / sh, v[0], v[1])
        order = sorted(t, key=lambda x: -t[x][0])
        big = [s for s in order if t[s][1] >= min_lots * 1000]
        b_set = set(big[:top])
        rows = {}
        for i, s in enumerate(order):
            a = i < top and t[s][1] >= min_lots * 1000
            if a or s in b_set:
                pc = prev.get(s)
                rows[s] = {"to": t[s][0], "rank": i + 1, "vol": t[s][1], "close": t[s][2],
                           "chg": t[s][2] / pc - 1 if pc else None, "A": a, "B": s in b_set}
        out.append({"day": day, "rows": rows})
        prev = {s: v[1] for s, v in d.items() if v[1] is not None}
    return out


def _half(d: dt.date) -> str:
    return f"{d.year}{'上' if d.month <= 6 else '下'}"


def pool_symbols() -> tuple[set, set]:
    d5 = os.path.join(ROOT, "data/raw/daily5y")
    sj = os.path.join(ROOT, "data/raw/sj5m")
    a = {f[:-11] for f in os.listdir(d5) if f.endswith("_1d_5y.json")} if os.path.isdir(d5) else set()
    b = {f[:-11] for f in os.listdir(sj) if f.endswith("_5m_sj.json") and os.path.getsize(os.path.join(sj, f)) > 1000} \
        if os.path.isdir(sj) else set()
    return a, b


def coverage(lists: list, pool: set, key: str, cond=lambda r: True) -> dict:
    """每半年：每天名單平均幾檔、有幾成在 pool 裡（以股票日算）、出現過的檔數、其中在 pool 的檔數。"""
    h: dict = {}
    for x in lists:
        rs = [s for s, r in x["rows"].items() if r[key] and cond(r)]
        k = _half(x["day"])
        a = h.setdefault(k, {"days": 0, "n": 0, "in": 0, "syms": set()})
        a["days"] += 1
        a["n"] += len(rs)
        a["in"] += sum(s in pool for s in rs)
        a["syms"] |= set(rs)
    return h


def report(start: dt.date, end: dt.date) -> str:
    days = load_days(start, end)
    if not days:
        raise SystemExit("沒有資料，先跑 fetch")
    lists = build_lists(days, listed_shares())[1:]          # 第一天沒有前一天收盤，不算漲跌
    pool, sj = pool_symbols()
    big = lambda r: r["close"] is not None and r["close"] >= 50
    up3 = lambda r: big(r) and r["chg"] is not None and r["chg"] >= 0.03
    lim = lambda r: big(r) and r["chg"] is not None and r["chg"] >= 0.095
    o = ["#### 當時的全市場名單 vs 現在的股票池（使用者 12/21 疑義）", "",
         f"期間 {lists[0]['day']}～{lists[-1]['day']}（{len(lists)} 個交易日）；上市＋上櫃普通股（4 碼、不是 0 開頭）。"
         f"名單 A＝週轉率全市場前 {TOP} 名且量 ≥{MIN_LOTS:,} 張（和 case_book.tag_table 同定義，只是改成全市場排）；"
         f"名單 B＝量 ≥{MIN_LOTS:,} 張裡週轉率前 {TOP} 名。股票池＝data/raw/daily5y（{len(pool)} 檔）；永豐 5 分 K＝data/raw/sj5m（{len(sj)} 檔）。"
         "已發行股數：上櫃用當天的值、上市用現在的值（減資／增資的股票舊日子有誤差）。名單是收盤後產生，給下一個交易日用。", ""]
    for key in ("A", "B"):
        for lab, cond in (("全部", lambda r: True), ("≥50 元", big), ("≥50 元＋當天漲 ≥3%", up3), ("≥50 元＋當天漲停（≥9.5%）", lim)):
            h = coverage(lists, sj, key, cond)
            hp = coverage(lists, pool, key, cond)
            o += [f"**名單 {key}：{lab}**", "", "| 半年 | 交易日 | 每天幾檔 | 永豐 5 分 K 蓋到（股票日） | 股票池蓋到 | 出現過的檔數 | 其中有永豐 5 分 K |",
                  "|---|---|---|---|---|---|---|"]
            for k in sorted(h, key=lambda x: (x[:4], x[4] != "上")):
                a, b = h[k], hp[k]
                o.append(f"| {k} | {a['days']} | {a['n'] / a['days']:.1f} | {a['in'] / max(1, a['n']):.0%} | {b['in'] / max(1, b['n']):.0%} | "
                         f"{len(a['syms'])} | {len(a['syms'] & sj)} |")
            o.append("")
    # 缺的股票：名單 A 或 B、≥50 元、當天漲 ≥3%（現行回測會用到的股票日）的天數，由多到少
    cnt: dict = {}
    for x in lists:
        for s, r in x["rows"].items():
            if (r["A"] or r["B"]) and up3(r) and s not in sj:
                cnt[s] = cnt.get(s, 0) + 1
    miss = sorted(cnt, key=lambda s: (-cnt[s], s))
    o += [f"**缺的股票**：名單 A 或 B、≥50 元、當天漲 ≥3%、但沒有永豐 5 分 K 的 {len(miss)} 檔，"
          f"共 {sum(cnt.values())} 個股票日；出現 ≥3 次的 {sum(cnt[s] >= 3 for s in miss)} 檔。"
          "完整清單在 data/universe/missing.txt（照天數排，sj_fetch.py --symbols 用）。", "",
          "前 30 檔：" + "、".join(f"{s}（{cnt[s]}）" for s in miss[:30]), ""]
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "missing.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(f"{s}\t{cnt[s]}" for s in miss) + "\n")
    with open(os.path.join(OUT, "pit_lists.csv"), "w", encoding="utf-8") as f:
        f.write("day,sym,turnover,rank,lots,close,chg,A,B\n")
        for x in lists:
            for s, r in sorted(x["rows"].items(), key=lambda kv: kv[1]["rank"]):
                chg = "" if r["chg"] is None else f"{r['chg']:.4f}"
                f.write(f"{x['day']},{s},{r['to']:.5f},{r['rank']},{r['vol'] / 1000:.0f},{r['close']},"
                        f"{chg},{int(r['A'])},{int(r['B'])}\n")
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["fetch", "report"])
    ap.add_argument("--start", default="2024-11-01")
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:                                       # noqa: BLE001
        pass
    start, end = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    if a.cmd == "fetch":
        listed_shares()
        day = start
        while day <= end:
            if day.weekday() < 5 and not os.path.exists(os.path.join(CACHE, f"{day}.json")):
                d = fetch_day(day)
                print(f"{day} {'休市' if not d else f'{len(d)} 檔'}", flush=True)
            day += dt.timedelta(days=1)
        return
    txt = report(start, end)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(txt + "\n")
        print(f"寫好了：{a.out}")
    else:
        print(txt)


if __name__ == "__main__":
    main()

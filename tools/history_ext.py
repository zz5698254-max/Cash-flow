"""把回測往前延長到 2020 年 4 月（使用者 12/24：資料不夠就多抓）。

台股 2020-03-23 起盤中才是逐筆交易（以前是 5 秒撮合），所以訊號從 2020-04-01 算起，到 2024-12-27（之後是原本的兩年資料）。
只抓用得到的：當時的名單 A＋收盤 ≥50＋當天漲 ≥3%＋非套牢的隔天，加上那天之前 25 個交易日（20 天區間用）。
所以只有「20 天區間」，沒有長期（250 天）區間；用原本兩年比過：少 17% 的訊號，每筆一樣 +0.37%，留下的全部包含在正式版裡。
名單 A 的已發行股數：上市用證交所「外資持股統計」每月第一個交易日的發行股數（當時的值），上櫃用櫃買中心每天附的。
代號一律換成現在的市場別（上櫃轉上市的，舊的 .TWO 也寫成 .TW），第幾天才不會斷。已下市的抓不到分 K，plan 會印出占幾成。

  python tools/history_ext.py lists  0|1     # 全市場成交往回抓（兩支分工，隔天一半）
  python tools/history_ext.py shares         # 每月的發行股數
  python tools/history_ext.py build          # → data/universe/pit_lists_old.csv
  python tools/history_ext.py daily          # Yahoo 日 K，換成當時的原始價 → data/raw/daily_old/
  python tools/history_ext.py plan           # → data/raw/nightly/hist/plan_<半年>.csv（近的先抓）
  python tools/sj_fetch.py --cred-file ... --days-file <plan> --five --out data/raw/sj5m_old
  python tools/history_ext.py check          # 對帳：永豐每天最後一根的收盤 vs 證交所／櫃買中心的官方收盤
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import market_universe as U  # noqa: E402
import zone_tool as ZT  # noqa: E402
from market_data import UA, Bar  # noqa: E402

ROOT = U.ROOT
LISTS = f"{ROOT}/data/universe/pit_lists_old.csv"
DAILY, HIST = f"{ROOT}/data/raw/daily_old", f"{ROOT}/data/raw/nightly/hist"
FIRST, START, END = dt.date(2019, 9, 16), dt.date(2020, 4, 1), dt.date(2024, 12, 27)
BACK = 25


def lists(k: int) -> None:
    d = dt.date(2024, 10, 31)
    while d >= FIRST:
        if d.weekday() < 5 and d.toordinal() % 2 == k:
            U.fetch_day(d)
        d -= dt.timedelta(days=1)


def parse_qfiis(j: dict) -> dict:
    ic, ish = j["fields"].index("證券代號"), j["fields"].index("發行股數")
    return {r[ic].strip() + ".TW": U._num(r[ish]) for r in j["data"] if U.is_common(r[ic].strip())}


def shares() -> None:
    m = FIRST.replace(day=1)
    while m <= END:
        path = f"{U.CACHE}/_qfiis_{m:%Y-%m}.json"
        for k in range(12):                                                        # 月初可能連假
            if os.path.exists(path):
                break
            d = m + dt.timedelta(k)
            if d.weekday() > 4:
                continue
            j = U._get(f"https://www.twse.com.tw/fund/MI_QFIIS?response=json&date={d:%Y%m%d}&selectType=ALLBUT0999")
            time.sleep(6)
            if j.get("data"):
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(parse_qfiis(j), f)
                print(m, len(j["data"]), flush=True)
        m = (m + dt.timedelta(32)).replace(day=1)


def current(days: list) -> dict:
    """代號（4 碼）→ 最後一次出現時的完整代號。"""
    out: dict = {}
    for _, d in days:
        for s in d:
            out[s[:4]] = s
    return out


def build() -> None:
    old = U.load_days(FIRST, dt.date(2024, 12, 31))
    now = current(old + U.load_days(dt.date(2026, 12, 1), dt.date(2026, 12, 31)))
    prev: dict = {}
    n = 0
    with open(LISTS, "w", encoding="utf-8", newline="\n") as f:
        f.write("day,sym,turnover,rank,lots,close,chg,A,B\n")
        sh, mon = {}, None
        for day, d in old:
            if (day.year, day.month) != mon:
                mon = (day.year, day.month)
                with open(f"{U.CACHE}/_qfiis_{day:%Y-%m}.json", encoding="utf-8") as g:
                    sh = json.load(g)
            r = U.build_lists([(day, d)], sh)[0]["rows"]
            for s, x in sorted(r.items(), key=lambda kv: kv[1]["rank"]):
                pc = prev.get(s[:4])
                chg = f"{x['close'] / pc - 1:.4f}" if pc else ""
                f.write(f"{day},{now[s[:4]]},{x['to']:.5f},{x['rank']},{x['vol'] / 1000:.0f},{x['close']},{chg},{int(x['A'])},{int(x['B'])}\n")
                n += x["A"]
            prev = {s[:4]: v[1] for s, v in d.items() if v[1]}
    print("天數", len(old), old[0][0], old[-1][0], "名單 A 股票日", n)


def rows() -> list:
    with open(LISTS, encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r["A"] == "1"]


def cand(rs: list) -> list:
    return [r for r in rs if float(r["close"]) >= 50 and r["chg"] and float(r["chg"]) >= .0295]


def to_raw(bars: list, raw: dict) -> list:
    """Yahoo 日 K（還原過配股、減資）→ 當時的原始價：每天用「當時收盤 ÷ Yahoo 收盤」換算；量用當時的股數。raw：{日期: (股數, 收盤)}。
    當天沒有原始收盤的不要。"""
    out = []
    for b in bars:
        v = raw.get(b.time(8).date())
        if v and v[1] and b.close:
            f = v[1] / b.close
            out.append(Bar(b.ts, b.open * f, b.high * f, b.low * f, v[1], v[0]))
    return out


def daily() -> None:
    os.makedirs(DAILY, exist_ok=True)
    days = U.load_days(FIRST, dt.date(2024, 12, 31))
    syms = sorted({r["sym"] for r in cand(rows())})
    raw: dict = {s[:4]: {} for s in syms}
    for day, d in days:
        for s, v in d.items():
            if s[:4] in raw:
                raw[s[:4]][day] = (v[0], v[1])
    p1, p2 = (int(dt.datetime(x.year, x.month, x.day, tzinfo=dt.timezone.utc).timestamp()) for x in (FIRST, dt.date(2025, 1, 2)))
    bad = []
    for n, s in enumerate(syms):
        path = f"{DAILY}/{s}_1d_5y.json"
        if os.path.exists(path):
            continue
        q = None
        for k in range(5):
            url = f"https://query{k % 2 + 1}.finance.yahoo.com/v8/finance/chart/{s}?period1={p1}&period2={p2}&interval=1d"
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                    q = json.loads(r.read())["chart"]["result"][0]
                break
            except urllib.error.HTTPError as e:
                if e.code in (400, 404):
                    break
                time.sleep(20 * (k + 1))
            except OSError:
                time.sleep(5)
        time.sleep(.3)
        if not q or not q.get("timestamp"):
            bad.append(s)
            continue
        z = q["indicators"]["quote"][0]
        bars = [Bar(*x) for x in zip(q["timestamp"], z["open"], z["high"], z["low"], z["close"], z["volume"]) if None not in x[1:5]]
        bars = to_raw(bars, raw[s[:4]])
        doc = {"chart": {"result": [{"meta": {"symbol": s}, "timestamp": [b.ts for b in bars],
                                     "indicators": {"quote": [{k: [getattr(b, k) for b in bars] for k in ("open", "high", "low", "close", "volume")}]}}], "error": None}}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, separators=(",", ":"))
        if n % 100 == 0:
            print(n, len(syms), flush=True)
    print("DONE", len(syms), "檔；Yahoo 沒有的", len(bad), " ".join(bad))


def plan() -> None:
    from market_data import load
    days = [d for d, _ in U.load_days(FIRST, dt.date(2025, 1, 2))]
    ix = {d: i for i, d in enumerate(days)}
    by: dict = {}
    for r in cand(rows()):
        by.setdefault(r["sym"], []).append(dt.date.fromisoformat(r["day"]))
    tot = lost = trap = short = 0
    sig: dict = {}
    for s, ds in by.items():
        p = f"{DAILY}/{s}_1d_5y.json"
        bars = load(p) if os.path.exists(p) else []
        at = {b.time(8).date(): i for i, b in enumerate(bars)}
        for d in ds:
            i = ix[d]
            if i + 1 >= len(days) or not START <= days[i + 1] <= END:
                continue
            tot += 1
            j = at.get(d)
            if j is None:
                lost += 1
            elif j < 120:
                short += 1                                                         # 上市不到 120 天：原本的回測也不算
            elif ZT.trapped(ZT.overhead(bars[j - 119:j + 1])):
                trap += 1
            else:
                sig.setdefault(s, []).append(i + 1)
    out: dict = {}
    seen = set()
    for s, xs in sig.items():
        for i in sorted(xs, reverse=True):
            h = f"{days[i].year}H{1 if days[i].month <= 6 else 2}"
            for k in range(max(0, i - BACK), i + 1):
                if (s, k) not in seen:
                    seen.add((s, k))
                    out.setdefault(h, []).append((days[k], s))
    os.makedirs(HIST, exist_ok=True)
    print(f"候選 {tot}；沒有日 K（多半已下市）{lost}（{lost / max(1, tot):.1%}）；上市不到 120 天 {short}；套牢 {trap}；要做的股票日 {sum(map(len, sig.values()))}、{len(sig)} 檔")
    for h in sorted(out, reverse=True):
        with open(f"{HIST}/plan_{h}.csv", "w", encoding="utf-8", newline="\n") as f:
            f.writelines(f"{d},{s}\n" for d, s in sorted(out[h]))
        print(h, len(out[h]), "個股票日")


def close_gap(bars: list, off: dict) -> list:
    """每天最後一根收盤和官方收盤差幾檔：[(日期, 永豐, 官方, 差幾檔)]；13:25 以前就沒了的不比。"""
    import intraday as I
    last: dict = {}
    for b in bars:
        last[b.time(8).date()] = b
    return [(d, b.close, off[d], abs(b.close - off[d]) / I.tick(off[d])) for d, b in sorted(last.items()) if off.get(d) and I.minute_of(b) >= I.CONT_END - 5]


def check() -> None:
    from market_data import load
    path = f"{ROOT}/data/raw/sj5m_old"
    syms = [f.split("_")[0] for f in sorted(os.listdir(path)) if f.endswith("_5m_sj.json")]
    off: dict = {s[:4]: {} for s in syms}
    for day, d in U.load_days(FIRST, dt.date(2025, 1, 2)):
        for s, v in d.items():
            if s[:4] in off:
                off[s[:4]][day] = v[1]
    got: dict = {}
    n, miss, bad = 0, 0, []
    for s in syms:
        bars = load(f"{path}/{s}_5m_sj.json")
        g = close_gap(bars, off[s[:4]])
        got[s] = {x[0] for x in g}
        n += len(g)
        miss += len({b.time(8).date() for b in bars}) - len(g)
        bad += [(s, *x) for x in g if x[3] > .5]
    print(f"{len(syms)} 檔、對得到官方收盤的 {n} 個股票日；沒有收盤那根或沒有官方收盤 {miss}；收盤不一樣 {len(bad)}（{len(bad) / max(1, n):.2%}），其中差超過 1 檔 {sum(x[4] > 1.5 for x in bad)}")
    for x in sorted(bad, key=lambda x: -x[4])[:15]:
        print("  ", *x[:4], f"{x[4]:.0f} 檔")
    for h in sorted(f for f in os.listdir(HIST) if f.startswith("plan_")):
        with open(f"{HIST}/{h}", encoding="utf-8") as f:
            r = [x.strip().split(",") for x in f if x.strip()]
        k = sum(dt.date.fromisoformat(d) in got.get(s, ()) for d, s in r)
        print(h[5:11], f"要 {len(r)}、有 {k}（{k / len(r):.1%}）")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1] == "lists":
        lists(int(sys.argv[2]))
    else:
        {"shares": shares, "build": build, "daily": daily, "plan": plan, "check": check}[sys.argv[1]]()

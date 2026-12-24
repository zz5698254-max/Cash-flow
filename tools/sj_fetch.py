"""用永豐 Shioaji API 抓歷史 1 分 K，在本機合成 5 分 K，存成和 Yahoo 一樣的 JSON（回測工具直接讀）。

在使用者自己的電腦上跑（要先 pip install shioaji）。這是 tools/ 裡唯一用到第三方套件的檔案：沒有別的方法拿到多年的台股分 K。

金鑰安全：
  - 金鑰只從環境變數 SJ_API_KEY／SJ_SECRET_KEY 讀；或用 --cred-file 指定一個 .py 檔，
    用 ast「解析」裡面的字串指定（例如 API_KEY = "..."），不執行那個檔案。
  - 不印出、不寫進任何輸出檔；錯誤訊息裡如果出現金鑰字串，會先換成 ***。
  - 只呼叫 login、Contracts、kbars、usage、logout：不下單、不需要憑證（CA）。

  # 金鑰放在環境變數
  python3 tools/sj_fetch.py --start 2024-12-01 --end 2026-12-17
  # 金鑰寫在自己的程式裡（只解析、不執行；變數名自動找）
  python tools\\sj_fetch.py --cred-file "C:\\路徑\\你的程式.py"
  # 只抓指定的股票日、保留 1 分 K（data/raw/sj1m/）
  python tools\\sj_fetch.py --cred-file ... --days-file data/universe/m1_days.csv
  # 只抓幾檔試試看
  python3 tools/sj_fetch.py --symbols 2330.TW 3105.TWO --start 2026-11-01 --end 2026-11-30

輸出：data/raw/sj5m/<代號>_5m_sj.json（代號帶 .TW／.TWO，和 Yahoo 檔名一致）；已經抓好的檔案會跳過（中斷可以續抓）。
"""
from __future__ import annotations

import argparse
import ast
import calendar
import datetime as dt
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TZ = 8 * 3600


def creds_from_file(path: str, key_name: str | None = None, secret_name: str | None = None) -> tuple[str, str]:
    """用 ast 解析 path，不執行檔案。找金鑰的順序：
    1. 有給 key_name／secret_name：找 `名字 = "字串"`。
    2. `xxx.login(api_key=..., secret_key=...)` 裡的字串，或那裡用到的變數名對應的字串指定。
    3. 名字裡有 api_key／apikey 和 secret 的字串指定。
    找不到就停，不印出任何找到的值。"""
    tree = ast.parse(open(os.path.expanduser(path), encoding="utf-8").read())
    strs: dict = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    strs[t.id] = node.value.value
    if key_name and secret_name and key_name in strs and secret_name in strs:
        return strs[key_name], strs[secret_name]

    def val(v):
        if isinstance(v, ast.Constant) and isinstance(v.value, str):
            return v.value
        if isinstance(v, ast.Name):
            return strs.get(v.id)
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == "login":
            kw = {k.arg: val(k.value) for k in node.keywords if k.arg}
            if kw.get("api_key") and kw.get("secret_key"):
                return kw["api_key"], kw["secret_key"]
            pos = [val(x) for x in node.args]
            if len(pos) >= 2 and pos[0] and pos[1]:
                return pos[0], pos[1]
    norm = {k: k.lower().replace("_", "") for k in strs}
    ks = [k for k, n in norm.items() if "apikey" in n and "secret" not in n]
    ss = [k for k, n in norm.items() if "secret" in n]
    if len(ks) == 1 and len(ss) == 1:
        return strs[ks[0]], strs[ss[0]]
    raise SystemExit(f"在 {path} 裡找不到寫死的金鑰字串（可能是從環境變數或別的檔案讀的）。"
                     "請改用環境變數 SJ_API_KEY／SJ_SECRET_KEY，或用 --key-name／--secret-name 指定變數名。")


def months(start: dt.date, end: dt.date):
    d = start.replace(day=1)
    while d <= end:
        nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        yield max(d, start), min(nxt - dt.timedelta(days=1), end)
        d = nxt


def to_5m(rows: list[tuple]) -> list[tuple]:
    """rows＝[(當地時間 datetime, 開, 高, 低, 收, 量)]（1 分 K）。
    Shioaji 的時間如果是「這一分鐘結束」（一天第一根是 09:01），先減 1 分鐘；13:30 的收盤撮合併進 13:25 那根。
    回傳 [(epoch 秒＝5 分 K 開始時間, 開, 高, 低, 收, 量)]。"""
    by_day: dict = {}
    zero = any(r[0].hour == 9 and r[0].minute == 0 for r in rows)            # 有 09:00 才是標開始時間（用整批判斷：有些天第一分鐘沒成交）
    for r in rows:
        by_day.setdefault(r[0].date(), []).append(r)
    out = []
    for day in sorted(by_day):
        rs = sorted(by_day[day])
        shift = 0 if zero else 1
        buckets: dict = {}
        for t, o, h, l, c, v in rs:
            t = t - dt.timedelta(minutes=shift)
            m = t.hour * 60 + t.minute - 9 * 60
            if m < 0:
                continue
            k = min(m // 5 * 5, 265)                 # 13:25 以後（收盤撮合）都算進 13:25 那根
            b = buckets.get(k)
            buckets[k] = [o, h, l, c, v] if b is None else [b[0], max(b[1], h), min(b[2], l), c, b[4] + v]
        base = calendar.timegm(dt.datetime(day.year, day.month, day.day, 9, 0).timetuple()) - TZ
        out += [(base + k * 60, *buckets[k]) for k in sorted(buckets)]
    return out


def yahoo_json(sym: str, bars5: list[tuple]) -> dict:
    return {"chart": {"result": [{"meta": {"symbol": sym, "source": "shioaji", "interval": "5m"},
                                  "timestamp": [b[0] for b in bars5],
                                  "indicators": {"quote": [{"open": [b[1] for b in bars5], "high": [b[2] for b in bars5],
                                                            "low": [b[3] for b in bars5], "close": [b[4] for b in bars5],
                                                            "volume": [b[5] for b in bars5]}]}}], "error": None}}


def done(path: str, end: dt.date | None = None) -> bool:
    """檔案在、有 K 棒、而且最後一根離 end 不到 10 天，才算抓完。
    流量用完時舊版會存成 0 根的空檔，或是後面幾個月被切掉的半截檔（一個月一個月往後抓，缺的是最近的）。"""
    if not os.path.exists(path):
        return False
    try:
        with open(path, encoding="utf-8") as f:
            ts = json.load(f)["chart"]["result"][0]["timestamp"]
    except Exception:                                       # noqa: BLE001
        ts = None
    if not ts:
        return False
    last = dt.datetime.fromtimestamp(ts[-1] + TZ, dt.timezone.utc).date()
    return end is None or (end - last).days <= 10


MIN_LEFT = 20_000_000          # 一檔兩年 1 分 K 約 5～10MB；剩不到 20MB 就不開新的一檔


def remaining(api):
    """今日剩下的流量（bytes）；查不到回 None。"""
    try:
        return getattr(api.usage(), "remaining_bytes", None)
    except Exception:                                       # noqa: BLE001
        return None


def find_contract(api, code: str):
    """先用舊寫法 api.Contracts（第一次實測可用，只會跳棄用警告），不行再試新寫法 api.contracts。"""
    import warnings
    for name in ("Contracts", "contracts"):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                c = getattr(api, name).Stocks[code]
            if c is not None:
                return c
        except Exception:                                   # noqa: BLE001
            pass
    return None


def wait_contract(api, sym: str):
    for _ in range(10):
        c = find_contract(api, sym.split(".")[0])
        if c is not None:
            return c
        time.sleep(1)
    return None


def pull(api, c, sym: str, s: dt.date, e: dt.date, hide) -> list[tuple]:
    """抓一段的 1 分 K，失敗重試 4 次；回傳 [(當地時間, 開, 高, 低, 收, 量)]。"""
    for attempt in range(4):
        try:
            k = api.kbars(contract=c, start=s.isoformat(), end=e.isoformat())
            return [(dt.datetime(1970, 1, 1) + dt.timedelta(microseconds=ts // 1000), o, h, l, cl, v)
                    for ts, o, h, l, cl, v in zip(k.ts, k.Open, k.High, k.Low, k.Close, k.Volume)]
        except Exception as ex:                             # noqa: BLE001
            print(f"  {sym} {s} 第 {attempt + 1} 次失敗：{type(ex).__name__}: {hide(ex)}", flush=True)
            time.sleep(5 * (attempt + 1))
    raise SystemExit(f"{sym} {s} 一直失敗，先停（重跑會從這檔續抓）")


def read_days(path: str) -> dict:
    """「日期,代號」一行一筆 → {代號: [日期…]}（日期排好）。"""
    out: dict = {}
    with open(path, encoding="utf-8") as f:
        for ln in f:
            if ln.strip():
                d, s = ln.strip().split(",")
                out.setdefault(s, set()).add(dt.date.fromisoformat(d))
    return {s: sorted(v) for s, v in out.items()}


def spans(days: list, gap: int = 3) -> list[tuple]:
    """相隔 gap 天以內（跨週末）的併成一段，少查幾次。"""
    out: list = []
    for d in days:
        if out and (d - out[-1][1]).days <= gap:
            out[-1][1] = d
        else:
            out.append([d, d])
    return [tuple(x) for x in out]


def to_1m(rows: list[tuple]) -> list[tuple]:
    """標成每分鐘開始時間（Shioaji 標結束時間：第一根是 09:01）。任何一天出現 09:00 就當它本來就是開始時間。"""
    shift = 0 if any(r[0].hour == 9 and r[0].minute == 0 for r in rows) else 1
    return [(calendar.timegm((r[0] - dt.timedelta(minutes=shift)).timetuple()) - TZ, *r[1:]) for r in sorted(rows)]


def fetch_days(api, want: dict, out: str, sleep: float, hide, five: bool = False) -> None:
    """five＝合成 5 分 K 存（一樣可以續抓、和舊的合併）；不然保留 1 分 K。"""
    conv, iv, low = (to_5m, "5m", 15_000_000) if five else (to_1m, "1m", 5_000_000)
    os.makedirs(out, exist_ok=True)
    syms = sorted(want, key=lambda s: (-len(want[s]), s))
    for n, sym in enumerate(syms, 1):
        path = os.path.join(out, f"{sym}_{iv}_sj.json")
        try:
            with open(path, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = None
        have = set(old["asked"]) if old else set()
        todo = [d for d in want[sym] if d.isoformat() not in have]
        if not todo:
            continue
        left = remaining(api)
        if left is not None and left < low:
            raise SystemExit(f"今日流量剩 {left} bytes，先停；明天重跑同一行會從 {sym} 續抓")
        c = wait_contract(api, sym)
        if c is None:
            print(f"[{n}/{len(syms)}] {sym} 找不到合約，跳過", flush=True)
            continue
        rows = []
        for s0, e0 in spans(todo):
            for s, e in months(s0, e0):
                rows += pull(api, c, sym, s, e, hide)
                time.sleep(sleep)
        if not rows and five and (left is None or left > 50_000_000):
            print(f"[{n}/{len(syms)}] {sym} 一根都沒有（流量還夠，跳過）", flush=True)
            continue
        if not rows:
            raise SystemExit(f"{sym} 一根都沒抓到（可能流量用完），不存檔，先停；重跑會從這檔續抓")
        got = {r[0].date().isoformat() for r in rows}
        miss = [d for d in todo if d.isoformat() not in got]
        q = old["chart"]["result"][0] if old else None
        prev = list(zip(q["timestamp"], *(q["indicators"]["quote"][0][k] for k in ("open", "high", "low", "close", "volume")))) if q else []
        bars = sorted({b[0]: b for b in prev + conv(rows)}.values())
        doc = dict(yahoo_json(sym, bars), asked=sorted(have | {d.isoformat() for d in todo if d not in miss}))
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(doc, f, separators=(",", ":"))
        os.replace(path + ".tmp", path)
        print(f"[{n}/{len(syms)}] {sym}：{len(todo)} 天、1 分 K {len(rows)} 根" + (f"、{len(miss)} 天沒資料" if miss else "") + f"（今日流量剩 {remaining(api)} bytes）", flush=True)


def default_symbols(start: dt.date, end: dt.date, every: bool = False) -> list[str]:
    """data/raw/daily5y 的股票，照「start～end 進現行名單的天數」由多到少排（先抓最常用到的）；
    從來沒進過名單的不抓（every=True 就全部抓，排在最後）。
    現行名單＝前一天量 ≥5,000 張且週轉前 100、昨漲 ≥1%、昨收 ≥50 元、非嚴重套牢。"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import case_book as CB
    import zone_tool as ZT
    from market_data import load
    d = os.path.join(ROOT, "data/raw/daily5y")
    names = json.load(open(os.path.join(ROOT, "data/tw_profiles.json"), encoding="utf-8"))
    ds = {f[:-11]: [b for b in load(os.path.join(d, f)) if b.time(8).date() <= end]
          for f in os.listdir(d) if f.endswith("_1d_5y.json")}
    tags = CB.tag_table(ds, {k: v.get("shares") for k, v in names.items()})
    cnt = {s: 0 for s in ds}
    for s, bars in ds.items():
        for i in range(121, len(bars)):
            if bars[i].time(8).date() < start:
                continue
            r = tags.get(bars[i - 1].time(8).date(), {}).get(s)
            h = bars[i - 120:i]
            if (r and r[2] and bars[i - 1].close / bars[i - 2].close - 1 >= 0.01 and h[-1].close >= 50
                    and not ZT.trapped(ZT.overhead(h))):
                cnt[s] += 1
    order = sorted(ds, key=lambda s: (-cnt[s], s))
    return order if every else [s for s in order if cnt[s] > 0]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbols", nargs="*", help="預設＝data/raw/daily5y 裡曾經進過現行名單的股票，常進名單的先抓")
    ap.add_argument("--all", action="store_true", help="227 檔全部抓（沒進過名單的排最後）")
    ap.add_argument("--start", default="2024-12-01")
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--out", default=os.path.join(ROOT, "data/raw/sj5m"))
    ap.add_argument("--cred-file")
    ap.add_argument("--key-name", help="金鑰的變數名（不給就自動找）")
    ap.add_argument("--secret-name", help="密鑰的變數名（不給就自動找）")
    ap.add_argument("--sleep", type=float, default=0.3, help="每次查詢之間停幾秒")
    ap.add_argument("--days-file", help="只抓指定的股票日、保留 1 分 K（一行一筆：日期,代號），存 data/raw/sj1m/")
    ap.add_argument("--five", action="store_true", help="搭配 --days-file：合成 5 分 K，存到 --out")
    ap.add_argument("--show", action="store_true", help="印出每檔最後一天的前 3 根 5 分 K（拿來和 Yahoo 對）")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")         # Windows 命令列印中文不會因為編碼當掉
    except Exception:                                     # noqa: BLE001
        pass
    if a.cred_file:
        key, secret = creds_from_file(a.cred_file, a.key_name, a.secret_name)
    else:
        key, secret = os.environ.get("SJ_API_KEY"), os.environ.get("SJ_SECRET_KEY")
        if not key or not secret:
            raise SystemExit("沒有金鑰：設定環境變數 SJ_API_KEY／SJ_SECRET_KEY，或用 --cred-file")
    hide = lambda s: str(s).replace(key, "***").replace(secret, "***")
    import shioaji as sj                                  # 只在使用者的電腦上需要
    api = sj.Shioaji()
    print("登入永豐中（第一次要下載合約清單，可能要等 1 分鐘）…", flush=True)
    try:
        api.login(api_key=key, secret_key=secret)
    except Exception as e:                                 # noqa: BLE001
        raise SystemExit(f"登入失敗：{type(e).__name__}: {hide(e)}")
    del key, secret
    print("登入成功，開始抓資料", flush=True)
    if a.days_file:
        try:
            return fetch_days(api, read_days(a.days_file), a.out if a.five else os.path.join(ROOT, "data/raw/sj1m"), a.sleep, hide, a.five)
        finally:
            try:
                api.logout()
            except Exception:                               # noqa: BLE001
                pass
    os.makedirs(a.out, exist_ok=True)
    start, end = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    syms = a.symbols or default_symbols(start, end, a.all)
    try:
        for n, sym in enumerate(syms, 1):
            path = os.path.join(a.out, f"{sym}_5m_sj.json")
            if done(path, end):
                continue
            left = remaining(api)
            if left is not None and left < MIN_LEFT:
                raise SystemExit(f"今日流量剩 {left} bytes，不夠抓下一檔（一檔約 5～10MB），先停；明天重跑同一行會從 {sym} 續抓")
            c = wait_contract(api, sym)
            if c is None:
                print(f"[{n}/{len(syms)}] {sym} 找不到合約，跳過", flush=True)
                continue
            rows = []
            print(f"[{n}/{len(syms)}] {sym} 抓 {start}～{end} …", flush=True)
            for s, e in months(start, end):
                rows += pull(api, c, sym, s, e, hide)
                time.sleep(a.sleep)
            if not rows:
                raise SystemExit(f"{sym} 一根都沒抓到（可能流量用完），不存檔，先停；明天重跑會從這檔續抓")
            bars5 = to_5m(rows)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(yahoo_json(sym, bars5), f, separators=(",", ":"))
            os.replace(path + ".tmp", path)
            days = len({dt.datetime.fromtimestamp(b[0] + TZ, dt.timezone.utc).date() for b in bars5})
            msg = f"[{n}/{len(syms)}] {sym}：1 分 K {len(rows)} 根 → 5 分 K {len(bars5)} 根、{days} 天"
            msg += f"（今日流量剩 {remaining(api)} bytes）"
            print(msg, flush=True)
            if a.show and bars5:
                last = dt.datetime.fromtimestamp(bars5[-1][0] + TZ, dt.timezone.utc).date()
                for b in [x for x in bars5 if dt.datetime.fromtimestamp(x[0] + TZ, dt.timezone.utc).date() == last][:3]:
                    t = dt.datetime.fromtimestamp(b[0] + TZ, dt.timezone.utc)
                    print(f"    {t:%Y-%m-%d %H:%M} 開 {b[1]} 高 {b[2]} 低 {b[3]} 收 {b[4]} 量 {b[5]}", flush=True)
    finally:
        try:
            api.logout()
        except Exception:                                   # noqa: BLE001
            pass


if __name__ == "__main__":
    main()

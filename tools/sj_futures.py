"""用永豐 Shioaji 抓台指期（連續近月 TXFR1）的歷史 1 分 K，日盤＋夜盤（使用者 2027-01-02 同意）。在使用者自己的電腦上執行；使用者同意由 Claude 直接跑，只把金鑰檔路徑交給 --cred-file。

  python tools\\sj_futures.py                    # 跳出視窗，選寫有永豐金鑰的那個 .py 檔，然後自己抓完
  python tools\\sj_futures.py --cred-file ...    # 直接給路徑，不跳視窗
  python tools\\sj_futures.py --codes TXFR1 EXFR1 FXFR1

金鑰安全和 sj_fetch.py 一樣（沿用它的 creds_from_file：只解析、不執行、不印出、不存檔）；只登入、查合約、抓 K 線、查流量、登出，不下單。
官方文件（2027-01-02 查）：期貨歷史從 2020-03-22 起；一次最多 30 天；R1＝近月連續合約、結算日自動換月；K 棒時間標「結束」；流量用完會回空資料、不報錯；
  週六 05:00～週一 08:30 抓，流量只算十分之一。
輸出：data/raw/sjfut/<代號>/<YYYY-MM>.json＝[[開始時間（台北時間當成 UTC 的秒數）, 開, 高, 低, 收, 量], …]，不進 git。抓完的月份會跳過，中斷重跑會續抓。
2027-01-02 實際抓過：TXFR1 83 個月約 5 分鐘、流量約 1,000 萬 bytes。永豐的套件登入時會自己在畫面印連線訊息，裡面有使用者的帳號識別碼，記錄不要貼出來、不要進 git。
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sj_fetch as S  # noqa: E402

OUT, FIRST, CHUNK, LOW = f"{S.ROOT}/data/raw/sjfut", dt.date(2020, 3, 23), 14, 20_000_000


def pick() -> str:
    """跳視窗選金鑰檔（只拿路徑）。"""
    import tkinter as tk
    from tkinter import filedialog
    r = tk.Tk()
    r.withdraw()
    r.attributes("-topmost", True)
    p = filedialog.askopenfilename(title="選寫有永豐 API 金鑰的那個 .py 檔（只解析，不執行、不顯示）", filetypes=[("Python", "*.py"), ("全部", "*.*")])
    r.destroy()
    return p


def contract(api, code: str):
    """新寫法 api.contracts.get；不行再用舊的 api.Contracts.Futures。"""
    for f in (lambda: api.contracts.get(code), lambda: api.Contracts.Futures[code]):
        for _ in range(5):
            try:
                if (c := f()) is not None:
                    return c
            except Exception:                                                   # noqa: BLE001
                pass
            time.sleep(.5)
    return None


def chunks(s: dt.date, e: dt.date):
    while s <= e:
        x = min(s + dt.timedelta(days=CHUNK - 1), e)
        yield s, x
        s = x + dt.timedelta(days=1)


def bars(rows: list) -> list:
    """[(結束時間, 開, 高, 低, 收, 量)] → [[開始時間秒, …]]，照時間排、去重複。"""
    return sorted({t: [t, *map(float, x)] for r in rows for t, x in [(calendar.timegm(r[0].timetuple()) - 60, r[1:])]}.values())


def fetch(api, code: str, start: dt.date, end: dt.date, out: str, hide, sleep: float = .5) -> int:
    c = contract(api, code)
    if c is None:
        raise SystemExit(f"找不到 {code} 的合約（可能還沒開期貨權限，或代號改了）")
    os.makedirs(f"{out}/{code}", exist_ok=True)
    n = 0
    for s, e in S.months(start, end):
        p = f"{out}/{code}/{s:%Y-%m}.json"
        last = (e.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        if os.path.exists(p) and dt.date.fromtimestamp(os.path.getmtime(p)) > last + dt.timedelta(days=1):    # 那個月過完之後才抓的，才算抓完
            continue
        left = S.remaining(api)
        if left is not None and left < LOW:
            raise SystemExit(f"今日流量剩 {left} bytes，先停；下午 2 點歸零後重跑會從 {s:%Y-%m} 續抓")
        rows = []
        for a, b in chunks(s, e):
            rows += S.pull(api, c, code, a, b, hide)
            time.sleep(sleep)
        if not rows:
            if (e - s).days < 6:                                                # 月初剛開始、還沒有交易日
                continue
            raise SystemExit(f"{code} {s:%Y-%m} 一根都沒抓到（流量剩 {S.remaining(api)} bytes），不存檔，先停；重跑會從這個月續抓")
        B = bars(rows)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(B, f, separators=(",", ":"))
        os.replace(p + ".tmp", p)
        n += 1
        print(f"{code} {s:%Y-%m}：1 分 K {len(B)} 根、{len({dt.datetime.fromtimestamp(b[0], dt.timezone.utc).date() for b in B})} 天（今日流量剩 {S.remaining(api)} bytes）", flush=True)
    return n


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--codes", nargs="*", default=["TXFR1"])
    ap.add_argument("--start", default=FIRST.isoformat())
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--cred-file")
    ap.add_argument("--key-name")
    ap.add_argument("--secret-name")
    a = ap.parse_args(argv)
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")
        except Exception:                                                       # noqa: BLE001
            pass
    key, secret = os.environ.get("SJ_API_KEY"), os.environ.get("SJ_SECRET_KEY")
    if a.cred_file or not (key and secret):
        p = a.cred_file or pick()
        if not p:
            raise SystemExit("沒有選檔案，結束")
        key, secret = S.creds_from_file(p, a.key_name, a.secret_name)
    hide = lambda s: str(s).replace(key, "***").replace(secret, "***")           # noqa: E731
    import shioaji as sj
    api = sj.Shioaji()
    print("登入永豐中（第一次要下載合約清單，可能要等 1 分鐘）…", flush=True)
    try:
        api.login(api_key=key, secret_key=secret)
    except Exception as e:                                                      # noqa: BLE001
        raise SystemExit(f"登入失敗：{type(e).__name__}: {hide(e)}") from None
    print("登入成功，開始抓", flush=True)
    try:
        for c in a.codes:
            n = fetch(api, c, dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end), OUT, hide)
            print(f"{c} 完成，這次抓了 {n} 個月", flush=True)
    finally:
        try:
            api.logout()
        except Exception:                                                       # noqa: BLE001
            pass


if __name__ == "__main__":
    main()

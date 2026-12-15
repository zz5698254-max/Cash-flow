"""凱基期貨 QuoteCom → 看盤工具：把 CME NQ 的即時成交推給 live_chart（取代 Yahoo 延遲的那段）。

只在你自己的 Windows 電腦上跑。需要：
  1. 凱基期貨 API 已開通（簽 API 同意書、跑過 API 驗證小工具）。
  2. 64 位元 Python 3（凱基 2026-11 版 QuoteCom.dll 是 64 位元 .NET 4）＋ `pip install pythonnet`
     （這是凱基 .NET 元件必需的，本 repo 其他工具仍只用標準函式庫）。
  3. 凱基官網「智能平台API」下載的 QuoteCom 元件：Package.dll、PushClient.dll、QuoteCom.dll
     （https://www.kgif.com.tw/zh-tw/individual-trading-platform-api → QuoteCom 範例），放在同一個資料夾。

    python tools\\live_chart\\kgi_nq.py --dll-dir C:\\KGI\\QuoteCom --host <行情主機> --id <身分證字號>

密碼在執行時輸入，不會存檔。設定可以寫在 data/live/kgi.ini（已在 .gitignore，不會上傳）：

    [kgi]
    dll_dir = C:\\KGI\\QuoteCom
    host = <行情主機，向營業員確認正式環境的位址>
    port = 8000
    id = A123456789
    sid = API
    token = b6eb

凱基官方範例的測試環境：host = iquotetest.kgi.com.tw、port 8000、sid = API、token = b6eb。
正式環境的 host／sid／token 請向營業員確認。
"""

from __future__ import annotations

import argparse
import configparser
import datetime as dt
import getpass
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from push_client import NQPusher  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(HERE))
INI = os.path.join(ROOT, "data", "live", "kgi.ini")
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DT_FOREIGN_MATCH = 40020      # 國外成交價量揭示（PI40020）
DT_FOREIGN_LASTPRICE = 40026  # 最新行情查詢回覆（PI40026）


# ---------------------------------------------------------------- 合約月份
def month_from_yahoo_name(name: str) -> str | None:
    """'Nasdaq 100 Dec 26' → '202612'（讓券商和 Yahoo 用同一個合約，接縫才不會跳）。"""
    parts = (name or "").split()
    for i in range(len(parts) - 1):
        m = MONTHS.get(parts[i][:3].lower())
        if m and parts[i + 1].isdigit() and len(parts[i + 1]) == 2:
            return f"20{parts[i + 1]}{m:02d}"
    return None


def third_friday(y: int, m: int) -> dt.date:
    d = dt.date(y, m, 1)
    d += dt.timedelta(days=(4 - d.weekday()) % 7)
    return d + dt.timedelta(weeks=2)


def front_quarter(today: dt.date, roll_days: int = 8) -> str:
    """NQ 季月（3、6、9、12）近月；到期前 roll_days 天換下一季（CME 慣例的換月時間約在到期前一週多）。"""
    y, m = today.year, today.month
    while True:
        q = ((m - 1) // 3 + 1) * 3
        if third_friday(y, q) - dt.timedelta(days=roll_days) > today:
            return f"{y}{q:02d}"
        y, m = (y + 1, 1) if q == 12 else (y, q + 1)


def auto_month(server: str) -> str:
    try:
        with urllib.request.urlopen(server.rstrip("/") + "/api/chart?tf=1d", timeout=20) as r:
            name = json.load(r)["nq"]["meta"].get("name", "")
        m = month_from_yahoo_name(name)
        if m:
            print(f"合約月份照 Yahoo（{name}）：{m}")
            return m
    except OSError as e:
        print("讀不到看盤工具的合約名稱：", e)
    m = front_quarter(dt.date.today())
    print("合約月份用季月推算：", m)
    return m


# ---------------------------------------------------------------- 設定
def load_config(path: str = INI) -> dict:
    cp = configparser.ConfigParser()
    if os.path.exists(path):
        cp.read(path, encoding="utf-8")
    return dict(cp["kgi"]) if cp.has_section("kgi") else {}


def ask_password(prompt: str) -> str:
    """輸入密碼時每個字顯示 *（Windows）；其他系統用 getpass。密碼只留在記憶體，不存檔。"""
    try:
        import msvcrt
    except ImportError:
        return getpass.getpass(prompt)
    print(prompt, end="", flush=True)
    buf: list[str] = []
    while True:
        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            print()
            return "".join(buf)
        if ch == "\x03":
            raise KeyboardInterrupt
        if ch in ("\x00", "\xe0"):   # 方向鍵、F1 等特殊鍵：略過
            msvcrt.getwch()
            continue
        if ch == "\b":
            if buf:
                buf.pop()
                print("\b \b", end="", flush=True)
            continue
        buf.append(ch)
        print("*", end="", flush=True)


def dec(x) -> float:
    """QuoteCom 回傳 System.Decimal，Python 要先轉字串再轉 float（凱基說明文件的寫法）。"""
    return float(str(x))


# ---------------------------------------------------------------- 主程式
class KGINQ:
    def __init__(self, a):
        self.a = a
        self.status = ""
        self.logged_in = False
        self.login_failed = False
        self.ticks = 0
        self.last_tick = 0.0
        self.pusher = None if a.print_only else NQPusher(source="凱基", contract=f"NQ {a.month}", url=a.server.rstrip("/") + "/api/push/nq")
        import clr  # pythonnet
        sys.path.append(a.dll_dir)
        for name in ("Package", "PushClient", "QuoteCom"):
            clr.AddReference(name)
        from Intelligence import MARKET_EXCHANGE, MARKET_FLAG, QuoteCom  # noqa: E402
        self.ME, self.MF = MARKET_EXCHANGE, MARKET_FLAG
        self.q = QuoteCom("", int(a.port), a.sid, a.token)
        print("QuoteCom 版本：", self.q.version)
        self.q.OnRcvMessage += self.on_message
        self.q.OnGetStatus += self.on_status

    def login(self):
        self.logged_in = False
        print(f"連線 {self.a.host}:{self.a.port} …")
        self.q.Connect2Quote(self.a.host, int(self.a.port), self.a.id, self.a.pwd, " ", "")

    def subscribe(self):
        r = self.q.SubQuote(self.ME.ME_CME, self.MF.MF_FUT, "NQ", self.a.month, "", "", "", "")
        if r < 0:
            print("訂閱失敗：", self.q.GetSubQuoteMsg(r))
        else:
            print(f"已送出訂閱：CME NQ {self.a.month}")
        self.q.RetriveLastPrice(self.ME.ME_CME, self.MF.MF_FUT, self._fs(), "NQ", self.a.month, "", "", "", "")

    def _fs(self):
        from Intelligence import FOREIGN_SESSION  # noqa: E402
        return FOREIGN_SESSION.FS_EC

    # ---- 事件
    def on_status(self, sender, status, msg):
        s = str(status)
        try:
            text = bytes(msg).decode("utf-8", "replace")
        except Exception:
            text = ""
        self.status = s
        print("狀態：", s, text.strip("\x00 "))
        if s == "LOGIN_READY":
            self.logged_in = True
            self.subscribe()
        elif s == "LOGIN_FAIL":
            # 登入失敗不自動重試：密碼連錯太多次可能被鎖帳號
            self.logged_in = False
            self.login_failed = True
            print("登入失敗，程式結束（不會自動重試，以免帳號被鎖）。請確認：用的是凱基「期貨」電子交易密碼、"
                  "API 已開通、行情主機位址正確；錯誤碼請問營業員。")
        elif s in ("DISCONNECTED", "CONNECT_FAIL"):
            self.logged_in = False

    def on_message(self, sender, pkg):
        dtc = int(pkg.DT)
        if dtc == DT_FOREIGN_MATCH:
            price, qty = dec(pkg.Price), dec(pkg.Quantity)
            self.ticks += 1
            self.last_tick = time.time()
            if self.ticks <= 5 or self.a.print_only:
                # 前幾筆印出原始欄位，方便確認商品代號、成交時間格式
                print(f"成交 #{self.ticks}：{pkg.Symbol} 價 {price} 量 {qty} 成交時間(原始) {pkg.TradeTime} 盤別 {pkg.Session} 總量 {pkg.TotalQty}")
            if self.pusher:
                self.pusher.tick(price, qty, None)  # 用電腦時間（台北）；成交時間格式確認後可以改用 TradeTime
        elif dtc == DT_FOREIGN_LASTPRICE:
            try:
                print(f"最新行情：{pkg.Symbol} 最新 {dec(pkg.LastPrice)} 高 {dec(pkg.DayHighPrice)} 低 {dec(pkg.DayLowPrice)}")
            except Exception:
                print("最新行情：", pkg)

    def run(self):
        self.login()
        last_report = time.time()
        try:
            while True:
                time.sleep(1)
                now = time.time()
                if self.login_failed:
                    break
                if not self.logged_in and self.status in ("DISCONNECTED", "CONNECT_FAIL"):
                    time.sleep(10)
                    self.login()
                if self.logged_in and now - last_report >= 60:
                    ago = f"{now - self.last_tick:.0f} 秒前" if self.last_tick else "還沒有"
                    print(time.strftime("%H:%M:%S"), f"累計 {self.ticks} 筆成交，最後一筆 {ago}")
                    last_report = now
        except KeyboardInterrupt:
            pass
        finally:
            try:
                self.q.Logout()
                self.q.Dispose()
            except Exception:
                pass


def main(argv=None):
    cfg = load_config()
    ap = argparse.ArgumentParser(description="凱基 QuoteCom → 看盤工具 NQ 即時")
    ap.add_argument("--dll-dir", default=cfg.get("dll_dir", ""))
    ap.add_argument("--host", default=cfg.get("host", ""))
    ap.add_argument("--port", default=cfg.get("port", "8000"))
    ap.add_argument("--id", default=cfg.get("id", ""))
    ap.add_argument("--sid", default=cfg.get("sid", "API"))
    ap.add_argument("--token", default=cfg.get("token", "b6eb"))
    ap.add_argument("--month", default=cfg.get("month", "auto"), help="合約年月 YYYYMM；auto = 跟 Yahoo NQ=F 同一個月")
    ap.add_argument("--server", default=cfg.get("server", "http://127.0.0.1:8765"))
    ap.add_argument("--print-only", action="store_true", help="只印出成交，不推給看盤工具（測試用）")
    a = ap.parse_args(argv)
    missing = [k for k in ("dll_dir", "host", "id") if not getattr(a, k)]
    if missing:
        ap.error("缺少設定：" + "、".join("--" + m.replace("_", "-") for m in missing) + f"（或寫在 {INI}）")
    if a.month == "auto":
        a.month = auto_month(a.server)
    a.pwd = ask_password("凱基期貨密碼（打字會顯示 *，按 Enter 送出；不會存檔）：")
    KGINQ(a).run()


if __name__ == "__main__":
    main()

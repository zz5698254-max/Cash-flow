"""看盤工具：NQ 當期 × 台指期當期，即時 K 線（台北時間，兩盤時間軸對齊）。

    python3 tools/live_chart/server.py            # 開 http://127.0.0.1:8765
    python3 tools/live_chart/server.py --port 9000 --backfill-days 20 --no-browser

週期：江波（1 分 K＋轉折線）、15 分、小時、四小時、日、週。
只用 Python 標準函式庫；畫圖用 static/vendor 裡的 TradingView Lightweight Charts（Apache-2.0）。
資料快取在 data/live/（台指期分 K 會一直累積，開越久歷史越長）。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from live_chart import bars as B, feeds as F  # noqa: E402
else:
    from . import bars as B, feeds as F

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
STATIC = os.path.join(HERE, "static")
DATA = os.path.join(ROOT, "data", "live")

TFS = ("jb", "15m", "60m", "240m", "1d", "1wk")
NQ_SYMBOL = "NQ=F"
# Yahoo：每個週期用哪個 interval、初始抓多長、之後補尾巴抓多短、多久補一次（秒）
NQ_SRC = {
    "1m": ("1m", "5d", "1d", 4),
    "15m": ("15m", "60d", "1d", 10),
    "60m": ("60m", "2y", "5d", 15),
    "1d": ("1d", "5y", "5d", 20),
    "1wk": ("1wk", "10y", "1mo", 60),
}
MAX_1M_BARS = 3000


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


# ================================================================ NQ
class NQFeed:
    def __init__(self):
        self.lock = threading.Lock()
        self.store: dict[str, dict[int, dict]] = {k: {} for k in NQ_SRC}
        self.last: dict[str, float] = {}
        self.meta: dict = {}
        self.error = ""
        self.rt: dict[int, dict] = {}      # 券商推送的即時 1 分 K
        self.rt_info: dict = {}

    # ---- 券商即時推送（POST /api/push/nq）
    def push(self, body: dict) -> dict:
        ticks, bars = body.get("ticks") or [], body.get("bars") or []
        now = time.time()
        with self.lock:
            B.ticks_to_1m(self.rt, ticks)
            B.upsert(self.rt, ({"t": int(b["t"]) // 60 * 60, "o": float(b["o"]), "h": float(b["h"]),
                                "l": float(b["l"]), "c": float(b["c"]), "v": float(b.get("v", 0) or 0)}
                               for b in bars))
            for t in [t for t in self.rt if t < now - 3 * 86400]:  # 只留 3 天
                del self.rt[t]
            last = ticks[-1] if ticks else (bars[-1] if bars else None)
            if last:
                self.rt_info = {"source": str(body.get("source", "券商"))[:20],
                                "contract": str(body.get("contract", ""))[:20],
                                "price": float(last.get("p", last.get("c", 0))),
                                "time": float(last["t"]), "received": now}
        return {"ok": True, "bars": len(self.rt)}

    def _rt_live(self) -> bool:
        return bool(self.rt) and time.time() - self.rt_info.get("received", 0) < 600

    def _refresh(self, src: str) -> None:
        iv, full, tail, every = NQ_SRC[src]
        now = time.time()
        if now - self.last.get(src, 0) < every:
            return
        self.last[src] = now
        rng = tail if self.store[src] else full
        try:
            bars, meta = F.parse_yahoo(F.fetch_yahoo(NQ_SYMBOL, iv, rng))
            self.error = ""
        except Exception as e:  # 網路、限流：保留舊資料
            self.error = f"Yahoo：{e}"
            log("NQ", src, self.error)
            return
        if src in ("1d", "1wk"):
            # 日 K 鍵 = CME 交易日；最後那個即時點（美東 18:00 後）會落到下一個交易日
            key = B.daily_key(B.cme_trade_date)
            bars = B.merge(bars, key)
            if src == "1wk":
                bars = B.merge(bars, B.week_key)
        else:
            step = int(iv[:-1]) * 60
            bars = B.merge(bars, lambda b, s=step: b["t"] - b["t"] % s)
        with self.lock:
            # 即時點會把同一根拆成兩筆，先刪掉最後兩根再覆蓋，避免殘留
            st = self.store[src]
            if bars and st:
                for t in sorted(st)[-2:]:
                    if t >= bars[0]["t"]:
                        st.pop(t, None)
            B.upsert(st, bars)
            if src == "1m" and len(st) > 20000:
                for t in sorted(st)[:-20000]:
                    del st[t]
            self.meta = {"name": meta.get("shortName") or NQ_SYMBOL, "symbol": NQ_SYMBOL,
                         "price": meta.get("regularMarketPrice"), "time": meta.get("regularMarketTime"),
                         "delayed_note": "Yahoo CME 行情延遲約 10 分鐘"}

    def bars(self, tf: str) -> list[dict]:
        src = {"jb": "1m", "15m": "15m", "60m": "60m", "240m": "60m", "1d": "1d", "1wk": "1wk"}[tf]
        self._refresh(src)
        live = self._rt_live()
        if live and src != "1m":
            self._refresh("1m")  # 接縫那一根要用 Yahoo 1 分 K 補前半段
        with self.lock:
            out = [self.store[src][t] for t in sorted(self.store[src])]
            m1 = [self.store["1m"][t] for t in sorted(self.store["1m"])] if live else []
            rt = [dict(self.rt[t]) for t in sorted(self.rt)] if live else []
        if tf == "240m":
            out = B.merge(out, B.cme_bucket(240))
        if live:
            key = {
                "jb": lambda b: b["t"],
                "15m": lambda b: b["t"] - b["t"] % 900,
                "60m": lambda b: b["t"] - b["t"] % 3600,
                "240m": B.cme_bucket(240),
                "1d": B.daily_key(B.cme_trade_date),
                "1wk": lambda b: B.week_key({"t": B.daily_key(B.cme_trade_date)(b)}),
            }[tf]
            out = B.overlay_realtime(out, m1, rt, key)
            diff = B.basis_check(m1, rt)
            self.rt_info["basis"] = diff
        if tf == "jb":
            out = out[-MAX_1M_BARS:]
        return out

    def status(self) -> dict:
        m = dict(self.meta)
        if self._rt_live():
            info = self.rt_info
            m["realtime"] = info
            m["delayed_note"] = f"即時：{info['source']}{(' ' + info['contract']) if info['contract'] else ''}（較早的歷史用 Yahoo）"
            if info.get("basis") is not None and abs(info["basis"]) > 20:
                m["warning"] = f"券商報價和 Yahoo 同一分鐘差 {info['basis']:+.2f} 點，合約月份可能不同"
        return m


# ================================================================ 台指期
class TXFeed:
    def __init__(self, backfill_days: int):
        self.lock = threading.Lock()
        self.m1: dict[int, dict] = {}
        self.daily: dict[tuple[str, str], dict] = {}   # (日期, day|night) → K
        self.meta: dict = {}
        self.status = "啟動中"
        self.error = ""
        self.backfill_days = backfill_days
        self.dir_1m = os.path.join(DATA, "TX_1m")
        self._dirty: set[str] = set()
        self._load_cache()

    # ---- 快取（一個台北日期一檔）
    def _load_cache(self):
        if not os.path.isdir(self.dir_1m):
            return
        for fn in sorted(os.listdir(self.dir_1m)):
            if fn.endswith(".json") and fn[:8].isdigit():
                for b in _read_json(os.path.join(self.dir_1m, fn), []):
                    self.m1[b["t"]] = b
        for k, v in _read_json(os.path.join(DATA, "TX_daily.json"), {}).items():
            d, s = k.split("|")
            self.daily[(d, s)] = v

    def _mark(self, bars):
        for b in bars:
            self._dirty.add(B.to_tpe(b["t"]).strftime("%Y%m%d"))

    def _flush(self):
        with self.lock:
            days, self._dirty = self._dirty, set()
            for day in days:
                lo = B.tpe_ts(int(day[:4]), int(day[4:6]), int(day[6:]))
                rows = [self.m1[t] for t in sorted(self.m1) if lo <= t < lo + 86400]
                _write_json(os.path.join(self.dir_1m, day + ".json"), rows)
            daily = {f"{d}|{s}": v for (d, s), v in self.daily.items()}
        _write_json(os.path.join(DATA, "TX_daily.json"), daily)

    # ---- 背景工作
    def start(self):
        threading.Thread(target=self._live_loop, daemon=True).start()
        threading.Thread(target=self._history_job, daemon=True).start()

    def _live_loop(self):
        last_flush = 0.0
        while True:
            wait = 60
            try:
                now = time.time()
                sess = B.tx_session(int(now))
                for night in (False, True):
                    # 盤中每 5 秒；收盤後每分鐘補一次（夜盤 MIS 會保留到下一個夜盤開始前）
                    if sess and (sess[0] == "night") == night:
                        wait = 5
                    elif now - self.meta.get(f"polled_{night}", 0) < 300:
                        continue
                    front = F.fetch_front_symbol(night)
                    if not front:
                        continue
                    bars = F.fetch_mis_1m(front["symbol"])
                    with self.lock:
                        B.upsert(self.m1, bars)
                        self._mark(bars)
                        self.meta[f"polled_{night}"] = now
                        if sess and (sess[0] == "night") == night or "symbol" not in self.meta:
                            self.meta.update({"symbol": front["symbol"], "name": front["name"],
                                              "price": front["last"], "updated": int(now)})
                self.error = ""
            except Exception as e:
                self.error = f"期交所 MIS：{e}"
                log("TX live", self.error)
                wait = 15
            if time.time() - last_flush > 30:
                self._flush()
                last_flush = time.time()
            time.sleep(wait)

    def _history_job(self):
        try:
            self._backfill_ticks()
            self._load_daily()
            self.status = "完成"
        except Exception:
            self.status = "歷史資料部分失敗"
            log("TX history", traceback.format_exc())
        self._flush()
        while True:  # 每 15 分鐘更新本月日行情（今天收盤後會出現）
            time.sleep(900)
            try:
                today = dt.date.today()
                self._daily_range(today.replace(day=1), today + dt.timedelta(days=1))
                self._flush()
            except Exception as e:
                log("TX daily", e)

    def _backfill_ticks(self):
        done_path = os.path.join(self.dir_1m, "_done.json")
        done = set(_read_json(done_path, []))
        d = dt.date.today()
        found = tried = 0
        while found < self.backfill_days and tried < self.backfill_days * 2 + 10:
            tried += 1
            if d.weekday() < 5:
                key = d.isoformat()
                if key in done:
                    found += 1
                else:
                    self.status = f"回補分 K：{key}"
                    rows = F.fetch_daily_ticks(d)
                    if rows:
                        with self.lock:
                            for b in rows:
                                self.m1.setdefault(b["t"], b)  # 即時抓到的優先
                            self._mark(rows)
                        found += 1
                        if d < dt.date.today():
                            done.add(key)
                            _write_json(done_path, sorted(done))
                        self._flush()
            d -= dt.timedelta(days=1)

    def _daily_range(self, a: dt.date, b: dt.date):
        rows = F.fetch_fut_daily(a, b)
        with self.lock:
            self.daily.update(rows)

    def _load_daily(self, years: int = 3):
        """一次抓一個月（期交所有區間限制），過去的月份抓過就不再抓。"""
        today = dt.date.today()
        have = {d[:7] for d, _ in self.daily}
        y, m = today.year - years, today.month
        while (y, m) <= (today.year, today.month):
            a = dt.date(y, m, 1)
            b = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
            ym = a.strftime("%Y-%m")
            if ym not in have or (y, m) == (today.year, today.month):
                self.status = f"下載日行情：{ym}"
                try:
                    self._daily_range(a, min(b, today + dt.timedelta(days=1)))
                except Exception as e:
                    log("TX daily", ym, e)
                time.sleep(0.4)
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)

    # ---- 輸出
    def _daily_bars(self, full: bool) -> list[dict]:
        with self.lock:
            daily = dict(self.daily)
            m1 = [self.m1[t] for t in sorted(self.m1)]
        # 日行情沒有的（今天盤中、昨晚夜盤）用 1 分 K 自己算
        derived: dict[tuple[str, str], list] = {}
        for b in m1:
            td = B.tx_trade_date(b["t"])
            if td and (td[0].isoformat(), td[1]) not in daily:
                derived.setdefault((td[0].isoformat(), td[1]), []).append(b)
        for k, rows in derived.items():
            mb = B.merge(rows, lambda _: 0)[0]
            daily[k] = {kk: mb[kk] for kk in ("o", "h", "l", "c", "v")}
        out = []
        for date in sorted({d for d, _ in daily}):
            day, night = daily.get((date, "day")), daily.get((date, "night"))
            if full:
                parts = [p for p in (night, day) if p]
            else:
                parts = [day] if day else []
            if not parts:
                continue
            y, mo, d = map(int, date.split("-"))
            out.append({"t": B.date_ts(dt.date(y, mo, d)), "o": parts[0]["o"], "c": parts[-1]["c"],
                        "h": max(p["h"] for p in parts), "l": min(p["l"] for p in parts),
                        "v": sum(p["v"] for p in parts)})
        return out

    def bars(self, tf: str, full: bool) -> list[dict]:
        if tf in ("1d", "1wk"):
            d = self._daily_bars(full)
            return d if tf == "1d" else B.merge(d, B.week_key)
        with self.lock:
            m1 = [self.m1[t] for t in sorted(self.m1)]
        if tf == "jb":
            return m1[-MAX_1M_BARS:]
        return B.merge(m1, B.tx_bucket({"15m": 15, "60m": 60, "240m": 240}[tf]))


# ================================================================ 事件
class Events:
    def __init__(self):
        self.auto: list[dict] = []
        self.errors: list[str] = []
        self.user_path = os.path.join(DATA, "events_user.json")
        self.seed_path = os.path.join(HERE, "events_manual.json")

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            auto, errs = [], []
            jobs = [("FOMC", F.fetch_fomc), ("央行", F.fetch_cbc)]
            if F.bls_contact():
                jobs.append(("BLS", lambda: F.fetch_bls(F.bls_contact())))
            for name, fn in jobs:
                try:
                    auto += fn()
                except Exception as e:
                    errs.append(f"{name}：{e}")
                    log("events", name, e)
            self.auto, self.errors = auto, errs
            time.sleep(6 * 3600)

    def user(self) -> list[dict]:
        return _read_json(self.user_path, [])

    def all(self) -> list[dict]:
        seed = [dict(e, editable=False) for e in _read_json(self.seed_path, {}).get("events", [])]
        for e in seed:
            if "ts" not in e and "taipei" in e:
                d = dt.datetime.strptime(e["taipei"], "%Y-%m-%d %H:%M")
                e["ts"] = B.tpe_ts(d.year, d.month, d.day, d.hour, d.minute)
        user = [dict(e, editable=True) for e in self.user()]
        seen, out = set(), []
        for e in sorted(self.auto + seed + user, key=lambda e: e["ts"]):
            k = (e["ts"], e["kind"])
            if k not in seen:
                seen.add(k)
                out.append(e)
        return out

    def save_user(self, rows: list[dict]):
        clean = [{"ts": int(r["ts"]), "kind": str(r.get("kind", "自訂"))[:12],
                  "title": str(r.get("title", ""))[:80], "source": str(r.get("source", ""))[:300]}
                 for r in rows]
        _write_json(self.user_path, clean)


# ================================================================ HTTP
class App:
    def __init__(self, backfill_days: int):
        self.nq = NQFeed()
        self.tx = TXFeed(backfill_days)
        self.events = Events()
        self.drawings_path = os.path.join(DATA, "drawings.json")

    def start(self):
        self.tx.start()
        self.events.start()

    def chart(self, tf: str, full: bool, jb_nq: float = 20, jb_tx: float = 30) -> dict:
        if tf not in TFS:
            raise ValueError("tf")
        nq, tx = self.nq.bars(tf), self.tx.bars(tf, full)
        out = {
            "tf": tf, "server_time": int(time.time()),
            "nq": {"bars": nq, "meta": self.nq.status(), "error": self.nq.error},
            "tx": {"bars": tx, "meta": {k: v for k, v in self.tx.meta.items() if not k.startswith("polled")},
                   "status": self.tx.status, "error": self.tx.error},
        }
        if tf == "jb":  # 江波：轉折線（反向超過門檻點數才算轉折）
            out["nq"]["zz"] = B.zigzag(nq, jb_nq)
            out["tx"]["zz"] = B.zigzag(tx, jb_tx)
        return out


MIME = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".txt": "text/plain; charset=utf-8"}


def lan_ip() -> str:
    """這台電腦在區域網路的 IP（UDP connect 不會真的送封包）。"""
    import socket
    sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sk.connect(("192.168.0.1", 80))
        return sk.getsockname()[0]
    except OSError:
        return "這台電腦的IP"
    finally:
        sk.close()


def make_handler(app: App, lan: bool = False):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body: bytes, ctype="application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == "/api/chart":
                    return self._json(app.chart(q.get("tf", "15m"), q.get("txmode", "day") == "full",
                                               float(q.get("jbnq", 20)), float(q.get("jbtx", 30))))
                if u.path == "/api/events":
                    return self._json({"events": app.events.all(), "errors": app.events.errors,
                                       "bls": bool(F.bls_contact())})
                if u.path == "/api/drawings":
                    return self._json(_read_json(app.drawings_path, {}))
                path = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
                full = os.path.normpath(os.path.join(STATIC, path))
                if not full.startswith(STATIC) or not os.path.isfile(full):
                    return self._send(404, b"not found", MIME[".txt"])
                with open(full, "rb") as f:
                    return self._send(200, f.read(), MIME.get(os.path.splitext(full)[1], "application/octet-stream"))
            except Exception as e:
                log("GET", u.path, traceback.format_exc())
                return self._json({"error": str(e)}, 500)

        def do_POST(self):
            u = urlparse(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            if n > 2_000_000:
                return self._json({"error": "too large"}, 413)
            try:
                body = json.loads(self.rfile.read(n) or b"null")
                if u.path == "/api/drawings" and isinstance(body, dict):
                    _write_json(app.drawings_path, body)
                    return self._json({"ok": True})
                if u.path == "/api/push/nq" and self.client_address[0] not in ("127.0.0.1", "::1"):
                    return self._json({"error": "只接受本機推送"}, 403)
                if u.path == "/api/push/nq" and isinstance(body, dict):
                    return self._json(app.nq.push(body))
                if u.path == "/api/events" and isinstance(body, list):
                    app.events.save_user(body)
                    return self._json({"ok": True})
                return self._json({"error": "bad request"}, 400)
            except Exception as e:
                return self._json({"error": str(e)}, 400)
    return H


def main(argv=None):
    ap = argparse.ArgumentParser(description="NQ × 台指期 即時看盤")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--backfill-days", type=int, default=15, help="台指期分 K 回補幾個交易日（期交所只留約 30 天）")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--lan", action="store_true", help="讓同一個 Wi-Fi 的手機也能看（綁 0.0.0.0）")
    a = ap.parse_args(argv)
    if a.lan:
        a.host = "0.0.0.0"
    app = App(a.backfill_days)
    app.start()
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(app, lan=a.lan))
    url = f"http://127.0.0.1:{a.port}/" if a.lan else f"http://{a.host}:{a.port}/"
    log("看盤工具已啟動：", url, "（Ctrl+C 結束）")
    if a.lan:
        log("手機（要連同一個 Wi-Fi）打開：", f"http://{lan_ip()}:{a.port}/")
        log("Windows 若跳出防火牆詢問，請勾「私人網路」後按允許。")
    if not a.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        app.tx._flush()


if __name__ == "__main__":
    main()

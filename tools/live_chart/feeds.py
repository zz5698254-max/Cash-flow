"""行情與事件來源（都是官方或公開的端點；只用標準函式庫）。

- NQ：Yahoo Finance chart API（NQ=F 連續近月；CME 行情**延遲約 10 分鐘**）。
- 台指期即時：期交所 MIS（mis.taifex.com.tw）getQuoteList 找近月代號、getChartData1M 拿當盤 1 分 K。
- 台指期分 K 回補：期交所「每日期貨每筆成交資料」Daily_YYYY_MM_DD.zip（約 30 個交易日內）。
- 台指期日 K：期交所「期貨每日交易行情」下載 futDataDown（一般／盤後分列）。
- 事件：聯準會 FOMC 行事曆、央行理監事會決議新聞稿；BLS（CPI、非農）擋程式抓取，
  設了環境變數 CASHFLOW_BLS_CONTACT（你的聯絡信箱，BLS 要求放在 User-Agent）才去抓。

parse_* 是純函式（測試用）；fetch_* 才連網路。
"""

from __future__ import annotations

import datetime as dt
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from . import bars as B

UA = "Mozilla/5.0"  # 2026-12：完整瀏覽器字串會被 Yahoo 擋，通用字串可以


def http(url: str, data: bytes | None = None, headers: dict | None = None, timeout: int = 30) -> bytes:
    h = {"User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ================================================================ Yahoo（NQ）
_yahoo_turn = [0]


def fetch_yahoo(symbol: str, interval: str, range_: str) -> dict:
    q = urllib.parse.urlencode({"interval": interval, "range": range_, "includePrePost": "true"})
    last: Exception | None = None
    for attempt in range(3):
        _yahoo_turn[0] ^= 1  # query1／query2 的限流分開算，輪流用
        host = "query1" if _yahoo_turn[0] else "query2"
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?{q}"
        try:
            return json.loads(http(url))
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 429:
                raise
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Yahoo {symbol} {interval}：{last}")


def parse_yahoo(doc: dict) -> tuple[list[dict], dict]:
    """Yahoo chart JSON → (K 線, meta)。最後一筆常是「現在」的即時點（時間不在格線上），
    由呼叫端用聚合鍵併回所屬那一根。"""
    res = doc["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(res.get("timestamp") or []):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        v = (q.get("volume") or [None] * (i + 1))[i] or 0
        out.append({"t": int(t), "o": float(o), "h": float(h), "l": float(l), "c": float(c), "v": float(v)})
    return out, res.get("meta", {})


# ================================================================ 期交所 MIS（台指期即時）
MIS = "https://mis.taifex.com.tw/futures/api/"


def _mis(endpoint: str, body: dict) -> dict:
    raw = http(MIS + endpoint, json.dumps(body).encode(), {"Content-Type": "application/json"})
    d = json.loads(raw)
    if d.get("RtCode") != "0":
        raise RuntimeError(f"MIS {endpoint}：{d.get('RtMsg')}")
    return d["RtData"]


def parse_front_symbol(quote_list: dict) -> dict | None:
    """getQuoteList → 近月台指期（清單第一個不是現貨的）。"""
    for q in quote_list.get("QuoteList", []):
        sid = q.get("SymbolID", "")
        if sid.startswith("TXF") and not sid.endswith(("-S", "-P")):
            return {"symbol": sid, "name": q.get("DispCName", ""), "date": q.get("CDate", ""),
                    "last": q.get("CLastPrice", ""), "time": q.get("CTime", "")}
    return None


def fetch_front_symbol(night: bool) -> dict | None:
    body = {"MarketType": "1" if night else "0", "SymbolType": "F", "KindID": "1", "CID": "TXF",
            "ExpireMonth": "", "RowSize": "全部", "PageNo": "", "SortColumn": "", "AscDesc": "A"}
    return parse_front_symbol(_mis("getQuoteList", body))


def parse_mis_1m(rt: dict) -> list[dict]:
    """getChartData1M → 1 分 K。Ticks 的 T 是「這一分鐘結束」的時間（084600 = 08:45～08:46），
    也會出現 046000 這種寫法（= 05:00）。夜盤 CDate 是開盤那天，00:00～05:00 屬於隔天。"""
    q = rt.get("Quote", {})
    base = dt.datetime.strptime(q["CDate"], "%Y%m%d").date()
    night = rt.get("SymbolID", "").endswith("-M")
    fields = rt.get("Field") or ["T", "O", "H", "L", "C", "V"]
    idx = {f: i for i, f in enumerate(fields)}
    out = []
    for tk in rt.get("Ticks", []):
        s = tk[idx["T"]].zfill(6)
        hh, mm = int(s[:2]), int(s[2:4])
        d = base + dt.timedelta(days=1) if night and hh < 15 else base
        end = B.tpe_ts(d.year, d.month, d.day) + hh * 3600 + mm * 60
        start = B.clamp_tx_minute(end - 60)
        out.append({"t": start, "o": float(tk[idx["O"]]), "h": float(tk[idx["H"]]),
                    "l": float(tk[idx["L"]]), "c": float(tk[idx["C"]]), "v": float(tk[idx["V"]])})
    return B.merge(out)


def fetch_mis_1m(symbol: str) -> list[dict]:
    return parse_mis_1m(_mis("getChartData1M", {"SymbolID": symbol}))


# ================================================================ 期交所每筆成交（分 K 回補）
def daily_zip_url(d: dt.date) -> str:
    return ("https://www.taifex.com.tw/file/taifex/Dailydownload/DailydownloadCSV/"
            f"Daily_{d.year}_{d.month:02d}_{d.day:02d}.zip")


def parse_daily_ticks(csv_bytes: bytes, file_date: dt.date, product: bytes = b"TX") -> list[dict]:
    """每筆成交 CSV → 近月 1 分 K。夜盤（成交日期不是檔案日期）和日盤各自取「最近的單一月份」，
    價差單（月份有 /）不算。成交數量欄是買賣合計（B+S），所以除以 2。"""
    fd = file_date.strftime("%Y%m%d").encode()
    rows: dict[str, dict[str, list]] = {"night": {}, "day": {}}
    pat = b"," + product + b" "
    for line in csv_bytes.split(b"\n"):
        if pat not in line[:20]:
            continue
        p = line.split(b",")
        if len(p) < 6 or p[1].strip() != product:
            continue
        month = p[2].strip()
        if b"/" in month:
            continue
        sess = "day" if p[0] == fd else "night"
        rows[sess].setdefault(month.decode(), []).append(p)
    out = []
    for sess, by_month in rows.items():
        if not by_month:
            continue
        front = min(by_month)
        for p in by_month[front]:
            ds, ts_ = p[0].decode(), p[3].decode().strip().zfill(6)
            sec = B.tpe_ts(int(ds[:4]), int(ds[4:6]), int(ds[6:8]), int(ts_[:2]), int(ts_[2:4]))
            sec = B.clamp_tx_minute(sec)
            price = float(p[4])
            out.append({"t": sec, "o": price, "h": price, "l": price, "c": price, "v": int(p[5]) / 2})
    return B.merge(out)


def fetch_daily_ticks(d: dt.date) -> list[dict] | None:
    """抓不到（假日、超過 30 天）回 None。"""
    try:
        raw = http(daily_zip_url(d), timeout=90)
    except urllib.error.HTTPError:
        return None
    if not raw.startswith(b"PK"):
        return None
    z = zipfile.ZipFile(io.BytesIO(raw))
    names = [n for n in z.namelist() if n.lower().endswith(".csv")]
    if not names:
        return None
    return parse_daily_ticks(z.read(names[0]), d)


# ================================================================ 期交所日行情（日 K）
def parse_fut_daily(text: str, product: str = "TX") -> dict[tuple[str, str], dict]:
    """futDataDown CSV → {(日期 YYYY-MM-DD, 'day'|'night'): K}，每個日期、時段取最近的單一月份。
    盤後那列的日期是它所屬的交易日（例如 12/14 的盤後 = 12/11 15:00 ～ 12/12 05:00）。"""
    best: dict[tuple[str, str], tuple[str, dict]] = {}
    for line in text.splitlines()[1:]:
        p = [x.strip() for x in line.split(",")]
        if len(p) < 18 or p[1] != product or "/" in p[2] or "-" in (p[3], p[4], p[5], p[6]):
            continue
        try:
            o, h, l, c, v = float(p[3]), float(p[4]), float(p[5]), float(p[6]), float(p[9])
        except ValueError:
            continue
        sess = "night" if p[17] == "盤後" else "day"
        date = p[0].replace("/", "-")
        k = (date, sess)
        if k not in best or p[2] < best[k][0]:
            best[k] = (p[2], {"o": o, "h": h, "l": l, "c": c, "v": v, "month": p[2]})
    return {k: v[1] for k, v in best.items()}


def fetch_fut_daily(start: dt.date, end: dt.date) -> dict[tuple[str, str], dict]:
    body = urllib.parse.urlencode({
        "down_type": "1", "commodity_id": "TX", "commodity_id2": "",
        "queryStartDate": start.strftime("%Y/%m/%d"), "queryEndDate": end.strftime("%Y/%m/%d"),
    }).encode()
    raw = http("https://www.taifex.com.tw/cht/3/futDataDown", body,
               {"Content-Type": "application/x-www-form-urlencoded"}, timeout=60)
    if raw.lstrip()[:1] == b"<":  # 錯誤時回 HTML（例如「日期時間錯誤」）
        raise RuntimeError(f"futDataDown {start}～{end} 回傳 HTML")
    return parse_fut_daily(raw.decode("big5", "replace"))


# ================================================================ 事件
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}


def parse_fomc(html: str) -> list[dict]:
    """聯準會 FOMC 行事曆 → 每次會議的決議時間（第二天美東 14:00）。* = 有經濟預測（點陣圖）。"""
    out = []
    for ym in re.finditer(r">(\d{4}) FOMC Meetings<", html):
        year = int(ym.group(1))
        nxt = re.search(r">\d{4} FOMC Meetings<", html[ym.end():])
        block = html[ym.end(): ym.end() + nxt.start()] if nxt else html[ym.end():]
        for m in re.finditer(
                r'fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>.*?fomc-meeting__date[^>]*>([^<]+)<',
                block, re.S):
            months = [MONTHS.get(_full(x.strip())) for x in m.group(1).split("/")]
            dates = m.group(2).strip()
            if not re.match(r"^\d", dates) or None in months:
                continue
            sep = "*" in dates
            nums = [int(x) for x in re.findall(r"\d+", dates)]
            if not nums:
                continue
            mon = months[-1] if len(months) > 1 and nums[-1] < nums[0] else months[0]
            day = nums[-1]
            ts = B.et_ts(year, mon, day, 14, 0)
            out.append({"ts": ts, "kind": "FOMC", "title": "FOMC 決議" + ("（含點陣圖）" if sep else ""),
                        "source": "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"})
    return sorted({e["ts"]: e for e in out}.values(), key=lambda e: e["ts"])


def _full(name: str) -> str:
    n = name.lower()
    for full in MONTHS:
        if full.startswith(n[:3]):
            return full
    return n


def fetch_fomc() -> list[dict]:
    return parse_fomc(http("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm").decode("utf-8", "replace"))


def parse_cbc(html: str) -> list[dict]:
    """央行「理監事聯席會議決議」列表 → 每次決議新聞稿的日期（時間標 16:00，約略）。"""
    out = []
    for m in re.finditer(r"<time>(\d{4})-(\d{2})-(\d{2})</time>\s*<a href=\"([^\"]+)\"[^>]*title=\"([^\"]+)\"", html):
        title = m.group(5)
        if "決議新聞稿" not in title:
            continue
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        out.append({"ts": B.tpe_ts(y, mo, d, 16, 0), "kind": "央行", "title": "台灣央行理監事會（利率決議）",
                    "source": "https://www.cbc.gov.tw" + m.group(4), "approx_time": True})
    return out


def fetch_cbc(pages: int = 2) -> list[dict]:
    out = []
    for i in range(1, pages + 1):
        out += parse_cbc(http(f"https://www.cbc.gov.tw/tw/lp-357-{i}.html").decode("utf-8", "replace"))
    return out


_BLS_MON = {m[:3]: i for m, i in MONTHS.items()}


def parse_bls_schedule(html: str, kind: str, title: str, url: str) -> list[dict]:
    """BLS 發布排程表：一列有「發布日期」和「08:30 AM」→ 事件（美東時間）。格式未在本環境實測。"""
    out = []
    pat = re.compile(r"([A-Z][a-z]{2})\.?[a-z]*\s+(\d{1,2}),\s+(\d{4})\s*</td>\s*<td[^>]*>\s*(\d{1,2}):(\d{2})\s*([AP])M", re.S)
    for m in pat.finditer(html):
        mon = _BLS_MON.get(m.group(1).lower())
        if not mon:
            continue
        hh = int(m.group(4)) % 12 + (12 if m.group(6) == "P" else 0)
        out.append({"ts": B.et_ts(int(m.group(3)), mon, int(m.group(2)), hh, int(m.group(5))),
                    "kind": kind, "title": title, "source": url})
    return out


def fetch_bls(contact: str) -> list[dict]:
    out = []
    for slug, kind, title in (("cpi", "CPI", "美國 CPI"), ("empsit", "非農", "美國非農就業")):
        url = f"https://www.bls.gov/schedule/news_release/{slug}.htm"
        raw = http(url, headers={"User-Agent": f"CashFlowChart/1.0 ({contact})"})
        out += parse_bls_schedule(raw.decode("utf-8", "replace"), kind, title, url)
    return out


def bls_contact() -> str:
    return os.environ.get("CASHFLOW_BLS_CONTACT", "").strip()

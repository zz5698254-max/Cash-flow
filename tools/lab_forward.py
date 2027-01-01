"""往後追蹤（使用者 2027-01-02 同意破例）：兩個過 A、B、沒過 C 的想法，用 2027 年的新資料記錄。**只記錄：不出訊號、不進看盤頁、不進每晚名單。**

看新資料以前寫死的規則（不要改；2027-01-02 訂）：
  想法：t_10cheap（10:00 空，一檔占股價 ≤0.15%、跌破均價）、t_adr_vwap（09:30 空，平常日振幅 ≥6%、跌破均價）。檔案內容用 HASH 鎖住，改過就不能跑。
  期間：2027-01-04 起，每個交易日、每一檔合條件的都記，不挑。成交、停損、成本、滑價、鎖漲停的算法全部用 lab.play，和 A、B、C 一樣。
  什麼時候看：每個想法滿 60 筆才看平均，之前只印筆數，不提早下結論。
  60 筆時：扣滑價平均 ≤0 → 停止追蹤、寫進筆記；>0 → 向使用者報告，繼續記。
  60 筆本身證明不了什麼（一筆的起伏約 3～4%，平均的誤差約 0.5%），所以要提議放進看盤，還要 C（2026）＋2027 合起來的 t 過當初 C 那關的門檻（BAR）、
  而且 2027 進出各滑一檔之後還是正的。要不要用由使用者決定。
資料：名單＝證交所＋櫃買中心全市場（同 market_universe，名單 A、收盤 ≥50、昨漲 ≥3%），5 分 K＝Yahoo（只保留最近 60 天，超過約兩個月沒跑就會漏）。
  Yahoo 第一根常沒有成交量，用「官方全天量 − 其他根」補；價格四捨五入到分，平盤價才不會被誤判成平盤下。
  2026-12-14～18 對帳：兩邊都有的 24 筆報酬全部一樣；單邊的 3 筆＝永豐沒抓那檔、舊的暫停名單漏一檔、均價只差 0.02% 被補的量翻過去。

  python tools/lab_forward.py update       # 補到最新一個有收盤資料的交易日（每次實驗室排程先跑）
  python tools/lab_forward.py show         # 進度
  python tools/lab_forward.py check        # 對帳：拿 2026-12 已經看過的日子，Yahoo 走同一條路，和實驗室（永豐）比
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import os
import pickle
import sys
import time
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lab as L  # noqa: E402
import market_data as MD  # noqa: E402
import market_universe as U  # noqa: E402

START = dt.date(2027, 1, 4)
HASH = {"t_10cheap": "1f16853dcb05", "t_adr_vwap": "3cc033255556"}
BAR = {"t_10cheap": 2.24, "t_adr_vwap": 2.33}
ENOUGH, GIVE_UP = 60, 10                                                        # 滿幾筆才看；抓不到的股票等幾天就放棄（記下來）
LOG, DAYS = f"{L.ROOT}/knowledge/lab/forward.csv", f"{L.ROOT}/knowledge/lab/forward_days.csv"
TMP = f"{L.ROOT}/data/raw/nightly/forward"
F_LOG = ["day", "sym", "idea", "in_i", "px", "stop", "ex", "why", "gross", "net", "net2"]   # net＝進出各滑半檔、net2＝各滑一檔
F_DAYS = ["day", "cand", "got", "trades", "missing"]


# ---------- 資料 ----------

def clean(src: str, dst: str, vol: dict) -> None:
    """Yahoo 5 分 K → 價格四捨五入到分、補第一根的量。vol：{日期: 官方全天成交股數}"""
    B = MD.load(src)
    rest: dict = {}
    first: dict = {}
    for b in B:
        d = b.time(8).date()
        rest[d] = rest.get(d, 0) + b.volume
        first.setdefault(d, b.ts)
    v = [b.volume or (max(0., vol.get(b.time(8).date(), 0) - rest[b.time(8).date()]) if first[b.time(8).date()] == b.ts else 0.) for b in B]
    q = {k: [round(getattr(b, k), 2) for b in B] for k in ("open", "high", "low", "close")}
    with open(dst, "w", encoding="utf-8") as f:
        json.dump({"chart": {"result": [{"timestamp": [b.ts for b in B], "indicators": {"quote": [{**q, "volume": v}]}}], "error": None}}, f)


def bars_of(sym: str, need: dt.date, vol: dict) -> str | None:
    """這檔到 need 那天的 5 分 K（整理過的檔）；Yahoo 沒有回 None。"""
    raw, out = f"{TMP}/{sym}_5m_60d.json", f"{TMP}/{sym}_5m.json"
    fresh = os.path.exists(raw) and dt.datetime.fromtimestamp(os.path.getmtime(raw)) > dt.datetime.combine(need, dt.time(14, 0))
    if not fresh:
        try:
            MD.fetch(sym, "60d", "5m", TMP, tries=3, base_wait=20)
        except (urllib.error.HTTPError, RuntimeError, ValueError):
            return None
        time.sleep(.7)
    try:
        clean(raw, out, vol)
    except (KeyError, TypeError, IndexError):
        return None
    return out


def halts(a: dt.date, b: dt.date) -> dict:
    """暫停先賣後買的期間（上市；和 C 用的同一個來源）：{代號: [(起, 迄)]}"""
    import margin_fetch as MF
    import margin_study as G
    j = MF.get(f"https://www.twse.com.tw/rwd/zh/dayTrading/TWTBAU2?startDate={a - dt.timedelta(days=30):%Y%m%d}&endDate={b:%Y%m%d}&response=json")
    if j.get("stat") != "OK":
        raise RuntimeError(f"暫停先賣後買名單抓不到：{j.get('stat')}")
    out: dict = {}
    for r in j.get("data") or []:
        out.setdefault(r[0].strip(), []).append((G.roc(r[2]), G.roc(r[3])))
    return out


def lists(a: dt.date, b: dt.date) -> tuple[list, dict]:
    """官方全市場名單：[{day, rows}]、{代號: {日期: 成交股數}}；會把還沒抓的日子抓齊（到 b）。"""
    d = max(dt.date.fromisoformat(f[:-5]) for f in os.listdir(U.CACHE) if f[:2] == "20") + dt.timedelta(days=1)
    while d <= b:
        if d.weekday() < 5:
            U.fetch_day(d)
        d += dt.timedelta(days=1)
    D = U.load_days(a - dt.timedelta(days=100), b)
    vol: dict = {}
    for day, x in D:
        for s, v in x.items():
            vol.setdefault(s, {})[day] = v[0]
    return U.build_lists(D, U.listed_shares()), vol


def cands(x: dict) -> dict:
    """前一個交易日的名單 → 隔天要看的股票（格式同 pit_lists.csv 的一列）"""
    return {s: {"close": r["close"], "chg": r["chg"], "rank": r["rank"], "turnover": r["to"]} for s, r in x["rows"].items()
            if r["A"] and r["close"] >= 50 and r["chg"] is not None and round(r["chg"], 4) >= .03}


def rows_of(sym: str, path: str, u: dt.date, r: dict, days: list, halt: dict) -> list:
    """用實驗室的 lab.one 整理出一個股票日；只是把「哪一關」放行。"""
    old, L.gate_of = L.gate_of, lambda d: "F"
    try:
        return L.one((sym, [path], {u: r}, dict(zip(days[1:], days)), dict(zip(days, days[1:])), {}, halt.get(sym.split(".")[0], [])))
    finally:
        L.gate_of = old


# ---------- 模擬 ----------

def idea_of(name: str):
    path = f"{L.IDEAS}/{name}.py"
    with open(path, "rb") as f:
        h = hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()[:12]
    if h != HASH[name]:
        raise SystemExit(f"{name} 的檔案改過了（{h}），追蹤的規則是鎖住的")
    return L.load_idea(path)


def trade(r: dict, idea) -> dict | None:
    got: list = []

    class Spy:
        @staticmethod
        def entry(c):
            s = idea.entry(c)
            if s and not got:
                got.append((len(c.bars), s[1]))
            return s
    t = L.play(r, Spy)
    if not t:
        return None
    b = r["bars"][got[0][0]]
    ex = b[1] * (1 + t["side"] * t["g"])
    return {"day": t["day"], "sym": t["sym"], "in_i": b[0], "px": b[1], "stop": round(got[0][1], 2), "ex": round(ex, 2), "why": t["why"], "gross": t["g"], "net": t["r"],
            "net2": t["r"] - (L.M.tick(b[1]) + L.M.tick(ex)) / 2 / b[1], "no": r["no"]}


def run_day(d: dt.date, X: list, vol: dict, halt: dict) -> tuple:
    """(候選檔數, 有資料的檔數, 交易, 缺的代號)"""
    days = [x["day"] for x in X]
    k = days.index(d)
    C = cands(X[k - 1])
    T, miss = [], []
    for s, r in sorted(C.items()):
        if not vol.get(s, {}).get(d):                                          # 官方沒有成交（停牌），不是缺資料
            continue
        p = bars_of(s, days[-1], vol.get(s, {}))
        if not p or d not in L.sessions(p):
            miss.append(s)
            continue
        for o in rows_of(s, p, days[k - 1], r, days, halt):
            T += [{**t, "idea": n} for n in HASH if (t := trade(o, idea_of(n)))]
    return len(C), len(C) - len(miss), T, miss


# ---------- 記帳 ----------

def read(p: str) -> list:
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def append(p: str, fields: list, rows: list) -> None:
    new = not os.path.exists(p)
    with open(p, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fields, lineterminator="\n", extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerows(rows)


def update(today: dt.date | None = None) -> None:
    now = dt.datetime.now()
    today = today or now.date()
    last = today if now.hour >= 18 and today == now.date() else today - dt.timedelta(days=1)    # 當天的官方資料晚上才齊；太早抓會被記成休市
    if last < START:
        print(f"還沒到：第一個要記的交易日是 {START}")
        return
    os.makedirs(TMP, exist_ok=True)
    X, vol = lists(START, last)
    done = {r["day"] for r in read(DAYS)}
    todo = [x["day"] for x in X if x["day"] >= START and x["day"].isoformat() not in done]
    halt = halts(todo[0], todo[-1]) if todo else {}
    for d in todo:
        n, got, T, miss = run_day(d, X, vol, halt)
        wait = [t["sym"] for t in T if t["why"] == "stuck" and t["no"] is None]
        if (wait or miss) and (today - d).days < GIVE_UP:
            print(f"{d} 先不記：" + (f"收漲停買不回來、要等隔天開盤價 {wait} " if wait else "") + (f"Yahoo 還沒有 {miss}" if miss else ""))
            break                                                              # 照日期順序記，後面的也等
        fm = [{**t, **{k: f"{t[k]:.5f}" for k in ("gross", "net", "net2")}} for t in T]
        append(LOG, F_LOG, sorted(fm, key=lambda t: (t["idea"], t["sym"])))
        append(DAYS, F_DAYS, [{"day": d, "cand": n, "got": got, "trades": len(T), "missing": " ".join(miss)}])
        print(f"{d} 候選 {n} 檔、有 5 分 K {got}、記 {len(T)} 筆")
    show()


def verdict(x: list) -> str:
    """滿 60 筆以前不給平均。x＝[(日期, 扣滑價, 各滑一檔)]"""
    if len(x) < ENOUGH:
        return f"{len(x)}/{ENOUGH} 筆，還沒滿，不看平均"
    m, t = L.tstat([(d, a) for d, a, _ in x])
    return f"{len(x)} 筆 扣滑價 {m:+.2%}（t {t:.2f}） 各滑一檔 {sum(b for *_, b in x) / len(x):+.2%} → " + ("≤0：停止追蹤，寫進筆記" if m <= 0 else "是正的：向使用者報告，繼續記；要提議還要 2026＋2027 合起來過門檻")


def show() -> None:
    R, D = read(LOG), read(DAYS)
    print(f"已記 {len(D)} 個交易日" + (f"（{D[0]['day']}～{D[-1]['day']}）" if D else "") + f"，缺 5 分 K {sum(len(r['missing'].split()) for r in D)} 個股票日")
    for n in HASH:
        x = [(r["day"], float(r["net"]), float(r["net2"])) for r in R if r["idea"] == n]
        print(f"  {n} {L.load_idea(f'{L.IDEAS}/{n}.py').META['name']}：{verdict(x)}；收漲停買不回來 {sum(r['idea'] == n and r['why'] == 'stuck' for r in R)} 筆")


def check(a: dt.date = dt.date(2026, 12, 14), b: dt.date = dt.date(2026, 12, 18)) -> None:
    """同一批日子（C 已經看過的）：Yahoo 走追蹤這條路 vs 實驗室的永豐資料。只比有沒有同一筆、價格一不一樣。"""
    os.makedirs(TMP, exist_ok=True)
    X, vol = lists(a, b)
    halt = halts(a, b)
    lab: dict = {}
    for k in range(L.JOBS):
        with open(f"{L.CACHE}/C{k}.pkl", "rb") as f:
            for r in pickle.load(f):
                if a <= r["day"] <= b and r["chg"] >= .03:
                    lab[r["day"], r["sym"]] = {n: trade(r, idea_of(n)) for n in HASH}
    n = [0] * 5
    for d in [x["day"] for x in X if a <= x["day"] <= b]:
        c, got, T, miss = run_day(d, X, vol, halt)
        Y = {(t["sym"], t["idea"]): t for t in T}
        Z = {(s, i): t for (day, s), v in lab.items() if day == d for i, t in v.items() if t}
        both = Y.keys() & Z.keys()
        same = [k for k in both if abs(Y[k]["gross"] - Z[k]["gross"]) < .0015]
        print(f"{d} 候選 {c}、Yahoo 有 {got}、實驗室有 {sum(k[0] == d for k in lab)}；交易 Yahoo {len(Y)} 實驗室 {len(Z)} 都有 {len(both)}、報酬差 <0.15% 的 {len(same)}；缺 {miss}")
        for k in sorted(Y.keys() ^ Z.keys()):
            print("   只有", "Yahoo" if k in Y else "實驗室", *k, "" if k in Y or (d, k[0]) in lab else "（不在實驗室樣本）")
        for k in sorted(both - set(same)):
            print("   不同", *k, {j: (Y[k][j], Z[k][j]) for j in ("px", "stop", "ex", "why")})
        for i, v in enumerate((len(Y), len(Z), len(both), len(same), len(miss))):
            n[i] += v
    print("合計 Yahoo {} 實驗室 {} 都有 {} 一樣 {} 缺 {}".format(*n))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    {"update": update, "show": show, "check": check}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()

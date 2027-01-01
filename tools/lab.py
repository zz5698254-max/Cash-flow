"""日內策略實驗室：排程每天自己提想法、回測、記帳（使用者 2027-01-01）。規則寫死在這裡，跑實驗的人（Claude 排程）不可以改這個檔。

一個想法＝tools/lab_ideas/<代號>.py：
  META = {"name": 名稱, "why": 為什麼可能有用（看成績以前寫）, "from": 來源}
  def entry(c): 每根 5 分 K 收完叫一次，回 None 或 (方向 -1 空／1 多, 停損價, 停利價或 None)；成交在下一根開盤。一檔一天只做第一次
  def manage(c, p): 可以不寫；進場後每根收完叫一次，回 True ＝下一根開盤出場。p＝{"side","px","stop","i"}
  c 只看得到當下以前的：c.day c.sym c.pc（昨收） c.chg（昨天漲跌） c.rank c.turn（昨天週轉率） c.m0（大盤今天開盤跳空） c.i（現在第幾根，09:00＝0）
    c.bars＝今天到現在 [(第幾根,開,高,低,收,量)]、c.y＝昨天整天、c.d＝前 15～20 天日 K [(開,高,低,收,量)]、c.pre＝昨天以前 45 根收盤
    c.base＝現行策略主打那組的 (進場那根, 停損)，訊號那根收完才看得到，之前是 None

樣本（看成績以前分好）：A 找規則＝2020-04～2023-06＋2024-12～2025-06；B 驗證＝2023-07～2024-11＋2025-07～2025-12；C 最後一關＝2026
  2020～2024-12 只有昨天漲 ≥3% 的；2024-12 以後名單 A（週轉率高）收盤 ≥50 的都有
  2027-01-01 修正（使用者同意）：舊的分 K（sj5m_old）附帶抓了大漲日之前 25 天，那些昨漲不到 3% 的等於先知道後來會大漲，以前有收進來，現在不收（OLD_CHG，門檻同 history_ext.cand）；
  昨漲 ≥3% 但套牢、上市不到 120 天的也是附帶抓到的，一樣不收（wanted，條件同 history_ext.plan）
關卡（程式擋）：每個檔案內容，每關只能看一次；A 過了才能看 B，B 過了才能看 C
  A：≥200 筆、扣滑價平均 >0、t ≥2。B、C：≥60 筆、平均 >0，t 要過「看過這一關的次數」加嚴後的門檻（0.05 ÷ 次數，最少 2）
  C 也過 → 往後追蹤（2027 起的新資料）≥60 筆、方向相同，才向使用者提議；要不要換掉現行策略由使用者決定
成績：扣 2 折手續費、稅、進出各滑半檔。放空只做平盤以上（禁空中）、不做暫停先賣後買的；進場那根已鎖漲跌停的不做；
  空單收在漲停、買不回來的，用隔天開盤價補，沒資料的當作再賠 5%。沒停損就 13:20 那根收盤出（跟現行一樣）。11:00 以後不擋，但 12:30 以後不進場。

  python tools/lab.py build                 # 整理資料（每次有新的分 K 才要）
  python tools/lab.py run <代號> A|B|C       # 跑一關並記帳
  python tools/lab.py board                 # 目前的帳
"""
from __future__ import annotations

import csv
import datetime as dt
import glob
import hashlib
import importlib.util
import json
import math
import os
import pickle
import statistics
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as X  # noqa: E402
import market_data as MD  # noqa: E402
import zone_tool as ZT  # noqa: E402
import zone_tool_mobile as M  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IDEAS, LEDGER = f"{ROOT}/tools/lab_ideas", f"{ROOT}/knowledge/lab/ledger.csv"
CACHE = f"{ROOT}/data/raw/nightly/lab"
FIELDS = ["time", "id", "hash", "gate", "n", "net", "t", "need", "gross", "win", "stop", "per_month", "h1", "h2", "corr", "plus_base", "ok", "name"]
OLD_CHG = .0295
JOBS, LAST, EXIT = 3, 42, 52                                                    # 12:30 以後不進；13:20 那根收盤出
TAX, FEE, STUCK = .0015, .001425 * .2, .05


def gate_of(d: dt.date) -> str | None:
    if d.year == 2026:
        return "C"
    if dt.date(2020, 4, 1) <= d <= dt.date(2023, 6, 30) or dt.date(2024, 12, 1) <= d <= dt.date(2025, 6, 30):
        return "A"
    return "B" if dt.date(2023, 7, 1) <= d <= dt.date(2025, 12, 31) else None


class Ctx:
    __slots__ = ("day", "sym", "pc", "chg", "rank", "turn", "m0", "i", "bars", "y", "d", "pre", "base")


# ---------- 資料 ----------

def sessions(path: str) -> dict:
    out: dict = {}
    for b in MD.load(path):
        m = X.minute_of(b)
        if 0 <= m < X.CONT_END:
            out.setdefault(b.time(8).date(), []).append((m // 5, b.open, b.high, b.low, b.close, b.volume))
    return out


def wanted(bars: list) -> set:
    """日 K → 抓舊分 K 時本來就要的日子：上市滿 120 天、不是套牢（history_ext.plan）。"""
    return {b.time(8).date() for j, b in enumerate(bars) if j >= 120 and not ZT.trapped(ZT.overhead(bars[j - 119:j + 1]))}


def picked_later(path: str, chg: str, u: dt.date, ok: set) -> bool:
    """舊的分 K 裡，昨漲不到 3%、套牢的股票日是因為後來大漲才附帶抓的，不能用。"""
    return os.path.basename(os.path.dirname(path)) == "sj5m_old" and (float(chg or 0) < OLD_CHG or u not in ok)


def one(job: tuple) -> list:
    sym, paths, rows, prev, nxt, m0, halt = job
    out = []
    day = f"{ROOT}/data/raw/daily_old/{sym}_1d_5y.json"
    ok = wanted(MD.load(day)) if os.path.exists(day) else set()
    for path in paths:
        S = sessions(path)
        full = sorted(d for d, q in S.items() if q[-1][0] >= 50)
        for u, r in rows.items():
            d = nxt.get(u)
            if d not in S or gate_of(d) is None or any(o["day"] == d for o in out) or picked_later(path, r["chg"], u, ok):
                continue
            past = [x for x in full if x <= u][-20:]
            q = S[d]
            pc = float(r["close"])
            if len(past) < 15 or past[-1] != u or q[0][0] > 1 or q[-1][0] < 50 or abs(q[0][1] / pc - 1) > .105 or abs(S[u][-1][4] / pc - 1) > .03:
                continue
            c15 = d
            for _ in range(28):                                                # 前 15 天要連續，太舊的不算
                c15 = prev.get(c15, c15)
            past = [x for x in past if x >= c15]
            if len(past) < 15:
                continue
            nd = nxt.get(d)
            out.append({"day": d, "sym": sym, "pc": pc, "chg": float(r["chg"] or 0), "rank": int(r["rank"]), "turn": float(r["turnover"]), "m0": m0.get(d), "bars": q, "y": S[u],
                        "d": [(S[x][0][1], max(b[2] for b in S[x]), min(b[3] for b in S[x]), S[x][-1][4], sum(b[5] for b in S[x])) for x in past],
                        "pre": [b[4] for x in past[-2:] for b in S[x]][-45:], "halt": any(a <= d <= b for a, b in halt), "no": S[nd][0][1] if nd in S else None})
    return out


def baseline() -> dict:
    """現行策略主打那組、平盤以上、空得到的：{(日, 代號): (訊號那根, 停損, 扣滑價報酬)}"""
    import flat_exit_study as F
    ok = {(p["day"], p["sym"]): p["slip"] for p in F.G.load()[0] if F.G.nox(p)}
    out = {}
    for v in F.T.F.held(set()).values():
        k = (v["day"], v["sym"])
        if k in ok and v["up"] and v["pos"] == 2 and not v["b"]["over"] and v["px"] >= v["pc"] - 1e-9:
            out[k] = (v["d"][v["e"]][0] - 1, v["st"], v["r2"] - ok[k])
    return out


def build() -> None:
    import idea_scan_study as I
    import margin_study as G
    with open(I.IDX, encoding="utf-8") as f:
        tw = I.series(json.load(f)["^TWII"], 8)
    days = [x[0] for x in tw]
    prev, nxt = dict(zip(days[1:], days)), dict(zip(days, days[1:]))
    m0 = {b.time(8).date(): b.open / a.close - 1 for a, b in zip(*(lambda t: (t, t[1:]))(MD.load(f"{ROOT}/data/raw/nightly/hist/^TWII_1d_10y.json")))}
    rows: dict = {}
    for f in ("pit_lists_old", "pit_lists"):
        with open(f"{ROOT}/data/universe/{f}.csv", encoding="utf-8") as h:
            for r in csv.DictReader(h):
                if r["A"] == "1" and float(r["close"] or 0) >= 50:
                    rows.setdefault(r["sym"], {})[dt.date.fromisoformat(r["day"])] = r
    halt: dict = {}
    with open(f"{G.MF.ROOT}/halt.json", encoding="utf-8") as f:
        for c, a, b in json.load(f):
            halt.setdefault(c, []).append((G.roc(a), G.roc(b)))
    P: dict = {}
    for d in ("sj5m", "sj5m_old"):
        for p in glob.glob(f"{ROOT}/data/raw/{d}/*_5m_sj.json"):
            P.setdefault(os.path.basename(p).split("_5m_")[0], []).append(p)
    jobs = [(s, P[s], rows[s], prev, nxt, m0, halt.get(s.split(".")[0], [])) for s in sorted(rows) if s in P]
    os.makedirs(CACHE, exist_ok=True)
    G_: dict = {g: [] for g in "ABC"}
    with Pool(JOBS) as p:
        for x in p.imap_unordered(one, jobs, chunksize=4):
            for r in x:
                G_[gate_of(r["day"])].append(r)
    for g, x in G_.items():
        for k in range(JOBS):
            with open(f"{CACHE}/{g}{k}.pkl", "wb") as f:
                pickle.dump(x[k::JOBS], f, protocol=5)
        print(g, len(x), "個股票日", min(r["day"] for r in x), max(r["day"] for r in x), "昨漲≥3%", sum(r["chg"] >= .03 for r in x))
    b = baseline()
    with open(f"{CACHE}/base.pkl", "wb") as f:
        pickle.dump(b, f)
    print("現行主打", len(b))


# ---------- 模擬 ----------

def cost(side: int, px: float, ex: float) -> float:
    sell = px if side < 0 else ex
    return (FEE * (px + ex) + TAX * sell + (M.tick(px) + M.tick(ex)) / 2) / px


def play(r: dict, idea, base: tuple | None = None) -> dict | None:
    """一個股票日跑一個想法。策略只拿得到切到當下的資料。"""
    c = Ctx()
    for k in ("day", "sym", "pc", "chg", "rank", "turn", "m0", "y", "d", "pre"):
        setattr(c, k, r[k])
    B, up, dn = r["bars"], M.below_tick(r["pc"] * 1.1 + 1e-6), r["pc"] * .9
    ma = getattr(idea, "manage", None)
    for n in range(len(B) - 1):
        nx = B[n + 1]
        c.i, c.bars, c.base = B[n][0], B[:n + 1], base[:2] if base and B[n][0] >= base[0] else None
        if nx[0] > LAST:
            return None
        s = idea.entry(c)
        if not s:
            continue
        side, st, tp = s
        px = nx[1]
        if side < 0 and (px < r["pc"] - 1e-9 or r["halt"]) or side > 0 and px >= up - 1e-9 or side < 0 and px <= dn * 1.001 or side * (px - st) <= 0:
            return None
        ex = why = None
        flag = False
        for m in range(n + 1, len(B)):
            i, o, h, lo, cl, _ = B[m]
            if flag and m > n + 1:
                ex, why = o, "manage"
            elif (h if side < 0 else -lo) >= (st if side < 0 else -st) - 1e-9:
                ex, why = (max(o, st) if side < 0 else min(o, st)) if m > n + 1 else st, "stop"
            elif tp is not None and side * ((h if side > 0 else lo) - tp) > 1e-9:
                ex, why = tp, "target"
            elif i >= EXIT or m == len(B) - 1:
                ex, why = cl, "time"
            if ex is not None:
                if side < 0 and ex >= up - 1e-9 and why != "target":             # 鎖漲停買不回來
                    ex, why = (max(r["no"], ex) if r["no"] else ex * (1 + STUCK)), "stuck"
                break
            if ma:
                c.i, c.bars, c.base = i, B[:m + 1], base[:2] if base and i >= base[0] else None
                flag = bool(ma(c, {"side": side, "px": px, "stop": st, "i": nx[0]}))
        g = side * (ex - px) / px
        return {"day": r["day"], "sym": r["sym"], "side": side, "g": g, "r": g - cost(side, px, ex), "why": why}
    return None


def load_idea(path: str):
    sp = importlib.util.spec_from_file_location("idea_" + os.path.basename(path)[:-3], path)
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def shard(job: tuple) -> list:
    path, g, k = job
    idea = load_idea(path)
    with open(f"{CACHE}/{g}{k}.pkl", "rb") as f:
        D = pickle.load(f)
    with open(f"{CACHE}/base.pkl", "rb") as f:
        B = pickle.load(f)
    return [t for r in D if (t := play(r, idea, B.get((r["day"], r["sym"]))))]


# ---------- 記帳 ----------

def tstat(x: list) -> tuple:
    """(平均, 以日期分群的 t)"""
    if len(x) < 2:
        return 0., 0.
    m = sum(v for _, v in x) / len(x)
    g: dict = {}
    for d, v in x:
        g[d] = g.get(d, 0) + v - m
    se = math.sqrt(sum(v * v for v in g.values())) / len(x)
    return m, m / se if se else 0.


def need(gate: str, looks: int) -> float:
    """looks＝這一關包含這次看過幾次。"""
    return 2. if gate == "A" else max(2., statistics.NormalDist().inv_cdf(1 - .05 / looks))


def ledger() -> list:
    if not os.path.exists(LEDGER):
        return []
    with open(LEDGER, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def allowed(L: list, h: str, gate: str) -> str | None:
    if any(r["hash"] == h and r["gate"] == gate for r in L):
        return f"這個版本已經看過 {gate}，不能再看"
    pre = {"B": "A", "C": "B"}.get(gate)
    if pre and not any(r["hash"] == h and r["gate"] == pre and r["ok"] == "1" for r in L):
        return f"這個版本還沒過 {pre}，不能看 {gate}"
    return None


def score(T: list, gate: str, looks: int, base: dict) -> dict:
    n = len(T)
    net, t = tstat([(x["day"], x["r"]) for x in T])
    nd = need(gate, looks)
    ds = sorted({x["day"] for x in T})
    mid = ds[len(ds) // 2] if ds else None
    h = [tstat([(x["day"], x["r"]) for x in T if (x["day"] < mid) == f])[0] if ds else 0. for f in (True, False)]
    months = len({(x["day"].year, x["day"].month) for x in T}) or 1
    bd: dict = {}
    td: dict = {}
    for (d, _), v in base.items():
        if gate_of(d) == gate:
            bd[d] = bd.get(d, 0) + v[2]
    for x in T:
        td[x["day"]] = td.get(x["day"], 0) + x["r"]
    al = sorted(set(bd) | set(td))
    a, b = [td.get(d, 0) for d in al], [bd.get(d, 0) for d in al]
    corr = statistics.correlation(a, b) if len(al) > 2 and len(set(a)) > 1 and len(set(b)) > 1 else 0.
    extra = [x["r"] for x in T if (x["day"], x["sym"]) not in base]              # 現行沒做到的那些
    return {"n": n, "net": f"{net:.5f}", "t": f"{t:.2f}", "need": f"{nd:.2f}", "gross": f"{sum(x['g'] for x in T) / max(1, n):.5f}", "win": f"{sum(x['r'] > 0 for x in T) / max(1, n):.3f}",
            "stop": f"{sum(x['why'] in ('stop', 'stuck') for x in T) / max(1, n):.3f}", "per_month": f"{n / months:.1f}", "h1": f"{h[0]:.5f}", "h2": f"{h[1]:.5f}", "corr": f"{corr:.2f}",
            "plus_base": f"{len(extra)}:{sum(extra) / max(1, len(extra)):.5f}", "ok": int(n >= (200 if gate == "A" else 60) and net > 0 and t >= nd)}


def run(name: str, gate: str) -> dict:
    path = f"{IDEAS}/{name}.py"
    with open(path, "rb") as f:
        h = hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()[:12]
    L = ledger()
    if (e := allowed(L, h, gate)):
        raise SystemExit(e)
    meta = load_idea(path).META
    if not (meta.get("name") and meta.get("why") and meta.get("from")):
        raise SystemExit("META 要先寫 name、why、from 才能看成績")
    with Pool(JOBS) as p:
        T = [t for x in p.map(shard, [(path, gate, k) for k in range(JOBS)]) for t in x]
    with open(f"{CACHE}/base.pkl", "rb") as f:
        base = pickle.load(f)
    r = {"time": f"{dt.datetime.now():%Y-%m-%d %H:%M}", "id": name, "hash": h, "gate": gate, **score(T, gate, 1 + sum(x["gate"] == gate for x in L), base), "name": meta["name"]}
    new = not os.path.exists(LEDGER)
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    with open(LEDGER, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow(r)
    return r


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a[:1] == ["build"]:
        build()
    elif a[:1] == ["run"] and len(a) == 3 and a[2] in "ABC":
        for k, v in run(a[1], a[2]).items():
            print(f"{k}: {v}")
    elif a[:1] == ["board"]:
        L = ledger()
        print(f"看過 A {sum(r['gate'] == 'A' for r in L)} 次、B {sum(r['gate'] == 'B' for r in L)} 次、C {sum(r['gate'] == 'C' for r in L)} 次")
        for r in L:
            print(f"{r['time']} {r['gate']} {'過' if r['ok'] == '1' else '沒過'} {r['id']} {r['name']}：{r['n']} 筆 扣滑價 {float(r['net']):+.2%}（t {r['t']}，要 {r['need']}）停損 {float(r['stop']):.0%} 每月 {r['per_month']} 筆 和現行相關 {r['corr']}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()

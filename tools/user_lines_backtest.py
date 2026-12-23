"""使用者每日畫線頁畫的等差線：進場、停損、停利怎麼抓（探索；規則在看結果以前定好）。

A. 使用者的線（data/universe/daily_draw/lines_<日期>.csv，近 60 天 Yahoo 5 分 K）
  偏誤：線是看著這段走勢畫的、股票是因為最近熱才入選 → 報酬本身不能信，只看「和同一把尺平移 1/4、1/2、3/4 格的差」，而且這個差仍偏向使用者的線。
  進場（11:00 前，一檔一天只做第一筆；做多＝上下顛倒）：
    掛單  從下面漲到線、穿過至少 1 檔 → 成交在線
    確認  碰到線以後，第一根收回線下的 5 分 K → 下一根開盤進；先收過線＋半格就取消
  停損＝線外 1/4、1/2、1 格；停利＝線往回 1/2、1、2 格，或不設（13:20 那根收盤出）；同一根都碰到算停損；成交那根只看停損。
B. 停損停利（永豐兩年、名單 A、昨漲 ≥3%、非套牢的二攻；沒有 A 的偏誤）
  單位＝這檔 20 天平均日振幅（使用者 12/23 畫的 11 檔，一格中位數約半個日振幅；所以 1/2 個日振幅≈他的一格）。和現行（停損＝二攻的高點、抱到 13:20）逐筆配對比。
t 值依日期分群；比了很多組，|t| 要到 3 才算數。
  python tools/user_lines_backtest.py --day 2026-12-23 --out validation/xxx.md
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import math
import os
import pickle
import sys
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
from market_data import fetch, load  # noqa: E402

STOPS, TARGETS, SHIFTS = (.25, .5, 1), (.5, 1, 2, None), (.25, .5, .75)
END = 120                                                                        # 11:00


def stat(rows: list) -> tuple[float, float]:
    """[(日期, 值)] → 平均、依日期分群的 t。"""
    n = len(rows)
    if n < 2:
        return (rows[0][1] if n else float("nan")), float("nan")
    m, by = sum(v for _, v in rows) / n, {}
    for d, v in rows:
        by[d] = by.get(d, 0) + (v - m) / n
    se = math.sqrt(sum(x * x for x in by.values()))
    return m, m / se if se else float("nan")


def diff(a: list, b: list) -> tuple[float, float]:
    """兩組平均的差、t（同一天的兩組放在同一群）。"""
    if not a or not b:
        return float("nan"), float("nan")
    ma, mb, by = sum(v for _, v in a) / len(a), sum(v for _, v in b) / len(b), {}
    for d, v in a:
        by[d] = by.get(d, 0) + (v - ma) / len(a)
    for d, v in b:
        by[d] = by.get(d, 0) - (v - mb) / len(b)
    se = math.sqrt(sum(x * x for x in by.values()))
    return ma - mb, (ma - mb) / se if se else float("nan")


def near(a: float, h: float, px: float, side: int) -> float:
    """空單：px 上方最近的線；多單：下方最近的線（剛好在線上算下一條）。"""
    n = (px - a) / h
    return a + h * (math.floor(n + 1e-9) + 1 if side < 0 else math.ceil(n - 1e-9) - 1)


def find(bars: list, pc: float, a: float, h: float, side: int, how: str) -> tuple | None:
    """（線, 進場價, 從哪一根開始看出場, 成交那根 index 或 None）。side −1 空、+1 多。"""
    live = None
    for i, b in enumerate(bars):
        if I.minute_of(b) >= END:
            return None
        ref = bars[i - 1].close if i else pc
        if how == "掛單":
            # 開盤跳過線的那條不做，換成開盤價外面的下一條
            x = near(a, h, max(ref, b.open) if side < 0 else min(ref, b.open), side)
            t = I.tick(x)
            if (b.high >= x + t) if side < 0 else (b.low <= x - t):
                return x, x, i + 1, i
            continue
        if live is None:
            x = near(a, h, ref, side)
            if (b.high >= x) if side < 0 else (b.low <= x):
                live = x
        if live is not None:
            if (b.close - live) * side > 0:
                return (live, bars[i + 1].open, i + 1, None) if i + 1 < len(bars) else None
            if (live - b.close) * side > .5 * h:
                live = None
    return None


def out(bars: list, e: tuple, h: float, side: int, s: float, t: float | None) -> tuple[float, str] | None:
    x, px, i0, i_fill = e
    st, tg = x - side * s * h, None if t is None else x + side * t * h
    if (px - st) * side <= 0 or (tg is not None and (tg - px) * side <= 0):
        return None
    if i_fill is not None and ((bars[i_fill].high >= st) if side < 0 else (bars[i_fill].low <= st)):
        return Z.net_ret(px, st, side), "stop"
    if i0 >= len(bars):
        return None
    ex, _, why = Z.run_exit(bars, i0, side, st, tg, "hold")
    return Z.net_ret(px, ex, side), why


def hold(bars: list, pc: float, a: float, h: float, side: int) -> int | None:
    """第一次碰線後，先回頭 1/4 格＝1、先穿過 1/4 格＝0（同一根都到算穿過；碰線那根只看穿過）。"""
    on = None
    for i, b in enumerate(bars):
        ref = bars[i - 1].close if i else pc
        new = on is None
        if new:
            x = near(a, h, ref, side)
            if not ((b.high >= x) if side < 0 else (b.low <= x)):
                continue
            on = x
        bad = (b.high >= on + h / 4) if side < 0 else (b.low <= on - h / 4)
        ok = (b.low <= on - h / 4) if side < 0 else (b.high >= on + h / 4)
        if bad:
            return 0
        if ok and not new:
            return 1
    return None


def user(day: str) -> tuple[list, list]:
    with open(f"{B.ROOT}/data/universe/daily_draw/lines_{day}.csv", encoding="utf-8") as f:
        ls = list(csv.DictReader(f))
    raw, end = f"{B.ROOT}/data/raw/nightly/draw_{day}", dt.date.fromisoformat(day)
    sym = {x.split("_")[0].split(".")[0]: x.split("_")[0] for x in os.listdir(raw) if "_1d_" in x}
    with ThreadPoolExecutor(3) as ex:
        paths = list(ex.map(lambda r: fetch(sym[r["code"]], "60d", "5m", raw, tries=3, base_wait=5), ls))
    rows, info = [], []
    for r, p in zip(ls, paths):
        a, h = float(r["a"]), (float(r["b"]) - float(r["a"])) / int(r["k"])
        dk = [b for b in load(f"{raw}/{sym[r['code']]}_1d_2y.json") if b.volume and b.time(8).date() <= end]
        cl = {b.time(8).date(): b for b in dk}
        ds = list(cl)
        ses = {d: v for d, v in I.sessions(load(p)).items() if d in cl and d <= end}
        n = 0
        for d, v in ses.items():
            i = ds.index(d)
            if i < 21 or len(v) < 20 or max(b.high for b in v) == min(b.low for b in v):
                continue
            pc, n = dk[i - 1].close, n + 1
            o = {"code": r["code"], "day": d, "prev": pc / dk[i - 2].close - 1, "cell": h / pc}
            for g, sh in (("user", (0,)), ("shift", SHIFTS)):
                for side in (-1, 1):
                    o["hold", g, side] = [x for s in sh if (x := hold(v, pc, a + s * h, h, side)) is not None]
                    for how in ("掛單", "確認"):
                        if how == "確認" or side < 0:                             # 拆開看：12 種出場平均；線在使用者畫的兩條之間或外面
                            for s in sh:
                                e = find(v, pc, a + s * h, h, side, how)
                                q = [x[0] for st in STOPS for tg in TARGETS if e and (x := out(v, e, h, side, st, tg))]
                                if q:
                                    o.setdefault((g, side, how, "avg"), []).append((sum(q) / len(q), a - h / 2 <= e[0] <= float(r["b"]) + h / 2, s))
                        es = [e for s in sh if (e := find(v, pc, a + s * h, h, side, how))]
                        for st in STOPS:
                            for tg in TARGETS:
                                o[g, side, how, st, tg] = [x for e in es if (x := out(v, e, h, side, st, tg))]
            rows.append(o)
        adr = sum((b.high - b.low) / b.close for b in dk[-20:]) / 20 * dk[-1].close
        info.append((r["code"], h, h / dk[-1].close, h / adr, n))
    return rows, info


# ---- B ----
SV = [("現行（二攻高點）", None), ("進場價＋1/4 個日振幅", .25), ("進場價＋1/2 個日振幅", .5), ("進場價＋1 個日振幅", 1.0)]
TV = [("抱到 13:20", None, "hold"), ("停利 1/2 個日振幅", .5, "hold"), ("停利 1 個日振幅", 1.0, "hold"), ("停利 1.5 個日振幅", 1.5, "hold"),
      ("賺 1/2 個日振幅後停損移到成本", .5, "be"), ("賺 1/2 個日振幅先出一半", .5, "half"), ("賺 1 個日振幅先出一半", 1.0, "half")]


def fn(c, zs):
    h = c.hist
    if h[-1].close / h[-2].close - 1 < .03 or L.ZT.trapped(L.ZT.overhead(h)) or len(c.bars) < 3:
        return {}
    e = B.second_entry(c, zs)
    t = T.trade(c, e) if e else None
    if not t:
        return {}
    px, cell = t["entry"], sum((x.high - x.low) / x.close for x in h[-20:]) / 20 * c.prev_close
    r = {"cell": cell / px, "risk": (t["stop"] / px - 1), "mfe": (px - min(b.low for b in c.bars[t["i_e"]:])) / cell}
    for i, (_, s) in enumerate(SV):
        st = t["stop"] if s is None else I.ceil_tick(px + s * cell)
        for j, (_, w, m) in enumerate(TV):
            tg = px - w * cell if w and m == "hold" else None
            ex, _, why = Z.run_exit(c.bars, t["i_e"], -1, st, tg, m, width=(w or 0) * cell if m != "hold" else 0.0)
            r[i, j] = (Z.net_ret(px, ex, -1), why)
    assert abs(r[0, 0][0] - t["ret"]) < 1e-12, "現行那組對不起來"
    return r


def one(job):
    return [{k: r[k] for k in ("day", "sym", "prev", "r")} for r in L.collect_one(job) if r["r"]]


def second(end: dt.date, jobs: int = 2) -> list:
    by: dict = {}
    for d, s in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"):
        by.setdefault(s, set()).add(d)
    p = lambda s: (f"{B.ROOT}/data/raw/sj5m/{s}_5m_sj.json", f"{B.ROOT}/data/raw/daily5y/{s}_1d_5y.json")   # noqa: E731
    todo = [(*p(s), s, end, ds, fn) for s, ds in sorted(by.items()) if all(map(os.path.exists, p(s)))]
    with Pool(jobs) as pool:
        return sorted((r for x in pool.imap_unordered(one, todo, chunksize=4) for r in x), key=lambda r: (r["day"], r["sym"]))


pc_ = lambda x: f"{x * 100:+.2f}%"                                               # noqa: E731
CELL = {.25: "1/4 格", .5: "1/2 格", 1: "1 格", 2: "2 格", None: "不設"}


def report(rows: list, info: list, tr: list) -> str:
    o = ["## A. 你的線", "", "| 股票 | 每格 | 佔股價 | 等於幾個日振幅 | 天數 |", "|---|---|---|---|---|"]
    o += [f"| {c} | {h:g} | {p * 100:.1f}% | {a:.2f} | {n} |" for c, h, p, a, n in info]
    for nm, sel in (("全部日子", rows), ("昨漲 ≥3%", [r for r in rows if r["prev"] >= .03])):
        o += ["", f"### {nm}（{len(sel)} 個股票日）", "", "| 碰線後先回頭 1/4 格 | 你的線 | 平移的線 | 差 | t |", "|---|---|---|---|---|"]
        for side, s in ((-1, "從下面碰（壓力）"), (1, "從上面碰（支撐）")):
            u, v = ([(r["day"], x) for r in sel for x in r["hold", g, side]] for g in ("user", "shift"))
            d, t = diff(u, v)
            o.append(f"| {s} | {stat(u)[0] * 100:.0f}%（{len(u)}） | {stat(v)[0] * 100:.0f}%（{len(v)}） | {d * 100:+.0f} | {t:.1f} |")
        o += ["", "| 方向 | 進場 | 停損 | 停利 | 筆數 | 你的線 | 停損率 | 平移的線 | 差 | t |", "|---|---|---|---|---|---|---|---|---|---|"]
        for side in (-1, 1):
            for how in ("掛單", "確認"):
                for st in STOPS:
                    for tg in TARGETS:
                        u, v = ([(r["day"], x[0]) for r in sel for x in r[g, side, how, st, tg]] for g in ("user", "shift"))
                        w = [x[1] for r in sel for x in r["user", side, how, st, tg]]
                        d, t = diff(u, v)
                        o.append(f"| {'空' if side < 0 else '多'} | {how} | {CELL[st]} | {CELL[tg]} | {len(u)} | {pc_(stat(u)[0])} | "
                                 f"{w.count('stop') / max(1, len(w)) * 100:.0f}% | {pc_(stat(v)[0])} | {pc_(d)} | {t:.1f} |")
    o += ["", "### 拆開看：空單、確認進場、12 種停損停利的平均", "", "| 分組 | 筆數 | 你的線 | 平移的線 | 差 | t |", "|---|---|---|---|---|---|"]
    K = ("user", -1, "確認", "avg"), ("shift", -1, "確認", "avg")
    g = [("全部", rows, None)] + [("線在你畫的兩條之間", rows, True), ("延伸出去的線", rows, False)]
    g += [(f"只看 {c}", [r for r in rows if r["code"] == c], None) for c, *_ in info] + [(f"拿掉 {c}", [r for r in rows if r["code"] != c], None) for c, *_ in info]
    ds = sorted({r["day"] for r in rows})
    g += [("前 30 天", [r for r in rows if r["day"] < ds[len(ds) // 2]], None), ("後 30 天", [r for r in rows if r["day"] >= ds[len(ds) // 2]], None)]
    for nm, sel, ins in g:
        u, v = ([(r["day"], x) for r in sel for x, w, _ in r.get(k, []) if ins is None or w == ins] for k in K)
        d, t = diff(u, v)
        o.append(f"| {nm} | {len(u)} | {pc_(stat(u)[0])} | {pc_(stat(v)[0])} | {pc_(d)} | {t:.1f} |")
    for q in SHIFTS:
        v = [(r["day"], x) for r in rows for x, _, z in r.get(K[1], []) if z == q]
        o.append(f"| 平移 {q:g} 格那組 | {len(v)} | — | {pc_(stat(v)[0])} | | |")
    lim = [r for r in tr if r["prev"] >= .095]
    med = lambda v: sorted(v)[len(v) // 2]                                       # noqa: E731
    o += ["", "## B. 二攻的停損停利（單位＝日振幅）", "", f"日振幅中位數 {med([r['r']['cell'] for r in tr]) * 100:.1f}%；現行停損距離中位數 {med([r['r']['risk'] for r in tr]) * 100:.1f}%，"
          f"＝{med([r['r']['risk'] / r['r']['cell'] for r in tr]):.2f} 個日振幅。進場後到收盤最多曾經賺到幾個日振幅："
          + "、".join(f"≥{x} 個 {sum(r['r']['mfe'] >= x for r in tr) / len(tr) * 100:.0f}%" for x in (.25, .5, 1, 1.5, 2))]
    cut = sorted({r["day"] for r in tr})
    cut = cut[len(cut) // 2]
    for nm, sel in (("全部", tr), ("昨天漲停", lim)):
        o += ["", f"### {nm}（{len(sel)} 筆）", "", "| 停損 | 出場 | 每筆 | t | 停損率 | 勝率 | 比現行 | t | 前半 | 後半 |", "|---|---|---|---|---|---|---|---|---|---|"]
        for i, (sn, _) in enumerate(SV):
            for j, (tn, _, _) in enumerate(TV):
                v = [(r["day"], r["r"][i, j][0]) for r in sel]
                q = [(r["day"], r["r"][i, j][0] - r["r"][0, 0][0]) for r in sel]
                m, t = stat(v)
                d, td = stat(q)
                w = [r["r"][i, j][1] for r in sel]
                o.append(f"| {sn} | {tn} | {pc_(m)} | {t:.1f} | {w.count('stop') / len(w) * 100:.0f}% | {sum(x > 0 for _, x in v) / len(v) * 100:.0f}% | "
                         + ("— | — |" if not i and not j else f"{pc_(d)} | {td:.1f} |")
                         + f" {pc_(stat([x for x in v if x[0] < cut])[0])} | {pc_(stat([x for x in v if x[0] >= cut])[0])} |")
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="2026-12-23")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    rows, info = user(a.day)
    p = f"{B.ROOT}/data/raw/user_lines_second.pkl"                                 # B 約 1 分半，存起來
    if os.path.exists(p):
        with open(p, "rb") as f:
            tr = pickle.load(f)
    else:
        tr = second(dt.date.fromisoformat(a.day))
        with open(p, "wb") as f:
            pickle.dump(tr, f)
    s = report(rows, info, tr)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(s)
    print(s)


if __name__ == "__main__":
    main()

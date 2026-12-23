"""單一條線的互動當進出依據（使用者 12/23：不適合跨線停損；停損＝互動過程高點或往上幾檔；停利＝碰線分批出）。

A. 使用者畫的線（資料、偏誤、對照組都同 user_lines_backtest.py：只看和平移的線的差）
  互動：從下面碰到線開始；漲到上一條線或跌到下一條線就結束（換那條線）。中間站上又收回，算同一次互動。
  進場（11:00 前，一檔一天第一筆，下一根開盤；做多上下顛倒）：
    一次  第一根收回線下
    二攻  第一次收回線下之後，又碰到線、沒過前面的高、再收回線下；過了前高就把高點往上移、等下一次
  停損：互動開始到訊號那根的最高＋0／1／2／3／5 檔。
  停利：進場價下面的線，碰到就出一批（兩批＝第 1、2 條各半；三批＝各 1/3），沒出完的 13:20 那根收盤出。同一根都碰到算停損。
  主要看的一組（看結果以前定好）：一次、＋1 檔、兩批。
B. 永豐兩年的二攻（現行停損本來就是互動高點＋1 檔）：再往上加幾檔、分批停利（1/2、1 個日振幅≈使用者的 1、2 格）。
  python tools/line_touch_study.py --day 2026-12-23 --out <報告>
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pickle
import sys
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import csv  # noqa: E402

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import sj_backtest as S  # noqa: E402
import user_lines_backtest as U  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
from market_data import fetch, load  # noqa: E402

TICKS = (0, 1, 2, 3, 5)
WAYS = {"兩批": (1, 2), "三批": (1, 2, 3), "第 1 條全出": (1,), "第 1 條出一半、其餘抱到 13:20": (1, None), "第 2 條全出": (2,), "不停利": (None,)}
MAIN = ("一次", 1, "兩批")


def touch(bars: list, pc: float, a: float, h: float, side: int, second: bool) -> tuple | None:
    """（線, 訊號那根 index, 互動過程最極端的價）。"""
    s = -side                                                                    # 空單 s=1：往上是「攻」
    x = ext = None
    for i, b in enumerate(bars):
        if I.minute_of(b) >= U.END:
            return None
        ref = bars[i - 1].close if i else pc
        far, near_ = (b.high, b.low) if side < 0 else (b.low, b.high)
        if x is not None and ((far - (x + s * h)) * s >= 0 or (near_ - (x - s * h)) * s <= 0):
            x = None                                                             # 到了上一條或下一條線，這條結束
        if x is None:
            y = U.near(a, h, ref, side)
            if (far - y) * s < 0:
                continue
            while (far - (y + s * h)) * s >= 0:                                  # 一根穿過好幾條：看最後碰到的那條
                y += s * h
            x, ext, out_, again = y, far, False, False
        else:
            if out_ and (far - x) * s >= 0:
                again = (far - ext) * s <= 0                                     # 沒過前高才算二攻不過
            ext = max(ext, far) if side < 0 else min(ext, far)
        if (b.close - x) * s < 0:
            if not second or (out_ and again):
                return x, i, ext
            out_, again = True, False
    return None


def scaled(bars: list, i0: int, side: int, stop: float, tgs: list) -> tuple[float, str]:
    """分批出場的平均價；tgs 每個一批（None＝抱到最後）。同一根先算停損；跳空照開盤價。"""
    left, got = list(tgs), []
    for j in range(i0, len(bars)):
        b = bars[j]
        if j > i0 and (b.open - stop) * side <= 0:
            return sum(got + [b.open] * len(left)) / len(tgs), "stop"
        if ((b.low if side > 0 else b.high) - stop) * side <= 0:
            return sum(got + [stop] * len(left)) / len(tgs), "stop"
        fav = b.high if side > 0 else b.low
        for t in [t for t in left if t is not None and (fav - t) * side >= 0]:
            got.append(b.open if j > i0 and (b.open - t) * side > 0 else t)
            left.remove(t)
        if not left:
            return sum(got) / len(tgs), "target"
    return sum(got + [bars[-1].close] * len(left)) / len(tgs), "time"


def edge(x: float, side: int, n: int) -> float:
    """互動高點往外 n 檔（空單往上、多單往下）。"""
    if side < 0:
        x = I.ceil_tick(x)
        for _ in range(n):
            x = round(x + I.tick(x), 6)
        return x
    for _ in range(n):
        x = round(x - I.tick(x - 1e-6), 6)
    return x


def play(bars: list, sig: tuple, a: float, h: float, side: int, n: int, way: tuple) -> tuple | None:
    _, i, ext = sig
    if i + 1 >= len(bars):
        return None
    px, st = bars[i + 1].open, edge(ext, side, n)
    if (px - st) * side <= 0:
        return None
    t1 = U.near(a, h, px, -side)
    ex, why = scaled(bars, i + 1, side, st, [None if k is None else t1 + side * (k - 1) * h for k in way])
    return Z.net_ret(px, ex, side), why, abs(st / px - 1)


def user(day: str) -> list:
    with open(f"{S.ROOT}/data/universe/daily_draw/lines_{day}.csv", encoding="utf-8") as f:
        ls = list(csv.DictReader(f))
    raw, end = f"{S.ROOT}/data/raw/nightly/draw_{day}", dt.date.fromisoformat(day)
    sym = {x.split(".")[0]: x.split("_")[0] for x in os.listdir(raw) if "_1d_" in x}

    def path(r):
        p = f"{raw}/{sym[r['code']]}_5m_60d.json"
        return p if os.path.exists(p) else fetch(sym[r["code"]], "60d", "5m", raw, tries=3, base_wait=5)

    with ThreadPoolExecutor(3) as ex:
        paths = list(ex.map(path, ls))
    rows = []
    for r, p in zip(ls, paths):
        a, h = float(r["a"]), (float(r["b"]) - float(r["a"])) / int(r["k"])
        dk = [b for b in load(f"{raw}/{sym[r['code']]}_1d_2y.json") if b.volume and b.time(8).date() <= end]
        ix = {b.time(8).date(): i for i, b in enumerate(dk)}
        for d, v in I.sessions(load(p)).items():
            i = ix.get(d)
            if i is None or i < 21 or len(v) < 20 or max(b.high for b in v) == min(b.low for b in v):
                continue
            pc = dk[i - 1].close
            o = {"code": r["code"], "day": d, "prev": pc / dk[i - 2].close - 1}
            for g, sh in (("user", (0,)), ("shift", U.SHIFTS)):
                for side in (-1, 1):
                    for how in ("一次", "二攻"):
                        es = [(e, a + q * h) for q in sh if (e := touch(v, pc, a + q * h, h, side, how == "二攻"))]
                        for n in TICKS:
                            for w, way in WAYS.items():
                                o[g, side, how, n, w] = [y for e, a2 in es if (y := play(v, e, a2, h, side, n, way))]
            rows.append(o)
    return rows


# ---- B ----
ADD = (0, 1, 2, 4)
BW = {"抱到 13:20（現行）": (None,), "1/2、1 各出一半": (.5, 1), "1/4、1/2 各出一半": (.25, .5), "1/2 出一半、其餘抱到 13:20": (.5, None), "1/4、1/2、1 各出 1/3": (.25, .5, 1)}


def fn(c, zs):
    h = c.hist
    if h[-1].close / h[-2].close - 1 < .03 or L.ZT.trapped(L.ZT.overhead(h)) or len(c.bars) < 3:
        return {}
    e = S.second_entry(c, zs)
    t = T.trade(c, e) if e else None
    if not t:
        return {}
    px, adr = t["entry"], sum((x.high - x.low) / x.close for x in h[-20:]) / 20 * c.prev_close
    r = {}
    for n in ADD:
        for w, way in BW.items():
            ex, why = scaled(c.bars, t["i_e"], -1, edge(t["stop"], -1, n), [None if k is None else px - k * adr for k in way])
            r[n, w] = (Z.net_ret(px, ex, -1), why)
    assert abs(r[0, "抱到 13:20（現行）"][0] - t["ret"]) < 1e-12, "現行那組對不起來"
    return r


def one(job):
    return [{k: r[k] for k in ("day", "sym", "prev", "r")} for r in L.collect_one(job) if r["r"]]


def second(end: dt.date, jobs: int = 2) -> list:
    by: dict = {}
    for d, s in S.load_universe(f"{S.ROOT}/data/universe/pit_lists.csv", "A"):
        by.setdefault(s, set()).add(d)
    p = lambda s: (f"{S.ROOT}/data/raw/sj5m/{s}_5m_sj.json", f"{S.ROOT}/data/raw/daily5y/{s}_1d_5y.json")   # noqa: E731
    todo = [(*p(s), s, end, ds, fn) for s, ds in sorted(by.items()) if all(map(os.path.exists, p(s)))]
    with Pool(jobs) as pool:
        return sorted((r for x in pool.imap_unordered(one, todo, chunksize=4) for r in x), key=lambda r: (r["day"], r["sym"]))


def report(rows: list, tr: list) -> str:
    P, o = U.pc_, []
    med = lambda v: sorted(v)[len(v) // 2] if v else float("nan")                # noqa: E731

    def line(nm, sel, k):
        u, v = ([(r["day"], x[0]) for r in sel for x in r[(g, *k)]] for g in ("user", "shift"))
        w = [x for r in sel for x in r[("user", *k)]]
        d, t = U.diff(u, v)
        return (f"| {nm} | {len(u)} | {P(U.stat(u)[0])} | {sum(x[0] > 0 for x in w) / max(1, len(w)) * 100:.0f}% | {sum(x[1] == 'stop' for x in w) / max(1, len(w)) * 100:.0f}% | "
                f"{med([x[2] for x in w]) * 100:.1f}% | {P(U.stat(v)[0])} | {P(d)} | {t:.1f} |")

    hd = " | 筆數 | 你的線 | 勝率 | 停損率 | 停損距離 | 平移的線 | 差 | t |\n|" + "---|" * 9
    o += ["## A. 你的線（單線互動）"]
    for nm, sel in (("全部日子", rows), ("昨漲 ≥3%", [r for r in rows if r["prev"] >= .03])):
        for side, sn in ((-1, "做空"), (1, "做多")):
            o += ["", f"### {nm}・{sn}", "", "| 進場、停損（停利＝兩批）" + hd]
            o += [line(f"{how}，＋{n} 檔" + ("（主要）" if (how, n) == MAIN[:2] else ""), sel, (side, how, n, "兩批")) for how in ("一次", "二攻") for n in TICKS]
            o += ["", "| 進場、停利（停損＝＋1 檔）" + hd]
            o += [line(f"{how}，{w}", sel, (side, how, 1, w)) for how in ("一次", "二攻") for w in WAYS]
    o += ["", "### 主要那組（做空）拆開看", "", "| 分組" + hd]
    ds = sorted({r["day"] for r in rows})
    for c in sorted({r["code"] for r in rows}):
        o.append(line(f"只看 {c}", [r for r in rows if r["code"] == c], (-1, *MAIN)))
    o += [line("前 30 天", [r for r in rows if r["day"] < ds[len(ds) // 2]], (-1, *MAIN)), line("後 30 天", [r for r in rows if r["day"] >= ds[len(ds) // 2]], (-1, *MAIN))]
    o += ["", "## B. 二攻 2 年：停損再加幾檔、分批停利（單位＝日振幅）"]
    base = (0, "抱到 13:20（現行）")
    for nm, sel in (("全部", tr), ("昨天漲停", [r for r in tr if r["prev"] >= .095])):
        o += ["", f"### {nm}（{len(sel)} 筆）", "", "| 停損 | 停利 | 每筆 | t | 勝率 | 停損率 | 比現行 | t |", "|---|---|---|---|---|---|---|---|"]
        for n in ADD:
            for w in BW:
                v = [(r["day"], r["r"][n, w][0]) for r in sel]
                m, t = U.stat(v)
                d, td = U.stat([(r["day"], r["r"][n, w][0] - r["r"][base][0]) for r in sel])
                o.append(f"| 高點＋{n + 1} 檔 | {w} | {P(m)} | {t:.1f} | {sum(x > 0 for _, x in v) / len(v) * 100:.0f}% | {sum(r['r'][n, w][1] == 'stop' for r in sel) / len(sel) * 100:.0f}% | "
                         + ("— | — |" if (n, w) == base else f"{P(d)} | {td:.1f} |"))
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="2026-12-23")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    p = f"{S.ROOT}/data/raw/line_touch_second.pkl"                                # B 約 1 分半，存起來
    if not os.path.exists(p):
        tr = second(dt.date.fromisoformat(a.day))
        with open(p, "wb") as f:
            pickle.dump(tr, f)
    with open(p, "rb") as f:
        s = report(user(a.day), pickle.load(f))
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(s)
    print(s)


if __name__ == "__main__":
    main()

"""使用者 12/24 的想法：畫的線「一碰就退、二碰有機會攻上」→ 往上一攻就空、往下一攻就停利；二攻要看更小週期才有效。
規則看結果以前定好；只看「和同一把尺平移約 1/4、1/2、3/4 格的差」（對照線對齊檔位、你的是整數就也用整數；第一版沒對齊，掛線的差被高估；線是看著近 60 天畫的，報酬本身偏高）。

A. 碰線行為：當天第幾次碰到同一條線（中間要先離開 ≥1/4 格才算下一次）→ 先退 d 還是先穿過 d（同一根都到算穿過）。d＝1/4 格。
B. 做空（11:00 前，同一檔一天可以做很多次，出場後才找下一次）
  一攻掛線  漲到線、穿過 1 檔 → 成交在線（分第 1 次碰、第 2 次以後碰）。碰線那根收完後停損＝那根的高點＋n 檔（那根裡面不停損也不停利）
  一攻收回  碰線後第一根收回線下 → 下一根開盤空；二攻  收回後再碰線、沒過前高、再收回 → 下一根開盤空（K.scan，同看盤頁）
  停損＝互動高點＋n 檔（主要 +3，同追蹤規則）。停利：碰到下面第 1 條線全出（主要，「往下一攻就停」）、兩批、抱到 13:20。
資料（都到 --day 為止）：1 分 K 約 20 天（合成 2／3／5／15 分）；2 分 K 約 30 天；5 分 K 60 天；
  永豐 5 分 K「更早」＝近 60 天以前、昨收在線的範圍上下 3 格內的日子（畫線時 15 分 K 看不到，偏誤最小）。
  python tools/line_scale_study.py --out <報告>
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import os
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import line_signal as K  # noqa: E402
import user_lines_backtest as U  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import load  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = f"{ROOT}/data/raw/nightly/line_scale"
SH = (0, .25, .5, .75)
TPS = {"第 1 條線全出": (0,), "兩批": (0, 1), "抱到 13:20": (None,)}
HOWS = ("掛線・第 1 次碰", "掛線・第 2 次以後", "一攻收回", "二攻")
MAIN = (3, "第 1 條線全出")


def snap(x: float) -> float:
    """最近的合法檔位。"""
    t = I.tick(x)
    return round(round(x / t) * t, 4)


def shift(a: float, h: float, q: float, pc: float) -> float:
    """平移 q 格的對照線：你的線是整數就也平移整數元，不然對齊檔位（不讓對照線因為落在不能掛的價位而吃虧）。"""
    g = 1 if abs(a - round(a)) < 1e-6 and abs(h - round(h)) < 1e-6 else I.tick(pc)
    return a + round(q * h / g) * g


def touches(bars: list, pc: float, a: float, h: float, side: int = -1) -> list:
    """[(哪一根, 線, 第幾次碰)]。空單看從下往上碰；多單上下顛倒。離開 ≥1/4 格才算下一次；跳空越過的線不算。"""
    s, st, out = -side, {}, []                                                   # st[線編號] = [次數, 可以再算一次嗎]
    for i, b in enumerate(bars):
        ref = bars[i - 1].close if i else pc
        far, near = (b.high, b.low) if s > 0 else (b.low, b.high)
        new = set()
        x = K.near(a, h, max(ref, b.open) if s > 0 else min(ref, b.open), side)
        while (far - x) * s >= 0:
            k = round((x - a) / h)
            c = st.setdefault(k, [0, True])
            if c[1]:
                c[0], c[1] = c[0] + 1, False
                out.append((i, x, c[0]))
                new.add(k)
            x += s * h
        for k, c in st.items():
            if k not in new and (a + k * h - near) * s >= h / 4:
                c[1] = True
    return out


def turn(bars: list, i: int, x: float, d: float, side: int = -1) -> int | None:
    """碰線後先退 d＝1、先穿過 d＝0。碰線那根只看穿過。"""
    s = -side
    for j in range(i, len(bars)):
        far, near = (bars[j].high, bars[j].low) if s > 0 else (bars[j].low, bars[j].high)
        if (far - x) * s >= d:
            return 0
        if j > i and (x - near) * s >= d:
            return 1
    return None


def trades(sig: list, base: list, step: int, pc: float, a: float, h: float, how: str, n: int, tp: str, end: int = K.END) -> list:
    """一天的空單 [(毛報酬, 淨報酬, 出場原因, 停損距離)]。sig＝看訊號的週期、base＝看出場的週期（最後一根收盤＝13:20 那根的收盤）。"""
    out, t = [], 0
    tch = [(sig[i], x, c) for i, x, c in touches(sig, pc, a, h)] if how.startswith("掛線") else None
    while True:
        if tch is not None:
            e = next(((b, x, c) for b, x, c in tch if b.ts >= t and K.minute(b) < end and b.high >= snap(x) + I.tick(x) - 1e-9
                      and (c == 1) == ("第 1 次" in how)), None)
            if not e:
                return out
            px, ext, t0 = e[1], e[0].high, e[0].ts + step * 60
            px = snap(px)
        else:
            k = next((i for i, b in enumerate(sig) if b.ts >= t), None)
            if k is None:
                return out
            r = K.scan(sig[k:], sig[k - 1].close if k else pc, a, h, -1, how == "二攻", end)["sig"]
            if not r:
                return out
            t0, ext, px = sig[k + r[1]].ts + step * 60, r[2], None
        i0 = next((i for i, b in enumerate(base) if b.ts >= t0), None)
        if i0 is None:
            return out
        stop = K.edge(ext, -1, n)
        px = base[i0].open if px is None else px
        if px >= stop:                                                           # 開盤已經過停損：不進
            t = t0
            continue
        t1 = K.near(a, h, px, 1)
        if tch is not None and base[i0].open >= stop:
            ex, why, j = base[i0].open, "stop", i0
        else:
            got, left, why, j = K.run(base, i0, -1, stop, [None if q is None else t1 - q * h for q in TPS[tp]])
            ex = sum(got + [base[-1].close] * len(left)) / len(TPS[tp])
        out.append(((px - ex) / px, Z.net_ret(px, ex, -1), why, stop / px - 1))
        t = base[j].ts + 1


def days(bars: list, lo: dt.date, hi: dt.date, need: int) -> list:
    """[(日期, K 棒, 昨收, 昨天漲跌)]；沒量、一價到底的日子不要。"""
    out, s = [], [(d, v) for d, v in I.sessions(bars).items()]
    for i in range(2, len(s)):
        d, v = s[i]
        if lo <= d <= hi and len(v) >= need and max(b.high for b in v) > min(b.low for b in v):
            out.append((d, v, s[i - 1][1][-1].close, s[i - 1][1][-1].close / s[i - 2][1][-1].close - 1))
    return out


def one(job: tuple) -> list:
    code, a, h, b, end = job
    p5 = glob.glob(f"{RAW}/{code}.*_5m_60d.json")[0]
    sym = os.path.basename(p5).split("_")[0]
    b5 = [x for x in load(p5) if x.ts % 300 == 0]
    first = b5[0].time(8).date()
    b1 = sorted({x.ts: x for p in glob.glob(f"{RAW}/{sym}_1m_*.json") for x in load(p)}.values(), key=lambda x: x.ts)
    dk = {x.time(8).date(): x for x in load(glob.glob(f"{ROOT}/data/raw/nightly/draw_{end}/{sym}_1d_2y.json")[0]) if x.volume}
    ks = list(dk)
    sets = [("1 分 K 資料", b1, 1, (1, 2, 3, 5, 15), 60, first), ("2 分 K 資料", load(f"{RAW}/{sym}_2m_60d.json"), 2, (2,), 40, first),
            ("5 分 K 60 天", b5, 5, (5, 15), 20, first)]
    sj = f"{ROOT}/data/raw/sj5m/{sym}_5m_sj.json"
    if os.path.exists(sj):
        sets.append(("更早", load(sj), 5, (5, 15), 20, dt.date(2000, 1, 1)))
    rows = []
    for nm, bars, base, scales, need, lo in sets:
        for d, v, pc, prev in days(bars, lo, first - dt.timedelta(days=1) if nm == "更早" else dt.date.fromisoformat(end), need):
            if nm == "更早":
                if not a - 3 * h <= pc <= b + 3 * h:
                    continue
            elif d in dk and ks.index(d) >= 2:                                   # 昨收用日 K（含收盤競價）
                i = ks.index(d)
                pc, prev = dk[ks[i - 1]].close, dk[ks[i - 1]].close / dk[ks[i - 2]].close - 1
            for s in scales:
                w = v if s == base else M.resample_day(v, s)
                r = {"code": code, "day": d, "prev": prev, "set": nm, "scale": s}
                for q in SH:
                    g, a2 = "user" if q == 0 else "shift", shift(a, h, q, pc)
                    for side in (-1, 1):
                        for i, x, c in touches(w, pc, a2, h, side):
                            y = turn(w, i, x, h / 4, side)
                            if y is not None:
                                r.setdefault(("turn", g, side, min(c, 3)), []).append(y)
                    for how in HOWS:
                        for n in (1, 3, 5):
                            for tp in TPS:
                                if n == MAIN[0] or tp == MAIN[1]:
                                    r.setdefault((g, how, n, tp), []).extend(trades(w, v, s, pc, a2, h, how, n, tp))
                rows.append(r)
    return rows


P = U.pc_


def report(rows: list) -> str:
    sets = [("1 分 K 資料", s) for s in (1, 2, 3, 5, 15)] + [("2 分 K 資料", 2), ("5 分 K 60 天", 5), ("5 分 K 60 天", 15), ("更早", 5), ("更早", 15)]
    pick = lambda st, up=False: [r for r in rows if (r["set"], r["scale"]) == st and (not up or r["prev"] >= .03)]       # noqa: E731
    get = lambda sel, *k: [(r["day"], x) for r in sel for x in r.get(k, [])]     # noqa: E731
    o = ["## 資料量", "", "| 資料 | 股票日 | 日期 |", "|---|---|---|"]
    for st in (("1 分 K 資料", 1), ("2 分 K 資料", 2), ("5 分 K 60 天", 5), ("更早", 5)):
        s = pick(st)
        o.append(f"| {st[0]} | {len(s)} | {min(r['day'] for r in s)}～{max(r['day'] for r in s)}，{len({r['day'] for r in s})} 天 |")
    o += ["", "## A. 碰線後先退 1/4 格（而不是先穿過 1/4 格）的比例", "", "| 資料・週期 | 方向 | 第幾次碰 | 你的線 | 平移的線 | 差 | t |", "|---|---|---|---|---|---|---|"]
    for st in sets:
        for side, sn in ((-1, "從下面碰"), (1, "從上面碰")):
            for c in (1, 2, 3):
                u, v = (get(pick(st), "turn", g, side, c) for g in ("user", "shift"))
                if len(u) > 1 and len(v) > 1:
                    d, t = U.diff(u, v)
                    o.append(f"| {st[0]}・{st[1]} 分 | {sn} | {'3 次以上' if c == 3 else c} | {U.stat(u)[0] * 100:.0f}%（{len(u)}） | {U.stat(v)[0] * 100:.0f}%（{len(v)}） | {d * 100:+.0f} | {t:.1f} |")
    hd = " | 筆數 | 毛利 | 扣成本 | t | 勝率 | 停損率 | 停損距離 | 平移的線 | 差 | t |\n|" + "---|" * 11

    def line(nm, sel, *k):
        w, v = get(sel, "user", *k), get(sel, "shift", *k)
        if len(w) < 5:
            return f"| {nm} | {len(w)} |" + " |" * 9
        u = [(d, x[1]) for d, x in w]
        m, t = U.stat(u)
        df, td = U.diff(u, [(d, x[1]) for d, x in v])
        return (f"| {nm} | {len(w)} | {P(sum(x[0] for _, x in w) / len(w))} | {P(m)} | {t:.1f} | {sum(x > 0 for _, x in u) / len(u) * 100:.0f}% | {sum(x[2] == 'stop' for _, x in w) / len(w) * 100:.0f}% | "
                f"{sorted(x[3] for _, x in w)[len(w) // 2] * 100:.1f}% | {P(U.stat([(d, x[1]) for d, x in v])[0])} | {P(df)} | {td:.1f} |")

    o += ["", "## B. 做空，主要那組（停損＝高點＋3 檔、碰到下面第 1 條線全出）"]
    for up, un in ((False, "全部日子"), (True, "昨漲 ≥3%")):
        o += ["", f"### {un}", "", "| 資料・看訊號的週期・進場" + hd]
        o += [line(f"{st[0]}・{st[1]} 分・{how}", pick(st, up), how, *MAIN) for how in HOWS for st in sets]
    o += ["", "## C. 換停損檔數、停利", "", "| 資料・週期・進場・停損・停利" + hd]
    for st in (("1 分 K 資料", 1), ("2 分 K 資料", 2), ("5 分 K 60 天", 5), ("更早", 5)):
        for how in HOWS:
            o += [line(f"{st[0]}・{st[1]} 分・{how}・＋{n} 檔・{tp}", pick(st), how, n, tp) for n, tp in ((1, MAIN[1]), (5, MAIN[1]), (3, "兩批"), (3, "抱到 13:20"))]
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="2026-12-23")
    ap.add_argument("--out")
    x = ap.parse_args(argv)
    jobs = [(c, r["a"], (r["b"] - r["a"]) / r["k"], r["b"], x.day) for c, r in K.load(f"{ROOT}/data/user_lines.txt").items() if r["day"] == x.day]
    with Pool(2) as p:
        s = report([r for q in p.imap_unordered(one, jobs) for r in q])
    if x.out:
        with open(x.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(s)
    print(s)


if __name__ == "__main__":
    main()

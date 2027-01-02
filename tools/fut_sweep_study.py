"""影片的「掃停損三步」拿去台指期測（使用者 2027-01-02 同意）。**規則在抓到資料以前就寫死，看完成績不改。**

資料：永豐連續近月 TXFR1 的 1 分 K（sj_futures.py，2020-03-23 起），合成 5 分 K；日盤 08:45～13:45、夜盤 15:00～05:00 分開算。
訊號：lab_sweep 同一套（做空＝價格乘 −1）。前低／前高＝前兩個盤＋這個盤。三種：s3（5 分 K 小低點）、y（前兩個盤的最低／最高）、q3（整套用 15 分 K）
進場：走完第 1 步、第 3 步各算一種，下一根開盤進；一個盤每種只做第一次；收盤前 1 小時內不進
停損：掃損最低點外 1 點，至少離進場價 0.05%。出場兩種：影片目標（上方最近的前高，離進場 ≥0.05% 才用）、抱到收盤前 5 分鐘
換月：結算日（第三個星期三，放假就順延）的日盤、夜盤和隔天日盤不做，因為前兩個盤可能是不同月份的合約
成本：期交稅來回 0.004%、手續費單邊 50 元（大台，假設）、滑價單邊 1 點＋0.005%（假設）；另外印滑價 2 倍
對照：同一種盤、同一根、同樣停損距離，隨便挑同一段時間的別天進場，一筆配 3 個
分段：A＝2020-03～2023-06 找、B＝2023-07～2024-12 驗、C＝2025-01 以後最後一關
一共 2 方向 × 2 種盤 × 3 種前低 × 2 步 × 2 出場＝48 種，所以：
  A 要 ≥200 筆、平均 >0、t ≥3.08（0.05÷48）、而且贏對照（差 t ≥2）；過的才印 B：≥60 筆、平均 >0、t ≥2；B 過的才印 C：同 B，再加滑價 2 倍還是正的
  沒有一種過 A 就是沒有用，不再換參數試
結果（2027-01-02）：48 種都沒過 A，B、C 沒看（knowledge/lab/notes.md 第 23 輪）

  python tools/fut_sweep_study.py
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import os
import random
import statistics
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import heat_second_check as H  # noqa: E402
import lab as L  # noqa: E402
import lab_sweep as W  # noqa: E402

DIR = f"{L.ROOT}/data/raw/sjfut"
SPAN = {"日盤": 60, "夜盤": 168}
KINDS, STEPS, EXITS, MIN = ("s3", "y", "q3"), (1, 3), ("目標", "收盤"), .0005
NEED = statistics.NormalDist().inv_cdf(1 - .05 / 48)


def load(code: str = "TXFR1") -> list:
    out = []
    for p in sorted(glob.glob(f"{DIR}/{code}/*.json")):
        with open(p, encoding="utf-8") as f:
            out += json.load(f)
    return out


def slot(t: int) -> tuple | None:
    """1 分 K 開始時間 → (哪一天的盤, 日盤／夜盤, 第幾根 5 分 K)；夜盤過午夜算前一天的。"""
    d = dt.datetime.fromtimestamp(t, dt.timezone.utc)
    m = d.hour * 60 + d.minute
    if 525 <= m < 825:
        return d.date(), "日盤", (m - 525) // 5
    if m >= 900:
        return d.date(), "夜盤", (m - 900) // 5
    return (d.date() - dt.timedelta(1), "夜盤", (m + 540) // 5) if m < 300 else None


def sessions(rows: list) -> list:
    """→ [(日期, 日盤／夜盤, [(第幾根, 開, 高, 低, 收, 量)])]，照時間排。"""
    S: dict = {}
    for t, o, h, lo, c, v in rows:
        k = slot(t)
        if k is None:
            continue
        g = S.setdefault((k[0], k[1] == "夜盤"), {})
        b = g.get(k[2])
        g[k[2]] = (k[2], o, h, lo, c, v) if b is None else (k[2], b[1], max(b[2], h), min(b[3], lo), c, b[5] + v)
    return [(d, "夜盤" if n else "日盤", [g[i] for i in sorted(g)]) for (d, n), g in sorted(S.items())]


def settle(days: list) -> set:
    """每個月的結算日：第三個星期三，那天沒開盤就順延到下一個交易日。"""
    D, out = sorted(days), set()
    for y, m in {(d.year, d.month) for d in D}:
        f = dt.date(y, m, 1)
        w = f + dt.timedelta((2 - f.weekday()) % 7 + 14)
        x = next((d for d in D if d >= w), None)
        if x:
            out.add(x)
    return out


def part_of(d: dt.date) -> str:
    return "A" if d <= dt.date(2023, 6, 30) else "B" if d <= dt.date(2024, 12, 31) else "C"


def cost(px: float, slip: float = 1.) -> float:
    return .00004 + 2 * (50 / 200 + slip * (1 + .00005 * px)) / px


def play(bars: list, n: int, side: int, stop: float, target: float | None, last: int) -> tuple | None:
    """第 n 根收完、下一根開盤進；同一根碰到停損和目標算停損。回 (沒扣成本的報酬, 怎麼出場, 進場價)。"""
    if n + 1 >= len(bars):
        return None
    px = bars[n + 1][1]
    if side * (px - stop) <= 0:
        return None
    for m in range(n + 1, len(bars)):
        i, o, h, lo, c, _ = bars[m]
        ex = None
        if (lo if side > 0 else -h) <= side * stop:
            ex, why = (stop if m == n + 1 else (min if side > 0 else max)(o, stop)), "停損"
        elif target is not None and side * ((h if side > 0 else lo) - target) > 0:
            ex, why = target, "目標"
        elif i >= last or m == len(bars) - 1:
            ex, why = c, "收盤"
        if ex is not None:
            return side * (ex - px) / px, why, px
    return None


def jobs(S: list) -> list:
    """[(日期, 盤, 這個盤的 K, 前兩個盤接起來的 K)]；前盤的編號往後推（3 的倍數），合 15 分 K 才不會混在一起。"""
    st = settle([d for d, k, _ in S if k == "日盤"])
    out = []
    for j in range(2, len(S)):
        d, k, b = S[j]
        bad = d in st or k == "日盤" and max((x for x, q, _ in S[:j] if q == "日盤"), default=d) in st
        if bad or len(b) < SPAN[k] * .8 or any(len(S[q][2]) < SPAN[S[q][1]] * .6 for q in (j - 1, j - 2)) or (d - S[j - 2][0]).days > 15:
            continue
        out.append((d, k, b, S[j - 2][2] + [(q[0] + 300, *q[1:]) for q in S[j - 1][2]]))
    return out


def one(job: tuple) -> list:
    d, k, b, pre = job
    at, out, last = {q[0]: n for n, q in enumerate(b)}, [], SPAN[k] - 2
    for side in (1, -1):
        for kind in KINDS:
            seen = set()
            for i, step, e in W.day(pre, b, [], side, kind):
                if step not in STEPS or step in seen or i not in at or i >= SPAN[k] - 13:
                    continue
                n, p = at[i], b[at[i]][4]
                st = side * min(side * (e["ext"] - side), side * p * (1 - side * MIN))
                tp = e["target"] if e["target"] and side * (e["target"] / p - 1) >= MIN else None
                r = {x: play(b, n, side, st, tp if x == "目標" else None, last) for x in EXITS}
                if None in r.values():
                    continue
                seen.add(step)
                out.append({"day": d, "part": part_of(d), "ses": k, "side": side, "kind": kind, "step": step, "i": i, "risk": abs(st / p - 1), "tp": tp and abs(tp / p - 1), "r": {x: (v[0] - cost(v[2]), v[0] - cost(v[2], 2), v[1]) for x, v in r.items()}})
    return out


def control(X: list, J: list, seed: int = 20270102) -> list:
    R, pool, out = random.Random(seed), {}, []
    for d, k, b, _ in J:
        for n, q in enumerate(b):
            pool.setdefault((part_of(d), k, q[0]), []).append((d, b, n))
    for v in X:
        c = pool[v["part"], v["ses"], v["i"]]
        for _ in range(3):
            d, b, n = R.choice(c)
            p, s = b[n][4], v["side"]
            r = {x: play(b, n, s, p * (1 - s * v["risk"]), p * (1 + s * v["tp"]) if v["tp"] and x == "目標" else None, SPAN[v["ses"]] - 2) for x in EXITS}
            if d != v["day"] and None not in r.values():
                out.append({**v, "day": d, "r": {x: (y[0] - cost(y[2]), 0., y[1]) for x, y in r.items()}})
    return out


def cells(X: list) -> dict:
    out: dict = {}
    for v in X:
        for x in EXITS:
            out.setdefault((v["side"], v["ses"], v["kind"], v["step"], x), {}).setdefault(v["part"], []).append((v["day"], *v["r"][x]))
    return out


def passed(x: list, c: list, part: str) -> tuple:
    """(過不過, 說明)"""
    a, b = [v[:2] for v in x], [v[:2] for v in c]
    m, t = L.tstat(a)
    d, dtt = H.diff(a, b) if len(a) > 1 and len(b) > 1 else (0., 0.)
    two = sum(v[2] for v in x) / max(1, len(x))
    ok = m > 0 and (len(x) >= 200 and t >= NEED and dtt >= 2 if part == "A" else len(x) >= 60 and t >= 2 and (part == "B" or two > 0))
    return ok, f"{len(x):5} 筆 {m:+.3%} t {t:.1f}｜滑 2 倍 {two:+.3%}｜贏對照 {d:+.3%} t {dtt:.1f}｜停損 {sum(v[3] == '停損' for v in x) / max(1, len(x)):.0%}"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rows = load()
    if not rows:
        raise SystemExit("還沒有台指期資料：先在電腦上跑 python tools\\sj_futures.py")
    S = sessions(rows)
    J = jobs(S)
    print(f"{len(rows)} 根 1 分 K、{len(S)} 個盤（{S[0][0]}～{S[-1][0]}），能用 {len(J)} 個")
    with Pool(L.JOBS) as p:
        X = [v for x in p.imap_unordered(one, J, chunksize=40) for v in x]
    X.sort(key=lambda v: (v["day"], v["ses"], v["side"], v["kind"], v["step"]))
    A, C = cells(X), cells(control(X, J))
    for k in sorted(A, key=str):
        nm = f"{'做多' if k[0] > 0 else '做空'} {k[1]} {k[2]:2} 第 {k[3]} 步 {k[4]}"
        for part in "ABC":
            ok, s = passed(A[k].get(part, []), C.get(k, {}).get(part, []), part)
            print(f"{nm} {part} {s} {'過' if ok else '沒過'}")
            if not ok:
                break


if __name__ == "__main__":
    main()

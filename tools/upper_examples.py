"""當日備選區頁面的「上方區間＋40 均上面」案例（使用者 12/28 要 5～10 個看盤的例子）→ validation/page/examples.json。

母體：old_check.py --recent 的快取（最近兩年、昨漲 ≥3% 的二攻，已扣掉排查第一、二批），訊號做在收盤所在或昨收上方的區間、
      訊號那根收盤還在 5 分 K 40 均上面（live_server 的標示同一套）。再扣掉排查頁的所有題目（第三批還沒寫，不能洩題）和畫線頁的圖。
挑法（不是挑最賺的）：照這一組「抱到 13:20 賺／抱到 13:20 賠／停損」的比例分配張數，各自用固定種子隨機抽，股票和日期不重複。
nightly.build_page 每晚重建頁面時會把這個檔放進去；要換例子就改 --seed 重跑，再 python tools/upper_examples.py --page 重建頁面。
  python tools/upper_examples.py [--n 8] [--seed 20261228] [--page]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import pickle
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import review_batch3 as T3  # noqa: E402
import review_rules_study as R  # noqa: E402
import zone_near_study as Q  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import load  # noqa: E402

ROOT = Q.ROOT
OUT = f"{ROOT}/validation/page/examples.json"
KIND = {"win": "抱到 13:20，賺", "lose": "抱到 13:20，賠", "stop": "停損"}


def kind(v: dict) -> str:
    return "stop" if v["why"] == "stop" else "win" if v["ret"] + Q.CUT_COST > 0 else "lose"


def split(n: int, count: dict) -> dict:
    """照比例分配張數（最大餘數法），每種至少 1 張。"""
    tot = sum(count.values())
    raw = {k: n * c / tot for k, c in count.items()}
    out = {k: max(1, int(x)) for k, x in raw.items()}
    for k in sorted(raw, key=lambda k: int(raw[k]) - raw[k]):
        if sum(out.values()) < n:
            out[k] += 1
    while sum(out.values()) > n:                                                 # 至少 1 張把總數撐多了：從最多的扣
        out[max(out, key=out.get)] -= 1
    return out


def group(name: str) -> list:
    """上方區間＋40 均上面的那一組。"""
    with open(f"{ROOT}/data/raw/nightly/hist/detail_{name}.pkl", "rb") as f:
        vs = [v for v in pickle.load(f).values() if v["chg"] >= .03 and v["day"] >= Q.H.START]
    out = []
    for v in vs:
        z = Q.sig_zone(v)
        if z and z[1] >= v["pc"] and T3.place(v) == 2:
            out.append({**v, "sz": z})
    return out


def used() -> set:
    with open(f"{ROOT}/validation/review/samples.json", encoding="utf-8") as f:
        ids = {(r["day"], r["code"]) for r in json.load(f)}
    with open(f"{ROOT}/validation/draw/key.csv", encoding="utf-8") as f:
        return ids | {(r["date"], r["sym"].split(".")[0]) for r in csv.DictReader(f)}


def pick(vs: list, n: int, seed: int) -> list:
    skip = used()
    cand = sorted((v for v in vs if (v["day"].isoformat(), v["sym"].split(".")[0]) not in skip), key=lambda v: (v["day"], v["sym"]))
    rnd, out = random.Random(seed), []
    for k, m in split(n, {k: sum(kind(v) == k for v in vs) for k in KIND}).items():
        g = [v for v in cand if kind(v) == k]
        rnd.shuffle(g)
        for v in g:
            if m and all(v["sym"] != o["sym"] and v["day"] != o["day"] for o in out):
                out.append(v)
                m -= 1
    return sorted(out, key=lambda v: v["day"], reverse=True)


def pack(v: dict, names: dict) -> dict:
    sym, day = v["sym"], v["day"]
    bars = [b for b in load(f"{ROOT}/data/raw/sj5m/{sym}_5m_sj.json") if 0 <= I.minute_of(b) < I.CONT_END and b.time(8).date() <= day]
    ydays = sorted({b.time(8).date() for b in bars if b.time(8).date() < day})
    show = [b for b in bars if b.time(8).date() in (ydays[-1], day)]
    cl, ma = [b.close for b in bars], {}
    for j in range(len(bars) - len(show), len(bars)):
        ma[bars[j].ts] = round(sum(cl[j - 39:j + 1]) / 40, 3)
    row = lambda b: [I.minute_of(b) // 5, b.open, b.high, b.low, b.close, ma[b.ts]]                       # noqa: E731
    y, d = ([row(b) for b in show if (b.time(8).date() == day) == t] for t in (False, True))
    assert len(d) == len(v["d"]) and all(abs(a[4] - b[4]) < 1e-6 for a, b in zip(d, v["d"])), (sym, day)   # 和回測同一天、同樣的 K 棒
    dist, k = T3.dist(v), v["k"][-20:]
    rng = sum((x[1] - x[2]) / x[3] for x in k) / len(k)
    assert abs((d[v["i"]][4] / d[v["i"]][5] - 1) / rng - dist) < 5e-3, (sym, day, dist)                    # 畫出來的 40 均和分組用的是同一條
    past = M.signal_past(bars, day)
    zs = [[*M.round_zone(z[0], z[1]), z[2] if z[3] else M.recount([tuple(z[:3])], past)[0][2], z[3], int(abs(z[0] - v["sz"][0]) < 1e-9)] for z in v["z"]]
    return {"code": sym.split(".")[0], "name": (names.get(sym) or {}).get("name") or M.stock_name(sym) or "", "day": day.isoformat(), "chg": round(v["chg"], 4), "pc": v["pc"],
            "z": zs, "y": y, "d": d, "i": v["i"], "e": v["e"], "x": v["x"], "px": v["px"], "ex": v["ex"], "st": v["st"], "why": v["why"], "kind": kind(v),
            "dist": round(dist, 2), "rng": round(rng, 4), "ret": round(v["ret"] + Q.CUT_COST, 4), "drop": round(T3.drop(v), 4)}


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--seed", type=int, default=20261228)
    ap.add_argument("--page", action="store_true", help="只重建 index.html")
    a = ap.parse_args(argv)
    os.chdir(ROOT)
    if not a.page:
        old, new = group("old"), group("recent")
        s = {k: R.stat([(v["day"], v["ret"] + Q.CUT_COST) for v in g]) for k, g in (("all", old + new), ("recent", new))}
        with open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8") as f:
            names = json.load(f)
        rows = [pack(v, names) for v in pick(new, a.n, a.seed)]
        stat = {k: {"n": x[0], "avg": round(x[1], 5), "win": round(x[3], 3), "stop": round(sum(v["why"] == "stop" for v in g) / len(g), 3)}
                for (k, x), g in zip(s.items(), (old + new, new))}
        with open(OUT, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"stat": stat, "seed": a.seed, "rows": rows}, f, ensure_ascii=False, separators=(",", ":"))
        print(stat, "平均", f"{sum(r['ret'] for r in rows) / len(rows):+.2%}")
        for r in rows:
            print(r["code"], r["name"], r["day"], f"昨漲 {r['chg']:+.1%} 40均 {r['dist']:+.2f} {KIND[r['kind']]} {r['ret']:+.2%} 最多跌 {r['drop']:.1%}")
    import nightly
    with open(f"{ROOT}/validation/page/playbook_data.json", encoding="utf-8") as f:
        nightly.write_index(json.load(f))


if __name__ == "__main__":
    main()

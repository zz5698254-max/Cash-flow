"""樣本排查頁的資料（使用者 12/22）：從兩年的二攻訊號隨機抽幾十筆，讓使用者只看到進場那一刻，寫「想做／不想做的理由」，再揭曉結果。

母體＝strong_study.py 的快取裡：昨漲 ≥3%、非套牢、有二攻的（現行名單的條件，不看輸贏）。同一檔最多 2 筆。
抽到的寫進 validation/review/samples.json（一行一筆），頁面 validation/review/index.html 讀它；使用者寫的存在成品的資料庫 reviews/<id>。
量化理由時：這批樣本只拿來找規則，驗證一定要用沒抽到的。
  python tools/sample_review.py --n 60 --seed 20261222
再加一批：--batch 2 --seed <換一個>，舊的留著、接在後面。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pickle
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import fetch, load  # noqa: E402

OUT = f"{B.ROOT}/validation/review/samples.json"


def population(rows: list) -> list:
    return [r for r in rows if r["prev"] >= .03 and not r["trap"] and "second" in r["r"]]


def draw(pop: list, n: int, seed: int, used: set = frozenset(), per_sym: int = 2) -> list:
    """不看輸贏的隨機抽樣。"""
    pop = sorted(pop, key=lambda r: (r["day"], r["sym"]))
    random.Random(seed).shuffle(pop)
    cnt, out = {}, []
    for r in pop:
        k = sid(r["day"], r["sym"])
        if k in used or cnt.get(r["sym"], 0) >= per_sym:
            continue
        cnt[r["sym"]] = cnt.get(r["sym"], 0) + 1
        out.append(r)
        if len(out) == n:
            break
    return out


def sid(day: dt.date, sym: str) -> str:
    return f"{day:%Y%m%d}-{sym.split('.')[0]}"


def rnd(x: float) -> float:
    return round(x, 2)


def pack(bs: list, lots: int = 1) -> list:
    return [[rnd(b.open), rnd(b.high), rnd(b.low), rnd(b.close), round(b.volume / lots)] for b in bs]


def day_detail(c, zs) -> dict:
    e = B.second_entry(c, zs)
    t = T.trade(c, e) if e else None
    if not t:
        return {}
    return {"second": t["ret"], "d": [[I.minute_of(b) // 5] + x for b, x in zip(c.bars, pack(c.bars))], "k": pack(c.hist[-120:], 1000), "pc": rnd(c.prev_close),
            "z": [[rnd(z[0]), rnd(z[1]), z[2], 1 if z[3] == "長期" else 0] for z in zs if z[1] > c.prev_close * .88 and z[0] < c.prev_close * 1.12],
            "i": t["i_sig"], "e": t["i_e"], "x": t["j"], "px": rnd(t["entry"]), "ex": rnd(t["exit"]), "st": rnd(t["stop"]), "why": t["why"], "ty": "碰回區間" if e.setup == "S2H" else "沒碰回區間",
            "sg": ZT.surged(c.hist), "pd": c.hist[-1].time(8).date()}


def build(sel: list, batch: int) -> list:
    uni = B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A")
    udays = sorted({d for d, _ in uni})
    prevs = {}
    for d in {r["day"] for r in sel}:
        prevs[d] = max(x for x in udays if x < d)
    with open(f"{B.ROOT}/data/tw_profiles.json", encoding="utf-8") as f:
        names = json.load(f)
    for q in sorted({r["sym"] for r in sel}):
        if not (names.get(q) or {}).get("name"):
            names[q] = {"name": M.stock_name(q) or ""}
    tw = load(fetch("^TWII", "5y", "1d", f"{B.ROOT}/data/raw/daily5y"))
    ti = {b.time(8).date(): k for k, b in enumerate(tw)}
    got = {}
    for sym in sorted({r["sym"] for r in sel}):
        want = {r["day"] for r in sel if r["sym"] == sym}
        p5 = f"{B.ROOT}/data/raw/sj5m/{sym}_5m_sj.json"
        for r in L.collect_one((p5, f"{B.ROOT}/data/raw/daily5y/{sym}_1d_5y.json", sym, max(want), {prevs[d] for d in want}, day_detail)):
            if r["day"] in want and r["r"]:
                got[r["day"], sym] = r
        yd: dict = {}
        for b in load(p5):
            yd.setdefault(b.time(8).date(), []).append(b)
        for d in want:
            r = got.get((d, sym))
            if r:
                pd, on = r["r"]["pd"], lambda q: [b for b in yd[q] if 0 <= I.minute_of(b) < I.CONT_END]      # 永豐分 K 的量本來就是張
                r["y"] = [[I.minute_of(b) // 5] + x for b, x in zip(on(pd), pack(on(pd)))]
                r["w"] = [rnd(b.close) for q in sorted(q for q in yd if q < pd)[-3:] for b in on(q)][-39:]     # 更早的收盤，讓均線從昨天第一根就有
    out = []
    for s in sel:
        r = got[s["day"], s["sym"]]
        v = r["r"]
        assert abs(v["second"] - s["r"]["second"]) < 1e-9, (s["sym"], s["day"])   # 和回測同一筆
        k = ti.get(s["day"])
        out.append({"id": sid(s["day"], s["sym"]), "b": batch, "code": s["sym"].split(".")[0], "name": (names.get(s["sym"]) or {}).get("name") or "", "day": s["day"].isoformat(),
                    "ret": round(v["second"], 5), "chg": round(s["prev"], 4), "gap": round(s["gap"], 4), "ush": round(s["ush"], 3),
                    "m1": round(tw[k - 1].close / tw[k - 2].close - 1, 4) if k else None, "m0": round(tw[k].open / tw[k - 1].close - 1, 4) if k else None,
                    **{q: v[q] for q in ("pc", "z", "i", "e", "x", "px", "ex", "st", "why", "ty", "sg", "k", "d")}, "y": r["y"], "w": r["w"]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--seed", type=int, default=20261222)
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--cache", default=f"{B.ROOT}/data/raw/strong_rows.pkl")
    a = ap.parse_args(argv)
    with open(a.cache, "rb") as f:
        pop = population(pickle.load(f))
    old = []
    if a.batch > 1:
        with open(OUT, encoding="utf-8") as f:
            old = [r for r in json.load(f) if r["b"] != a.batch]
    new = build(draw(pop, a.n, a.seed, {r["id"] for r in old}), a.batch)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in old + new) + "\n]\n")
    m = lambda xs: f"{sum(xs) / len(xs):+.2%}、勝率 {sum(x > 0 for x in xs) / len(xs):.0%}"       # noqa: E731
    print(f"母體 {len(pop)} 筆（{m([r['r']['second'] for r in pop])}）；這批 {len(new)} 筆（{m([r['ret'] for r in new])}），漲停 {sum(r['chg'] >= .095 for r in new)} 筆；{os.path.getsize(OUT) / 1e3:.0f} KB")


if __name__ == "__main__":
    main()

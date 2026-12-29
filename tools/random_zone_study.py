"""二攻做在我們的區間，有沒有比亂畫的區間好（使用者 12/29：遠期區間的表現是不是比亂畫更好？）。

看成績以前寫死的：
  亂畫＝把「別檔、別天」的區間圖整張搬過來，照離昨收的 % 換算到這檔：寬度、數量、間距、離昨收的遠近分布都和真的一樣，只有位置跟這檔的歷史無關
  現行區間（20 天＋長期）：每個股票日換一張現行的圖，重複 40 次；另外再把碰到真區間的亂畫區拿掉（純粹畫在空隙）
  遠期區間：只看有遠期區間的股票日，換一張遠期的圖（和現行重疊的一樣拿掉），重複 300 次
  選股、進場、停損、出場都一樣；都分全部、平盤以上、主打的位置（上方區間＋還在 40 均上面、停損沒超過漲停）、主打的位置＋平盤以上
  看真的排在亂畫的第幾：贏過 95% 以上才說「比亂畫好」；50% 上下就是分不出來。扣進出各滑半檔、2 折
  python tools/random_zone_study.py --build                      # 整理資料（約 2 分鐘，存 data/raw/zone_ctx.pkl）
  python tools/random_zone_study.py --out validation/2026-12-29_區間和亂畫的比.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pickle
import random
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import far_zone_study as F  # noqa: E402
from intraday import CONT_END, DayCtx, minute_of  # noqa: E402

B, L, ZT = F.B, F.L, F.ZT
CTX = f"{B.ROOT}/data/raw/zone_ctx.pkl"
REPS, REPS_FAR = 40, 300
SEL = (("全部", lambda v: True), ("平盤以上", lambda v: v["par"]), ("主打的位置", lambda v: v["best"]), ("主打的位置＋平盤以上", lambda v: v["best"] and v["par"]))


def keep(c, zs) -> dict:
    far, j = F.REC.pop("far", []), F.REC.pop("j", 0)
    pc = c.prev_close
    if pc / c.hist[-2].close - 1 < .03 or ZT.trapped(ZT.overhead(c.hist)):
        return {}
    h = c.hist[-20:]
    fz = [z for z in far if not any(z[0] < y and z[1] > x for x, y, *_ in zs)] if j >= ZT.LONG_DAYS else []
    return {"c": DayCtx(c.day, c.bars, pc, hist=[]), "cur": [(z[0] / pc, z[1] / pc) for z in zs], "far": [(z[0] / pc, z[1] / pc) for z in fz],
            "adr": sum((b.high - b.low) / b.close for b in h) / len(h)}


def one(job):
    L.load, L._Zones = F.load, F.Rec
    F.REC.clear()
    rs = {r["day"]: {"sym": r["sym"], **r["r"]} for r in L.collect_one(job) if r["r"]}
    last: list = []
    for b in F.REC.get("b5", []) if rs else []:
        d = b.time(8).date()
        if d in rs and "pre" not in rs[d]:
            rs[d]["pre"] = last[-45:]
        if 0 <= minute_of(b) < CONT_END:
            last.append(b.close)
            del last[:-60]
    return list(rs.values())


def build(end: dt.date, jobs: int = 4) -> list:
    by: dict = {}
    for d, s in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"):
        by.setdefault(s, set()).add(d)
    p = lambda s: (f"{B.ROOT}/data/raw/sj5m/{s}_5m_sj.json", f"{B.ROOT}/data/raw/daily5y/{s}_1d_5y.json")   # noqa: E731
    todo = [(*p(s), s, end, ds, keep) for s, ds in sorted(by.items()) if all(map(os.path.exists, p(s)))]
    with Pool(jobs) as pool:
        return sorted((r for x in pool.imap_unordered(one, todo, chunksize=4) for r in x), key=lambda r: (r["c"].day, r["sym"]))


def hit(a, b) -> bool:
    return a[0] < b[1] - 1e-9 and a[1] > b[0] + 1e-9


def play(r: dict, zs: list) -> dict | None:
    """zs＝（下緣, 上緣）÷ 昨收。回傳這天第一個二攻的成績。11:00 前沒碰到的區先拿掉，結果一樣、比較快。"""
    c, pc = r["c"], r["c"].prev_close
    top = max((b.high for b in c.bars if minute_of(b) < 120), default=0)
    zs = [(a * pc, b * pc, 9, "") for a, b in zs if a * pc <= top]
    e = B.second_entry(c, zs) if zs else None
    t = F.T.trade(c, e) if e else None
    if not t:
        return None
    px, ex = t["entry"], t["exit"]
    q = (r["pre"] + [b.close for b in c.bars[:t["i_sig"] + 1]])[-40:]
    return {"r": t["ret"] + .8 * .001425 * (px + ex) / px - (F.tick(px) + F.tick(ex)) / 2 / px, "stop": t["why"] == "stop", "par": px >= pc - 1e-9,
            "best": e.level + e.width >= pc and t["stop"] <= pc * 1.1 + 1e-9 and len(q) == 40 and (q[-1] / (sum(q) / 40) - 1) / r["adr"] > .10}


def summary(g: list) -> dict:
    out = {}
    for nm, f in SEL:
        x = [v for v in g if v and f(v)]
        out[nm] = (len(x), sum(v["r"] for v in x) / len(x) if x else 0., sum(v["stop"] for v in x) / len(x) if x else 0.)
    return out


R: list = []


def _init() -> None:
    with open(CTX, "rb") as f:
        R.extend(pickle.load(f))


def rep(job: tuple) -> dict:
    """一次亂畫：每個股票日抽一張別檔的圖。"""
    kind, seed = job
    rng, src = random.Random(f"{kind}{seed}"), "far" if kind == "far" else "cur"
    days = [r for r in R if r[src]]
    out = []
    for r in days:
        o = rng.choice(days)
        while o["sym"] == r["sym"]:
            o = rng.choice(days)
        ban = r["cur"] if kind == "far" else r["cur"] + r["far"] if kind == "gap" else []
        out.append(play(r, [z for z in o[src] if not any(hit(z, y) for y in ban)]))
    return summary(out)


def table(nm: str, real: dict, sims: list) -> list:
    o = ["", f"## {nm}（亂畫 {len(sims)} 次）", "", "| | 真的：筆數、每筆 | 停損 | 亂畫平均：筆數、每筆 | 亂畫停損 | 亂畫的範圍（中間 90%） | 真的贏過幾成亂畫 |", "|---|---|---|---|---|---|---|"]
    for k, _ in SEL:
        n, m, s = real[k]
        x = sorted(q[k][1] for q in sims)
        a = [sum(q[k][i] for q in sims) / len(sims) for i in range(3)]
        o.append(f"| {k} | {n:,} 筆 {m:+.2%} | {s:.0%} | {a[0]:,.0f} 筆 {a[1]:+.2%} | {a[2]:.0%} | {x[int(len(x) * .05)]:+.2%}～{x[int(len(x) * .95)]:+.2%} | {sum(m > v for v in x) / len(x):.0%} |")
    return o


HEAD = """# 我們的區間和亂畫的比

產生：`python tools/random_zone_study.py --build` 再 `--out validation/2026-12-29_區間和亂畫的比.md`（共約 5 分鐘）

## 結論（12/29）

1. **現行區間（20 天＋長期）明顯比亂畫好**：主打的位置＋平盤以上 586 筆 +0.40%，亂畫平均 +0.10%，40 次全贏；停損率 28% 對 37%。只畫在空隙的更差（+0.04%，贏過 98%）。
2. **遠期區間看不出比亂畫好**：同樣條件 43 筆 +0.49%，亂畫平均 +0.17%，只贏過 70% 的亂畫（要 95%）；全部訊號 −0.12%，比亂畫的 +0.07% 還低。停損率 44% 對 42%，沒有現行區間那種「比較擋得住」的樣子。
3. 遠期筆數少，亂畫的範圍很寬（−0.97%～+1.40%），所以是「沒有證據說它有用」，不是「證明沒用」。維持只畫參考、不出訊號；原本想加的「遠期・觀察中」訊號也不加。
4. 亂畫在主打的位置也有 +0.08%～+0.17%：選股和位置本身就有一點優勢，區間再把它往上拉、少停損。
5. 要保留的地方：區間的寬度、門檻是用 2026-09-20 以後那段調的，這裡沒有另外拆開；這裡的成績也沒有拿掉暫停當沖、停券的。

"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--reps", type=int, default=REPS)
    ap.add_argument("--reps-far", type=int, default=REPS_FAR)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if a.build:
        x = build(dt.date.fromisoformat(a.end))
        with open(CTX, "wb") as f:
            pickle.dump(x, f)
        print(len(x), "個股票日，有遠期的", sum(bool(r["far"]) for r in x))
        return
    _init()
    real = summary([play(r, r["cur"]) for r in R if r["cur"]])
    rfar = summary([play(r, r["far"]) for r in R if r["far"]])
    jobs = [("cur", i) for i in range(a.reps)] + [("gap", i) for i in range(a.reps)] + [("far", i) for i in range(a.reps_far)]
    with Pool(4, _init) as pool:
        S = pool.map(rep, jobs, chunksize=2)
    by = {k: [s for (q, _), s in zip(jobs, S) if q == k] for k in ("cur", "gap", "far")}
    t = "\n".join([f"{R[0]['c'].day}～{R[-1]['c'].day}，{len(R):,} 個股票日（昨漲 ≥3%），其中 {sum(bool(r['far']) for r in R):,} 個有遠期區間。每筆＝2 折、扣進出各滑半檔。"]
                  + table("現行區間 vs 亂畫", real, by["cur"]) + table("現行區間 vs 只畫在空隙", real, by["gap"]) + table("遠期區間 vs 亂畫", rfar, by["far"])) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(HEAD + t)
    print(t)


if __name__ == "__main__":
    main()

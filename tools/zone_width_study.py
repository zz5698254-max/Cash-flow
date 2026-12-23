"""密集區能不能縮窄，讓進場和停損更精（使用者 12/23）。

現行：區間寬＝昨收×1.7%（固定；源自 2395 的 12 點），20 天 15 分 K ≥4 個轉折、長期 250 天 60 分 K ≥8 個。
母體＝名單 A＋昨收 ≥50 元＋非套牢＋昨漲 ≥3%；二攻（RH＋RN、11:00 前、13:20 那根收盤出、成本 0.435%）規則不變，只換區間或停損。
縮窄的做法（看結果以前就定好）：
  w0.6～w2.2  固定寬度改成昨收的 0.6／0.8／1.0／1.3／2.2%（轉折門檻不變）；w1.0s＝1.0%、門檻照比例降成 3／5
  core60／80  先照 1.7% 找出區間，再縮到「裝得下 60%／80% 轉折的最窄範圍」
  adr         寬＝20 天平均日振幅的 1/5，限制在 0.6～1.7%（波動小的股票畫窄）
  high        只用轉折高點（反壓）畫，寬 1.0%、門檻 3／5
停損（區間、進場不變）：ext＝只看碰進來以來最高＋1 檔（不管上緣）；att＝二攻那一波最高＋1 檔；sig＝訊號那根最高＋1 檔
R＝淨報酬 ÷ 停損距離（每筆都賭一樣多錢時的報酬）。
用法：python tools/zone_width_study.py --cache data/raw/width_rows.pkl --out <報告>    # 沒有快取約 3～4 分鐘
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pickle
import sys
from bisect import bisect_left
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import review_rules_study as R  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402

REC: dict = {}
_Base = L._Zones


class Rec(_Base):
    """記下 collect_one 剛才用的是哪一段（第 a～b−1 天），換寬度重畫用。"""

    def __init__(self, days):
        super().__init__(days)
        self.kind = [p[2] for p in I.series_pivots([b for d in days for b in d], 2)]

    def pick(self, a, b, width, extra, min_count):
        REC["short" if min_count == 4 else "long"] = (self, a, b)
        return _Base.pick(self, a, b, width, extra, min_count)

    def prices(self, a, b, high: bool = False) -> list:
        i0, i1 = bisect_left(self.ix, self.start[a] + 2), bisect_left(self.ix, self.start[b] - 2)
        return sorted(p for p, k in zip(self.px[i0:i1], self.kind[i0:i1]) if not high or k == "H")


def core(ps: list, lo: float, hi: float, frac: float) -> tuple[float, float]:
    """[lo, hi] 裡裝得下 frac 的轉折的最窄範圍。"""
    x = [p for p in ps if lo <= p <= hi]
    k = max(2, -(-len(x) * frac // 1))
    k = min(int(k), len(x))
    j = min(range(len(x) - k + 1), key=lambda q: x[q + k - 1] - x[q])
    return x[j], x[j + k - 1]


def draw(pc: float, last: float, w: float, mins: tuple, high: bool = False) -> list:
    out = []
    for key, base, extra, m in (("short", last, 0.0, mins[0]), ("long", pc, pc * w / 4, mins[1])):
        r = REC.get(key)
        if not r:
            out.append([])
            continue
        z, a, b = r
        if high:                                                                 # 換成只有高點的假物件，沿用同一個挑法
            s = object.__new__(_Base)
            ps = z.prices(a, b, True)
            s.start, s.ix, s.px, s.lo, s.hi = [0, len(ps) + 4], list(range(2, len(ps) + 2)), ps, [min(z.lo[a:b])], [max(z.hi[a:b])]
            out.append(_Base.pick(s, 0, 1, base * w, extra, m) or [])
        else:
            out.append(_Base.pick(z, a, b, base * w, extra, m) or [])
    return ZT.merge_zones(*out)


def trace(bars: list, pc: float, zone: tuple, i_sig: int, mode: str) -> tuple:
    """訊號那個區間：碰進來以來最高、第一次收破下緣以後最高（二攻那一波）。"""
    lo, hi = zone[0], zone[1]
    st = None
    for i, b in enumerate(bars[:i_sig + 1]):
        ref = bars[i - 1].close if i else pc
        if st is None:
            if not (ref < lo <= b.high):
                continue
            st = [b.high, None, None]
        else:
            st[0] = max(st[0], b.high)
            if st[1] is not None:
                st[1] = max(st[1], b.high)
        if b.close > hi:
            st = None
        elif st[1] is None:
            if b.close < lo:
                st[1], st[2] = 0.0, st[0]
        elif b.high > st[2] if mode == "H" else b.high >= lo:                    # 和 setup_second 一樣取消、重新碰
            st = None
    return tuple(st[:2]) if st else (None, None)


def up1(x: float) -> float:
    return I.ceil_tick(x + I.tick(x) * .5)


def rec(t: dict | None, zs: list | None = None) -> dict | None:
    return t and {"ret": t["ret"], "stop": t["why"] == "stop", "risk": t["stop"] / t["entry"] - 1, "i": t["i_sig"], "n": len(zs) if zs is not None else None}


WIDTHS = [("w0.6", .006, (4, 8)), ("w0.8", .008, (4, 8)), ("w1.0", .010, (4, 8)), ("w1.0s", .010, (3, 5)), ("w1.3", .013, (4, 8)), ("w1.7", .017, (4, 8)), ("w2.2", .022, (4, 8))]


def day(c, zs) -> dict:
    h = c.hist
    try:
        if h[-1].close / h[-2].close - 1 < .03 or ZT.trapped(ZT.overhead(h)) or len(c.bars) < 3:
            return {}
        pc = c.prev_close
        s, a, b = REC["short"]
        last = s.last[b - 1]
        adr = sum((x.high - x.low) / x.close for x in h[-20:]) / 20
        maps = {k: draw(pc, last, w, m) for k, w, m in WIDTHS}
        assert maps["w1.7"] == zs, "重畫的和正式版不同"
        ps = {"20天": s.prices(a, b)}
        if REC.get("long"):
            z, a2, b2 = REC["long"]
            ps["長期"] = z.prices(a2, b2)
        for f in (60, 80):
            maps[f"core{f}"] = [(*core(ps[z[3]], z[0], z[1], f / 100), z[2], z[3]) for z in zs]
        maps["adr"] = draw(pc, last, min(.017, max(.006, adr / 5)), (4, 8))
        maps["high"] = draw(pc, last, .010, (3, 5), True)
        out: dict = {"blind": Z.net_ret(c.bars[1].open, c.bars[-1].close, -1)}
        for k, m in maps.items():
            e = B.second_entry(c, m)
            out[k] = rec(T.trade(c, e) if e else None, [z for z in m if pc * .97 <= z[1] and z[0] <= pc * 1.05])
        e = B.second_entry(c, zs)
        t = T.trade(c, e) if e else None
        if t:
            zone = next(z for z in zs if z[0] == e.level)
            ext, att = trace(c.bars, pc, zone, e.i_sig, e.setup[-1])
            assert ext and abs(up1(max(ext, zone[1])) - e.stop) < 1e-6, "停損對不起來"
            for k, st in (("ext", up1(ext)), ("att", up1(att or ext)), ("sig", up1(c.bars[e.i_sig].high))):
                if t["entry"] < st:
                    px, _, why = Z.run_exit(c.bars, t["i_e"], -1, st, None, "hold")
                    out[k] = {"ret": Z.net_ret(t["entry"], px, -1), "stop": why == "stop", "risk": st / t["entry"] - 1, "i": e.i_sig, "n": None}
        return out
    finally:
        REC.pop("long", None)


def one(job):
    L._Zones = Rec
    REC.clear()
    return [r for r in L.collect_one(job) if r["r"]]


def collect(end: dt.date, jobs: int = 2) -> list:
    by: dict = {}
    for d, s in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"):
        by.setdefault(s, set()).add(d)
    p = lambda s: (f"{B.ROOT}/data/raw/sj5m/{s}_5m_sj.json", f"{B.ROOT}/data/raw/daily5y/{s}_1d_5y.json")   # noqa: E731
    todo = [(*p(s), s, end, ds, day) for s, ds in sorted(by.items()) if all(map(os.path.exists, p(s)))]
    with Pool(jobs) as pool:
        rs = [r for x in pool.imap_unordered(one, todo, chunksize=4) for r in x]
    return sorted(({k: r[k] for k in ("day", "sym", "prev", "r")} for r in rs), key=lambda r: (r["day"], r["sym"]))


MID = dt.date(2026, 1, 1)
NM = {"w0.6": "固定 0.6%", "w0.8": "固定 0.8%", "w1.0": "固定 1.0%", "w1.0s": "固定 1.0%，轉折門檻降成 3／5", "w1.3": "固定 1.3%", "w1.7": "**現行：固定 1.7%**", "w2.2": "固定 2.2%",
      "core80": "1.7% 找出來，縮到裝得下 80% 轉折", "core60": "1.7% 找出來，縮到裝得下 60% 轉折", "adr": "照波動：日振幅的 1/5（0.6～1.7%）", "high": "只用轉折高點，1.0%",
      "ext": "碰進來以來最高＋1 檔（不管上緣）", "att": "二攻那一波最高＋1 檔", "sig": "訊號那根最高＋1 檔"}


def med(v: list) -> float:
    return sorted(v)[len(v) // 2] if v else 0


def tab(rs: list, ks: list, paired: bool = False) -> list[str]:
    o = ["| 做法 | 每筆淨 | 2025 年 | 2026 年 | 被停損 | 停損距離中位數 | R（t） | " + ("和現行差（t）" if paired else "附近幾個區") + " |", "|---" * 8 + "|"]
    for k in ks:
        x = [(r["day"], r["r"][k], r["r"]) for r in rs if r["r"].get(k)]
        if len(x) < 10:
            continue
        s = R.stat([(d, t["ret"]) for d, t, _ in x])
        h = [R.stat([(d, t["ret"]) for d, t, _ in x if (d < MID) == w]) for w in (True, False)]
        rr = R.stat([(d, t["ret"] / max(t["risk"], .003)) for d, t, _ in x])
        if paired:
            p = R.stat([(d, t["ret"] - q["w1.7"]["ret"]) for d, t, q in x])
            tail = f"{p[1]:+.2%}（{p[2]:.1f}）" if k != "w1.7" else "—"
        else:
            tail = f"{sum(t['n'] for _, t, _ in x) / len(x):.1f}"
        o.append(f"| {NM[k]} | {R.fmt(s)} | {h[0][1]:+.2%} | {h[1][1]:+.2%} | {sum(t['stop'] for _, t, _ in x) / len(x):.0%} | {med([t['risk'] for _, t, _ in x]):.1%} | {rr[1]:+.3f}（{rr[2]:.1f}） | {tail} |")
    return o + [""]


CONCLUSION = ("**結論（2026-12-23）**：縮窄沒有變精，反而變差：固定 1.0% 是 −0.01%、縮到 60% 核心 −0.09%，停損率從 25% 升到 38～47%。區間不變、只收緊停損也全部變差（t −3.8～−5.7）。停損近的那段距離，大多落在股價正常的晃動裡。"
              "唯一沒有變差的是照波動調寬（日振幅的 1/5）：每筆 +0.11%，停損距離 2.7% → 2.2%；昨天漲停的 +0.37%，兩年都正。現行訊號裡它也出訊號的 +0.26%、沒出的 −0.01%（t 2.4），只算線索。正式畫法不改。")


def report(rows: list) -> str:
    lim = [r for r in rows if r["prev"] >= .095]
    zk, sk = ["w0.6", "w0.8", "w1.0", "w1.0s", "w1.3", "w1.7", "w2.2", "core80", "core60", "adr", "high"], ["w1.7", "ext", "att", "sig"]
    o = ["# 密集區縮窄，進場和停損能不能更精", "", f"期間 {rows[0]['day']}～{rows[-1]['day']}，{len(rows)} 個股票日。規則見 `tools/zone_width_study.py` 開頭；t 以日期分群。一次看 10 種畫法＋3 種停損，單一種要 t 差約 3 才算數。", "", CONCLUSION, ""]
    o += ["## ① 換畫法（進場、停損都跟著新的區間走）", ""] + tab(rows, zk) + ["### 只看昨天漲停的", ""] + tab(lim, zk)
    o += ["## ② 區間和進場不變，只收緊停損", ""] + tab(rows, sk, True) + ["### 只看昨天漲停的", ""] + tab(lim, sk, True)
    o += ["## ③ 現行訊號，窄區間有沒有也出訊號（窄的當確認）", "", "| 窄的 | 現行有、窄的也有 | 現行有、窄的沒有 | 差（t） | 2025 年差 | 2026 年差 |", "|---" * 6 + "|"]
    for k in ("w0.8", "w1.0", "core60", "adr", "high"):
        g = [[(r["day"], r["r"]["w1.7"]["ret"]) for r in rows if r["r"].get("w1.7") and bool(r["r"].get(k) and r["r"][k]["i"] <= r["r"]["w1.7"]["i"]) == w] for w in (True, False)]
        if min(map(len, g)) < 20:
            continue
        d = [R.diff_t(*[[x for x in y if f(x)] for y in g]) for f in (lambda x: True, lambda x: x[0] < MID, lambda x: x[0] >= MID)]
        o.append(f"| {NM[k]} | {R.fmt(R.stat(g[0]))} | {R.fmt(R.stat(g[1]))} | {d[0][0]:+.2%}（{d[0][1]:.1f}） | {d[1][0]:+.2%} | {d[2][0]:+.2%} |")
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--cache", default=f"{B.ROOT}/data/raw/width_rows.pkl")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if not os.path.exists(a.cache):
        rows = collect(dt.date.fromisoformat(a.end))
        with open(a.cache, "wb") as f:
            pickle.dump(rows, f)
    with open(a.cache, "rb") as f:
        rows = pickle.load(f)
    t = report(rows)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

"""實戰案例頁：把回測裡每一筆真的成交（不挑）連同當天 5 分 K、區間、訊號、進出場點寫成 JSON，套進
validation/cases/template.html 產生 index.html。

收錄：
  main  現行打法（§7.6）：昨漲 ≥1%、收盤 ≥50 元、非嚴重套牢、09:00～10:00、區間＝20 天 15 分 K＋250 天 60 分 K 長期，
        Z 衝上壓回空，停損＝max(碰進來以來最高, 上緣)＋半 tick 進位，抱到 13:25 前最後一根收盤。
  G     跳空進壓力區失敗空（§7.8 其他打法裡唯一淨報酬為正的；同樣只收 ≥50 元、非套牢）。
每筆另外算「同一天 09:05 直接空、抱到收盤」當對照。
只用 Python 標準函式庫。"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
from intraday import ceil_tick  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402
from market_data import load  # noqa: E402
from zone_playbook import load_pool, net_ret, prev_ret, run_exit, setup_zone  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hhmm(b) -> str:
    return b.time(8).strftime("%H:%M")


def arrival(ctx, i_sig: int, zone) -> int:
    """訊號那根往回找「從下面碰進下緣」那根（Z 的 ①）。"""
    lo = zone[0]
    for i in range(i_sig, -1, -1):
        b = ctx.bars[i]
        ref = ctx.bars[i - 1].close if i else ctx.prev_close
        if ref is not None and ref < lo <= b.high:
            return i
    return i_sig


STOPS = {   # 換停損（空單）：ref＝max(碰進來以來最高, 上緣)，w＝區間寬，px＝進場價
    "w05": lambda ref, w, px: ceil_tick(ref + w * 0.5),
    "w1": lambda ref, w, px: ceil_tick(ref + w),
    "w2": lambda ref, w, px: ceil_tick(ref + w * 2),
    "p3": lambda ref, w, px: ceil_tick(px * 1.03),
    "p5": lambda ref, w, px: ceil_tick(px * 1.05),
    "none": lambda ref, w, px: None,
}


def alt_exits(ctx, e, zones, px: float, i_arr: int | None = None) -> dict:
    """同一筆換別的出場：到下一個（下方）區間上緣停利、走 1 個區間寬先出一半、走 1 個寬以後停損移到進場價；
    以及換停損（STOPS，都抱到收盤）。回傳 {名稱: 淨報酬}；換停損的另外回傳 stop_<名稱>＝停損價。"""
    below = [z[1] for z in zones if z[1] < px]
    tgt = max(below) if below else None
    out = {}
    for k, target, mode in (("zone", tgt, "hold"), ("half", None, "half"), ("be", None, "be")):
        ex, _, _ = run_exit(ctx.bars, e.i_sig + 1, e.side, e.stop, target, mode, width=e.width)
        out[k] = round(net_ret(px, ex, e.side), 5)
    if e.side < 0 and e.level is not None:
        hi = e.level + e.width if e.setup == "Z" else e.level
        a = e.i_sig if i_arr is None else i_arr
        ref = max(hi, max(b.high for b in ctx.bars[a:e.i_sig + 1]))
        for k, f in STOPS.items():
            st = f(ref, e.width, px)
            ex, _, _ = run_exit(ctx.bars, e.i_sig + 1, -1, st, None, "hold")
            out[k] = round(net_ret(px, ex, -1), 5)
            out["stop_" + k] = st
    return out


def case(sym: str, name: str, ctx, e, zones, kind: str, hist: list) -> dict | None:
    t = T.trade(ctx, e)
    if t is None:
        return None
    m = re.search(r"區間([\d.]+)～([\d.]+)", e.note)
    lo, hi = (float(m.group(1)), float(m.group(2))) if m else (None, None)
    z = next((z for z in zones if abs(z[0] - lo) < 1e-6 and abs(z[1] - hi) < 1e-6), None)
    ov = ZT.overhead(hist)
    return {
        "kind": kind, "sym": sym.replace(".TWO", "").replace(".TW", ""), "name": name, "day": ctx.day.isoformat(),
        "prev": round(prev_ret(ctx) or 0, 4), "pc": ctx.prev_close,
        "bars": [[hhmm(b), b.open, b.high, b.low, b.close] for b in ctx.bars],
        "zones": [[round(s[0], 2), round(s[1], 2), (s[3] if len(s) > 3 else "20天")] for s in zones],
        "zone": [round(lo, 2), round(hi, 2)], "zsrc": (z[3] if z is not None and len(z) > 3 else "20天"),
        "i_arr": arrival(ctx, e.i_sig, (lo, hi)) if kind == "main" else e.i_sig,
        "i_sig": e.i_sig, "i_e": t["i_e"], "i_x": t["j"],
        "entry": t["entry"], "stop": t["stop"], "exit": t["exit"], "why": t["why"], "ret": round(t["ret"], 5),
        "base": round(T.baseline(ctx, -1) or 0, 5),
        "alt": alt_exits(ctx, e, zones, t["entry"], arrival(ctx, e.i_sig, (lo, hi)) if kind == "main" else e.i_sig),
        "dd": round(ov["dd"], 3) if ov else None, "above": round(ov["above"], 3) if ov else None,
    }


def _lam(piv: list[float], width: float, lo_b: float, hi_b: float) -> float:
    """轉折點如果均勻散在整段價格範圍，寬度 width 的區間裡平均會有幾個（泊松的 λ）。"""
    return len(piv) * width / (hi_b - lo_b) if hi_b > lo_b else float("nan")


def zone_stats(zs: list, days15: list, d: int, bars60_before: list, close: float, band: float = 0.10) -> dict:
    """每個區間的轉折數 n、顯著性 z＝(n−λ)/√λ（λ＝均勻散布時的期望個數；20 天用 15 分 K、長期用 60 分 K 各自算），
    以及在收盤上下 band 內的排名：rank＝同來源依 n 排第幾、zrank＝不分來源依 z 排第幾、nz＝band 內幾個區。
    回傳 {(下緣, 上緣): {...}}。"""
    lam = {}
    past = [b for x in days15[max(0, d - 20):d] for b in x]
    if past:
        piv = [p for _, p, _ in I.series_pivots(past, 2)]
        lam["20天"] = _lam(piv, past[-1].close * 0.017, min(b.low for b in past), max(b.high for b in past))
    if bars60_before:
        ds = ZT.by_day([b for b in bars60_before if 0 <= I.minute_of(b) < I.CONT_END])[-ZT.LONG_DAYS:]
        p60 = [b for x in ds for b in x]
        if len(p60) >= 50:
            piv = [p for _, p, _ in I.series_pivots(p60, 2)]
            w = close * 0.017
            lam["長期"] = _lam(piv, w, min(b.low for b in p60), max(b.high for b in p60) + w / 4)
    lo_b, hi_b = close * (1 - band), close * (1 + band)
    info = {}
    for z in zs:
        a, b, n, src = z[0], z[1], z[2], (z[3] if len(z) > 3 else "20天")
        l_ = lam.get(src)
        zz = (n - l_) / l_ ** 0.5 if l_ and l_ > 0 else None
        info[(a, b)] = {"n": n, "src": src, "z": zz, "in": not (b < lo_b or a > hi_b)}
    inb = [v for v in info.values() if v["in"]]
    for v in info.values():
        same = [x for x in inb if x["src"] == v["src"]]
        v["rank"] = 1 + sum(x["n"] > v["n"] for x in same)
        v["zrank"] = 1 + sum((x["z"] or -1e9) > (v["z"] or -1e9) for x in inb)
        v["nz"] = len(inb)
        v["z"] = round(v["z"], 2) if v["z"] is not None else None
    return info


def tag_table(dailies: dict, shares: dict, top: int = 100, min_lots: int = 5000) -> dict:
    """每天收盤後的兩個標籤（和 nightly 名單同一套）：成交量 ≥ min_lots 張、週轉率（量÷已發行股數）在整個股票池裡前 top 名。
    回傳 {日期: {代號: (週轉率, 名次, 量夠不夠)}}；沒有股數的股票不排。"""
    by: dict = {}
    for s, d in dailies.items():
        sh = shares.get(s)
        if not sh:
            continue
        for b in d:
            by.setdefault(b.time(8).date(), {})[s] = (b.volume / sh, b.volume)
    out = {}
    for day, t in by.items():
        order = sorted(t, key=lambda x: -t[x][0])
        out[day] = {x: (t[x][0], i + 1, t[x][1] >= min_lots * 1000) for i, x in enumerate(order) if i < top}
    return out


def tagged(tab: dict, sym: str, daily: list, day) -> bool:
    """day 的前一個交易日收盤後，sym 兩個標籤都有（週轉率前 100 且量 ≥ 5,000 張）。"""
    prev = [b for b in daily if b.time(8).date() < day]
    if not prev:
        return False
    r = tab.get(prev[-1].time(8).date(), {}).get(sym)
    return bool(r and r[2])


def collect(pool_dir: str, long_dir: str, names: dict, tags: dict | None = None,
            today: set | None = None, second: int = 120) -> list[dict]:
    """tags 有給＝每一天只做「前一天收盤兩個標籤都有」的股票（時點正確，和每晚名單一樣）。
    today＝今天名單上的代號（標出來給頁面篩選）。"""
    pool = load_pool(pool_dir)
    out = []
    for sym, (ctxs, _) in sorted(pool.items()):
        p60 = os.path.join(long_dir, f"{sym}_60m_2y.json")
        b60 = load(p60) if os.path.exists(p60) else []
        zm = I.daily_zones(ctxs)
        days15 = [I.resample_day(x.bars, 15) for x in ctxs]
        nm = names.get(sym, {}).get("name", "")
        daily = load(os.path.join(pool_dir, f"{sym}_1d_1y.json"))
        for d_i, c in enumerate(ctxs):
            if c.day not in zm or not T.quality_ok(daily, c.day):
                continue
            if tags is not None and not tagged(tags, sym, daily, c.day):
                continue
            h = [b for b in daily if b.time(8).date() < c.day][-120:]
            z20 = zm[c.day]["密集"]
            if (prev_ret(c) or 0) >= 0.01:
                before = [b for b in b60 if b.time(8).date() < c.day]
                zl = ZT.long_zones(before, h[-1].close) if before else []
                zs = ZT.merge_zones(z20, zl)
                e = setup_zone(c, zs, -1, last_min=60)
                if e is not None:
                    r = case(sym, nm, c, e, zs, "main", h)
                    if r:
                        zi = zone_stats(zs, days15, d_i, before, h[-1].close)
                        key = next((k for k in zi if abs(k[0] - r["zone"][0]) < 0.01 and abs(k[1] - r["zone"][1]) < 0.01), None)
                        r["zinfo"] = zi.get(key)
                        r["zones"] = [[round(k[0], 2), round(k[1], 2), v["src"], v["n"]] for k, v in zi.items()]
                        out.append(r)
                if second:
                    out += second_cases(sym, nm, c, zs, h, second)
            e = T.setup_gapfail(c, z20)
            if e is not None:
                r = case(sym, nm, c, e, [(a, b, n, "20天") for a, b, n in z20], "G", h)
                if r:
                    out.append(r)
    for r in out:
        r["today"] = bool(today) and any(r["sym"] == t.split(".")[0] for t in today)
    out.sort(key=lambda r: (r["day"], r["sym"]))
    return out


def _first(*es):
    es = [e for e in es if e is not None]
    return min(es, key=lambda e: e.i_sig) if es else None


def second_cases(sym: str, nm: str, c, zs: list, h: list, last_min: int = 120) -> list[dict]:
    """二攻不過的案例：S2＝RH＋RN 哪個先到（手機盯盤用的訊號）、S2M＝區間內 M 頭（參考）、
    S2X＝有「預備」但到 last_min 都沒進場（取消或時間到），附「如果第一次收破就空（Z）」的結果。"""
    import entry_examples as EX
    out = []
    e2 = _first(T.setup_second(c, zs, "RH", last_min), T.setup_second(c, zs, "RN", last_min))
    for kind, e in (("S2", e2), ("S2M", T.setup_second(c, zs, "M", last_min))):
        if e is None:
            continue
        r = case(sym, nm, c, e, zs, kind, h)
        if not r:
            continue
        mode = {"S2H": "RH", "S2N": "RN", "S2M": "M"}[e.setup]
        mk = EX.marks(c, e, None, mode)
        r.update(mk, sub=mode, alt=None)
        r["h1"] = mk.get("h1")
        out.append(r)
    if e2 is None:
        ez = setup_zone(c, zs, -1, last_min=60)   # 對照：現行打法（10:00 前）
        for z in sorted(zs, key=lambda z: z[0]):
            tr = T.second_trace(c, z[0], z[1], last_min)
            if tr is None:
                continue
            tz = T.trade(c, ez) if ez is not None else None
            r = {"kind": "S2X", "sym": sym.replace(".TWO", "").replace(".TW", ""), "name": nm, "day": c.day.isoformat(),
                 "prev": round(prev_ret(c) or 0, 4), "pc": c.prev_close,
                 "bars": [[hhmm(b), b.open, b.high, b.low, b.close] for b in c.bars],
                 "zones": [[round(s_[0], 2), round(s_[1], 2), (s_[3] if len(s_) > 3 else "20天")] for s_ in zs],
                 "zone": [round(z[0], 2), round(z[1], 2)], "zsrc": z[3] if len(z) > 3 else "20天",
                 "i_arr": tr["i_arr"], "i_first": tr["i_first"], "h1": tr["h1"], "low1": tr["low1"],
                 "rh": tr["rh"], "rn": tr["rn"], "end": tr["end"], "why_x": tr.get("why"),
                 "z": {"entry": tz["entry"], "exit": tz["exit"], "why": tz["why"], "ret": round(tz["ret"], 5),
                       "i_e": tz["i_e"], "i_x": tz["j"], "stop": tz["stop"]} if tz else None,
                 "ret": round(tz["ret"], 5) if tz else 0.0, "why": tz["why"] if tz else ""}
            out.append(r)
            break
    return out


def summary(cases: list[dict], kind: str) -> dict:
    xs = [c for c in cases if c["kind"] == kind]
    by: dict = {}
    for c in xs:
        by.setdefault(c["day"], []).append(c["ret"])
    mu, t, n, g = I.cluster_mean_t(by)
    return {"n": n, "days": g, "mean": round(mu, 5), "t": round(t, 2),
            "win": round(sum(c["ret"] > 0 for c in xs) / n, 3) if n else 0,
            "stop": round(sum(c["why"] == "stop" for c in xs) / n, 3) if n else 0,
            "base": round(sum(c["base"] for c in xs) / n, 5) if n else 0}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="產生實戰案例頁")
    ap.add_argument("--pool", default=f"{ROOT}/data/raw/2026-12-17/pit",
                    help="<代號>_1d_1y.json（全部，用來排週轉率）＋要回測的 <代號>_5m_60d.json")
    ap.add_argument("--no-tags", action="store_true", help="不套每天的標籤（舊版：固定股票池）")
    ap.add_argument("--today", default=f"{ROOT}/validation/page/playbook_data.json", help="今天名單（標出來）")
    ap.add_argument("--long", default=f"{ROOT}/data/raw/2026-12-17/long")
    ap.add_argument("--tactics", default=f"{ROOT}/validation/cases/tactics.json", help="zone_tactics 結果（可省）")
    ap.add_argument("--out", default=f"{ROOT}/validation/cases")
    a = ap.parse_args(argv)
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    tags = None
    if not a.no_tags:
        ds = {f[:-len("_1d_1y.json")]: load(os.path.join(a.pool, f)) for f in os.listdir(a.pool) if f.endswith("_1d_1y.json")}
        tags = tag_table(ds, {k: v.get("shares") for k, v in names.items()})
    today = set()
    if os.path.exists(a.today):
        pd_ = json.load(open(a.today, encoding="utf-8"))
        today = {w["ysym"] for w in pd_.get("watch", [])}
        asof = pd_.get("meta", {}).get("asof")
    cases = collect(a.pool, a.long, names, tags, today)
    data = {"cases": cases, "mode": "tags" if tags is not None else "pool",
            "today": sorted(today), "asof": asof if today else None,
            "n_universe": len(ds) if tags is not None else None, "sum": {k: summary(cases, k) for k in ("main", "G", "S2", "S2M")},
            "tactics": json.load(open(a.tactics, encoding="utf-8")) if os.path.exists(a.tactics) else None}
    os.makedirs(a.out, exist_ok=True)
    js = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(a.out, "cases_data.json"), "w", encoding="utf-8") as f:
        f.write(js)
    tpl = open(os.path.join(a.out, "template.html"), encoding="utf-8").read()
    with open(os.path.join(a.out, "index.html"), "w", encoding="utf-8") as f:
        f.write(tpl.replace("__DATA__", js.replace("</", "<\\/")))
    for k, v in data["sum"].items():
        print(k, v)


if __name__ == "__main__":
    main()

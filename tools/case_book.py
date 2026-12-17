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
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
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


def alt_exits(ctx, e, zones, px: float) -> dict:
    """同一筆換別的出場：到下一個（下方）區間上緣停利、走 1 個區間寬先出一半、走 1 個寬以後停損移到進場價。"""
    below = [z[1] for z in zones if z[1] < px]
    tgt = max(below) if below else None
    out = {}
    for k, target, mode in (("zone", tgt, "hold"), ("half", None, "half"), ("be", None, "be")):
        ex, _, _ = run_exit(ctx.bars, e.i_sig + 1, e.side, e.stop, target, mode, width=e.width)
        out[k] = round(net_ret(px, ex, e.side), 5)
    return out


def case(sym: str, name: str, ctx, e, zones, kind: str, hist: list) -> dict | None:
    t = T.trade(ctx, e)
    if t is None:
        return None
    lo, hi = (float(x) for x in e.note.split("區間")[1].split("～")) if "區間" in e.note else (None, None)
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
        "alt": alt_exits(ctx, e, zones, t["entry"]),
        "dd": round(ov["dd"], 3) if ov else None, "above": round(ov["above"], 3) if ov else None,
    }


def collect(pool_dir: str, long_dir: str, names: dict) -> list[dict]:
    pool = load_pool(pool_dir)
    out = []
    for sym, (ctxs, _) in sorted(pool.items()):
        p60 = os.path.join(long_dir, f"{sym}_60m_2y.json")
        b60 = load(p60) if os.path.exists(p60) else []
        zm = I.daily_zones(ctxs)
        nm = names.get(sym, {}).get("name", "")
        daily = load(os.path.join(pool_dir, f"{sym}_1d_1y.json"))
        for c in ctxs:
            if c.day not in zm or not T.quality_ok(daily, c.day):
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
                        out.append(r)
            e = T.setup_gapfail(c, z20)
            if e is not None:
                r = case(sym, nm, c, e, [(a, b, n, "20天") for a, b, n in z20], "G", h)
                if r:
                    out.append(r)
    out.sort(key=lambda r: (r["day"], r["sym"]))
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
    ap.add_argument("--pool", default=f"{ROOT}/data/raw/2026-12-17/xsec")
    ap.add_argument("--long", default=f"{ROOT}/data/raw/2026-12-17/long")
    ap.add_argument("--tactics", default=f"{ROOT}/validation/cases/tactics.json", help="zone_tactics 結果（可省）")
    ap.add_argument("--out", default=f"{ROOT}/validation/cases")
    a = ap.parse_args(argv)
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    cases = collect(a.pool, a.long, names)
    data = {"cases": cases, "sum": {k: summary(cases, k) for k in ("main", "G")},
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

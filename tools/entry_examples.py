"""圖解頁「進場結構」一節的真實案例（validation/page/playbook_data.json 的 entries）。
條件和 §7.13 一樣：前一天兩個標籤、昨漲 ≥1%、昨收 ≥50 元、非套牢、區間＝20 天＋長期、訊號在 10:00 前。
每種結構挑一個案例：
  Z    第一次收回就空，後來被停損、而且同一天二攻（RH／RN）沒出現 → 說明為什麼要等
  M／RH／RN  各挑一個照規則抱到 13:20 的案例（不是挑最賺的：取該結構賺錢案例裡報酬的中位數那筆）
  python3 tools/entry_examples.py            # 寫進 playbook_data.json 並重建 index.html
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import case_book as CB  # noqa: E402
import intraday as I  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402
import zone_playbook as Z  # noqa: E402
from market_data import load  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = f"{ROOT}/validation/page"
LAST = 60
MODES = {"Z": lambda c, zs: Z.setup_zone(c, zs, -1, last_min=LAST),
         "M": lambda c, zs: T.setup_second(c, zs, "M", LAST),
         "RH": lambda c, zs: T.setup_second(c, zs, "RH", LAST),
         "RN": lambda c, zs: T.setup_second(c, zs, "RN", LAST)}


def zone_of(e) -> tuple[float, float]:
    m = re.search(r"區間([\d.]+)～([\d.]+)", e.note)
    return float(m.group(1)), float(m.group(2))


def replay(ctx, i_sig: int, lo: float, hi: float, mode: str) -> dict:
    """照 zone_tactics.setup_second／setup_zone 的狀態機重跑這一個區間，回傳訊號那根當下的狀態（碰進來、第一次收破、一攻高…）。"""
    d, w, st = ctx.bars, hi - lo, None
    for i in range(i_sig + 1):
        b = d[i]
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        if st is None:
            if not (ref < lo <= b.high):
                continue
            st = {"i_arr": i, "hs": [], "i_first": None}
        st["hs"].append((b.high, i))
        if b.close > hi:
            st = None
            continue
        if i == i_sig:
            break
        if st["i_first"] is None:
            if b.close < lo:
                if mode in ("Z", "M"):
                    st = None                    # 照 setup：這次沒成立就重來
                    continue
                st.update(i_first=i, h1=max(h for h, _ in st["hs"]), low1=b.low)
            continue
        if mode == "RH" and b.high >= lo and b.high > st["h1"]:
            st = None
        elif mode == "RN" and b.high >= lo:
            st = None
    return st


def marks(ctx, e, t, mode: str) -> dict:
    """圖上要標的點：碰進來、第一次收破、二攻（或 M 的兩個高點）、訊號、進場、出場。"""
    lo, hi = zone_of(e)
    d = ctx.bars
    st = replay(ctx, e.i_sig, lo, hi, mode)
    ia = st["i_arr"]
    out = {"i_arr": ia, "i_sig": e.i_sig}
    if mode == "Z":
        return out
    hs = st["hs"]
    if mode == "M":
        pk = [i for k, (h, i) in enumerate(hs) if (k == 0 or h >= hs[k - 1][0]) and (k == len(hs) - 1 or h > hs[k + 1][0])]
        top = max(pk, key=lambda i: d[i].high)
        sec = [i for i in pk if i > top]
        out.update(i_p1=top, i_p2=sec[-1] if sec else pk[-1])
        return out
    i1 = st["i_first"]
    if mode == "RN":     # 二攻＝第一根反彈到下緣下方半個寬內、收在第一次收破那根低點以上
        i2 = next(i for i in range(i1 + 1, e.i_sig + 1) if d[i].high >= lo - 0.5 * (hi - lo) and d[i].close >= st["low1"])
    else:                # 二攻＝第一根又碰回下緣以上
        i2 = next(i for i in range(i1 + 1, e.i_sig + 1) if d[i].high >= lo)
    out.update(i_first=i1, h1=st["h1"], low1=st["low1"], i_2=i2)
    return out


def collect(pool_dir: str, long_dir: str) -> dict:
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    ds = {f[:-11]: load(os.path.join(pool_dir, f)) for f in os.listdir(pool_dir) if f.endswith("_1d_1y.json")}
    tags = CB.tag_table(ds, {k: v.get("shares") for k, v in names.items()})
    cand: dict = {k: [] for k in MODES}
    for sym, (ctxs, _) in sorted(Z.load_pool(pool_dir).items()):
        p60 = os.path.join(long_dir, f"{sym}_60m_2y.json")
        b60 = load(p60) if os.path.exists(p60) else []
        zm = I.daily_zones(ctxs)
        daily = ds[sym]
        for c in ctxs:
            if c.day not in zm or (Z.prev_ret(c) or 0) < 0.01 or not T.quality_ok(daily, c.day):
                continue
            if not CB.tagged(tags, sym, daily, c.day):
                continue
            h = [b for b in daily if b.time(8).date() < c.day][-120:]
            before = [b for b in b60 if b.time(8).date() < c.day]
            zs = ZT.merge_zones(zm[c.day]["密集"], ZT.long_zones(before, h[-1].close) if before else [])
            es = {k: f(c, zs) for k, f in MODES.items()}
            ts = {k: (T.trade(c, e) if e is not None else None) for k, e in es.items()}
            for k in MODES:
                if ts[k] is None:
                    continue
                if k == "Z" and not (ts[k]["why"] == "stop" and ts["RH"] is None and ts["RN"] is None):
                    continue
                if k != "Z" and (ts[k]["why"] == "stop" or ts[k]["ret"] <= 0):
                    continue
                cand[k].append((ts[k]["ret"], sym, c, es[k], ts[k], h[-1].close))
    out = {}
    for k, lst in cand.items():
        if not lst:
            continue
        lst.sort(key=lambda x: x[0])
        ret, sym, c, e, t, pc = lst[len(lst) // 2]
        lo, hi = zone_of(e)
        a = max(0, replay(c, e.i_sig, lo, hi, k)["i_arr"] - 6)
        b = min(len(c.bars), t["j"] + 4) if t["why"] == "stop" else len(c.bars)
        mk = {kk: (v - a if kk.startswith("i_") else v) for kk, v in marks(c, e, t, k).items()}
        code = sym.split(".")[0]
        out[k] = {"sym": code, "name": names.get(sym, {}).get("name", ""), "day": c.day.isoformat(),
                  "prev_ret": Z.prev_ret(c), "zone": [lo, hi], "stop": t["stop"], "entry": t["entry"], "exit": t["exit"],
                  "reason": t["why"], "net": t["ret"], "i_entry": t["i_e"] - a, "i_exit": min(t["j"], b - 1) - a,
                  "n_cand": len(lst),
                  "bars": [[CB.hhmm(x), x.open, x.high, x.low, x.close] for x in c.bars[a:b]], **mk}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pool", default=f"{ROOT}/data/raw/2026-12-17/pit")
    ap.add_argument("--long", default=f"{ROOT}/data/raw/2026-12-17/long")
    a = ap.parse_args(argv)
    ex = collect(a.pool, a.long)
    for k, v in ex.items():
        print(k, v["sym"], v["name"], v["day"], v["zone"], v["entry"], v["exit"], v["reason"], f"{v['net']:+.2%}", "候選", v["n_cand"])
    with open(f"{PAGE}/playbook_data.json", encoding="utf-8") as f:
        data = json.load(f)
    data["entries"] = ex
    import nightly
    nightly.build_page(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())

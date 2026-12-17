"""產生「區間反壓空」圖解頁的資料（validation/page/playbook_data.json），頁面本身在 validation/page/index.html。
資料全部來自 data/raw/2026-12-17（Yahoo），範例是 2395 研華，區間用 intraday.daily_zones 自動畫。"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import intraday as I  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tool as ZT  # noqa: E402
from market_data import load  # noqa: E402

D = "data/raw/2026-12-17"
TZ = 8


def tick_zone(lo, hi):
    """顯示用：下緣往下、上緣往上取到合法的檔位，停損＝上緣＋1 檔。"""
    t = I.tick(lo)
    lo_t = round((int(lo / t + 1e-9)) * t, 2)
    hi_t = I.ceil_tick(hi)
    return lo_t, hi_t, round(hi_t + I.tick(hi_t), 2)


def merged(*paths):
    m = {}
    for p in paths:
        for b in load(p):
            m[b.ts] = b
    return [m[k] for k in sorted(m)]


def example(cs, zm, day):
    c = next(x for x in cs if x.day == day)
    zones = zm[day]["密集"]
    e = Z.setup_zone(c, zones, -1)
    lo, hi = [float(x) for x in e.note.replace("區間", "").split("～")]
    i_e = e.i_sig + 1
    ex, i_x, why = Z.run_exit(c.bars, i_e, -1, e.stop, None, "hold")
    ref = [c.prev_close] + [b.close for b in c.bars]
    i_arr = next(i for i in range(e.i_sig + 1) if ref[i] < lo <= c.bars[i].high and
                 all(b.close <= hi for b in c.bars[i:e.i_sig + 1]))
    return {"day": day.isoformat(), "prev": c.prev_close, "prev_ret": Z.prev_ret(c),
            "bars": [[b.time(TZ).strftime("%H:%M"), b.open, b.high, b.low, b.close] for b in c.bars],
            "zone": [round(lo, 1), round(hi, 1)], "i_arr": i_arr, "i_sig": e.i_sig, "i_entry": i_e,
            "entry": c.bars[i_e].open, "stop": e.stop, "i_exit": i_x, "exit": ex, "reason": why,
            "net": Z.net_ret(c.bars[i_e].open, ex, -1)}


def zone_build(cs, day):
    k = next(i for i, x in enumerate(cs) if x.day == day)
    days15 = [I.resample_day(c.bars, 15) for c in cs[k - 20:k]]
    past = [b for x in days15 for b in x]
    z = I.zones_from_bars(past)
    piv = I.series_pivots(past, 2)
    starts, n = [], 0
    for c, x in zip(cs[k - 20:k], days15):
        starts.append([n, c.day.strftime("%m/%d")])
        n += len(x)
    return {"day": day.isoformat(), "closes": [b.close for b in past], "highs": [b.high for b in past],
            "lows": [b.low for b in past], "starts": starts, "pivots": [[i, p, t] for i, p, t in piv],
            "width": past[-1].close * 0.017,
            "dense": [[round(a, 1), round(b, 1), m] for a, b, m in z["密集"]],
            "ctrl": [[round(a, 1), round(b, 1), m] for a, b, m in z["對照"]]}


def tag_rows(rows, path, top=100, min_lots=5000):
    """加中文股名與兩個篩選標籤：成交量 ≥ min_lots 張、週轉率前 top 名（候選池內，見 tools/tw_rank.py）。
    週轉率用排行頁的成交股數；不在排行頁的用 Yahoo K 線當日量。"""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    prof, tab = d["profiles"], d["turnover"]
    rank = {r["symbol"]: r for r in tab}
    cut = tab[min(top, len(tab)) - 1]["turnover"] if tab else None
    for r in rows:
        y = r["ysym"]
        p = prof.get(y) or {}
        r["name"] = p.get("name")
        r["vol5k"] = r["lots"] >= min_lots
        if y in rank:
            r["turn"], r["trank"] = rank[y]["turnover"], rank[y]["rank"]
            r["top100"] = rank[y]["top"]
        elif p.get("shares"):
            r["turn"], r["trank"] = r["lots"] * 1000 / p["shares"], None
            r["top100"] = cut is not None and r["turn"] >= cut
        else:
            r["turn"], r["trank"], r["top100"] = None, None, False
    return cut


def main():
    bs = merged(f"{D}/2395.TW_5m_60d.json", f"{D}/2395.TW_5m_5d_close.json")
    dl = merged(f"{D}/2395.TW_1d_1y.json", f"{D}/2395.TW_1d_5d_close.json")
    cs = I.build_ctxs(bs, dl)
    zm = I.daily_zones(cs)
    out = {"win": example(cs, zm, dt.date(2026, 12, 15)), "loss": example(cs, zm, dt.date(2026, 11, 27)),
           "build": zone_build(cs, dt.date(2026, 12, 15))}
    rows = []
    X, XC = f"{D}/xsec", f"{D}/xsec_close"
    syms = sorted(f[:-len("_5m_60d.json")] for f in os.listdir(X) if f.endswith("_5m_60d.json"))
    for s in syms + ["2395.TW"]:
        if s == "2395.TW":
            b5, d1 = bs, dl
        else:
            b5 = merged(f"{X}/{s}_5m_60d.json", f"{XC}/{s}_5m_5d.json")
            d1 = merged(f"{X}/{s}_1d_1y.json", f"{XC}/{s}_1d_5d.json")
        r = Z.scan_next_day(s, b5, d1)
        if r:
            zs = [z for z in r["zones"] if not z["inside"]][:1]
            ins = [z for z in r["zones"] if z["inside"]][:1]
            zt = tick_zone(zs[0]["lo"], zs[0]["hi"]) if zs else None
            it = tick_zone(ins[0]["lo"], ins[0]["hi"]) if ins else None
            rows.append({"sym": s.split(".")[0], "ysym": s, "close": round(r["close"], 2), "chg": r["chg"], "lots": r["vol_lots"],
                         "zone": [zt[0], zt[1]] if zt else None, "stop": zt[2] if zt else None,
                         "dist": zs[0]["dist"] if zs else None, "inside": [it[0], it[1]] if it else None,
                         # 區間工具（tools/zone_tool.py）：收盤上下 10% 內的密集區，用同一份 5 分 K
                         "tz": [{k: (round(v, 4) if k == "dist" else v) for k, v in z.items()}
                                for z in ZT.build_zones(b5, r["close"])["zones"]]})
    tag_rows(rows, f"{D}/tw_rank/tw_rank.json")
    out["watch"] = sorted(rows, key=lambda r: -r["chg"])
    os.makedirs("validation/page", exist_ok=True)
    with open("validation/page/playbook_data.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print("寫到 validation/page/playbook_data.json：", len(rows), "檔名單")


if __name__ == "__main__":
    main()

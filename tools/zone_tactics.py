"""區間的其他打法：在同一批股票、同一套自動區間上，一次回測幾種「不是衝上壓回空」的進場，
每一種都和「同一檔、同一天、09:05 直接進同方向、抱到收盤」配對比較（訊號到底有沒有比盲做好）。

打法（每個函式回傳當天第一個訊號，Entry 的 i_sig 那根收盤確認、下一根開盤進場）：
  Z   衝上壓回空（現行打法，對照用）：zone_playbook.setup_zone(side=-1)
  ZL  跌到支撐站回多：setup_zone(side=+1)（Z 的鏡像）
  B   跌破支撐續空：從上面碰進區間，收破下緣 → 空；停損＝上緣＋半 tick 進位。
      BL＝鏡像：從下面碰進區間，收過上緣 → 多（突破續多）。
  G   跳空進壓力區失敗：開盤價落在昨收上方的區間裡（或跳過上緣），第一根 5 分 K 收黑且收在上緣以下 → 空；
      停損＝max(第一根最高, 上緣)＋半 tick 進位。
  S   假跌破站回多（spring）：從區間裡面或上面跌破下緣（最低 < 下緣），跌破深度不超過 1 個區間寬，
      6 根以內收回下緣以上 → 多；停損＝跌破以來最低−1 tick。中途收過上緣就取消。
  U   假突破收回空（upthrust）：S 的鏡像，衝過上緣、6 根內收回上緣以下 → 空；停損＝衝上以來最高＋半 tick 進位。

出場一律：停損，否則抱到最後一根收盤（和現行打法一樣）。成本＝當沖來回約 0.435%。
只用 Python 標準函式庫。"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from intraday import DayCtx, ceil_tick, cluster_mean_t, daily_zones, minute_of, tick  # noqa: E402
from zone_playbook import Entry, load_pool, net_ret, prev_ret, run_exit, setup_zone  # noqa: E402
import zone_tool as ZT  # noqa: E402
from market_data import load  # noqa: E402

WAIT = 6          # S／U：跌破（衝上）後幾根內要收回


def _stop_short(x: float) -> float:
    return ceil_tick(x + tick(x) * 0.5)


def setup_break(ctx: DayCtx, zones: list, side: int = -1, last_min: int = 60, first_min: int = 0) -> Entry | None:
    """B 跌破續空（side=−1）／BL 突破續多（side=+1）。"""
    if not zones:
        return None
    d = ctx.bars
    inside: set[int] = set()
    for i, b in enumerate(d):
        if minute_of(b) >= last_min:
            return None
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        for z, zone in enumerate(zones):
            lo, hi = zone[0], zone[1]
            if z not in inside:
                arrived = (ref > hi >= b.low) if side < 0 else (ref < lo <= b.high)
                if not arrived:
                    continue
                inside.add(z)
            if side < 0:
                if b.close > hi:
                    inside.discard(z)             # 撐住彈回去，這次不做
                elif b.close < lo and minute_of(b) >= first_min:
                    return Entry(i, -1, _stop_short(hi), None, "B", hi - lo, f"跌破區間{lo:g}～{hi:g}", hi)
            else:
                if b.close < lo:
                    inside.discard(z)
                elif b.close > hi and minute_of(b) >= first_min:
                    return Entry(i, 1, lo - tick(lo), None, "BL", hi - lo, f"突破區間{lo:g}～{hi:g}", lo)
    return None


def setup_gapfail(ctx: DayCtx, zones: list) -> Entry | None:
    """G 跳空進壓力區（開盤在昨收上方的區間裡或跳過上緣），第一根收黑、收在上緣以下 → 空。"""
    d, pc = ctx.bars, ctx.prev_close
    if not zones or not d or pc is None or len(d) < 2:
        return None
    b = d[0]
    for zone in sorted(zones, key=lambda z: z[0]):
        lo, hi = zone[0], zone[1]
        if pc < lo <= b.open and b.close < b.open and b.close < hi:
            return Entry(0, -1, _stop_short(max(b.high, hi)), None, "G", hi - lo, f"跳空進區間{lo:g}～{hi:g}", hi)
    return None


def setup_false(ctx: DayCtx, zones: list, side: int, last_min: int = 60, wait: int = WAIT) -> Entry | None:
    """S 假跌破站回多（side=+1）／U 假突破收回空（side=−1）。"""
    if not zones:
        return None
    d = ctx.bars
    st: dict[int, tuple[int, float]] = {}       # 區間 → (刺穿那根, 刺穿以來極值)
    for i, b in enumerate(d):
        if minute_of(b) >= last_min:
            return None
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        for z, zone in enumerate(zones):
            lo, hi = zone[0], zone[1]
            w = hi - lo
            if z not in st:
                pierced = (ref >= lo and b.low < lo) if side > 0 else (ref <= hi and b.high > hi)
                if not pierced:
                    continue
                st[z] = (i, b.low if side > 0 else b.high)
            k0, ext = st[z]
            ext = min(ext, b.low) if side > 0 else max(ext, b.high)
            st[z] = (k0, ext)
            too_deep = (lo - ext > w) if side > 0 else (ext - hi > w)
            crossed = (b.close > hi and i > k0) if side > 0 else (b.close < lo and i > k0)
            if too_deep or crossed or i - k0 > wait:
                del st[z]
                continue
            if side > 0 and b.close > lo:
                return Entry(i, 1, ext - tick(ext), None, "S", w, f"假跌破{lo:g}（最低{ext:g}）站回", lo)
            if side < 0 and b.close < hi:
                return Entry(i, -1, _stop_short(ext), None, "U", w, f"假突破{hi:g}（最高{ext:g}）收回", hi)
    return None


def setup_second(ctx: DayCtx, zones: list, mode: str, last_min: int = 60) -> Entry | None:
    """二攻不過再空（停損和 Z 一樣：碰進來以來最高或上緣，取高的＋1 檔；收過上緣就取消、要重新碰進來）。
    mode：
      M    區間內二攻（M 頭）：碰進區間後，在收破下緣之前出現兩個 5 分 K 高點，第二個沒過第一個（含以前最高）；
           然後一根收在下緣以下 → 空。只有一個高點就收破下緣的，這次不做（重新碰進來再算）。
      RH   脫離下緣後二攻、沒過一攻高：第一次收破下緣不做；之後又碰回下緣以上（最高 ≥ 下緣）＝二攻，
           二攻沒過一攻高（碰進來到第一次收破之間的最高），再收回下緣以下 → 空。過了一攻高就取消。
      RZ   同 RH，但二攻只要不收過上緣就算（上限放寬到上緣）。
      RN   脫離下緣後二攻、沒碰回區間：第一次收破下緣後，反彈到下緣下方半個寬以內（最高 ≥ 下緣−0.5 寬）但沒碰到下緣，
           再收破第一次收破那根的低點 → 空。
    """
    if not zones:
        return None
    d = ctx.bars
    st: dict[int, dict] = {}
    for i, b in enumerate(d):
        if minute_of(b) >= last_min:
            return None
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        for z, zone in enumerate(zones):
            lo, hi = zone[0], zone[1]
            w = hi - lo
            s_ = st.get(z)
            if s_ is None:
                if not (ref < lo <= b.high):
                    continue
                s_ = st[z] = {"ph": "in", "ext": b.high, "peaks": [], "hs": [b.high], "h1": None, "low1": None, "att": False}
            else:
                s_["ext"] = max(s_["ext"], b.high)
                s_["hs"].append(b.high)
            if b.close > hi:
                del st[z]
                continue
            stop = ceil_tick(max(s_["ext"], hi) + tick(max(s_["ext"], hi)) * 0.5)
            hs = s_["hs"]
            if s_["ph"] == "in":
                if len(hs) >= 2 and hs[-1] < hs[-2] and (len(hs) == 2 or hs[-2] >= hs[-3]):
                    s_["peaks"].append(hs[-2])          # 前一根是高點（比前後都高）
                if b.close < lo:
                    if mode == "M":
                        pk = s_["peaks"] + ([hs[-1]] if len(hs) >= 2 and hs[-1] > hs[-2] else [])
                        if len(pk) >= 2 and pk[-1] <= max(pk[:-1]):
                            return Entry(i, -1, stop, None, "S2M", w, f"區間{lo:g}～{hi:g}內二攻不過", lo)
                        del st[z]
                        continue
                    s_.update(ph="out", h1=s_["ext"], low1=b.low)
                continue
            # ph == "out"：第一次收破下緣以後
            if mode in ("RH", "RZ"):
                if b.high >= lo:
                    if mode == "RH" and b.high > s_["h1"]:
                        del st[z]
                        continue
                    s_["att"] = True
                if s_["att"] and b.close < lo:            # 二攻那根自己收回下緣以下也算（影線碰進區間）
                    return Entry(i, -1, stop, None, "S2" + mode[1], w, f"區間{lo:g}～{hi:g}脫離後二攻不過", lo)
            elif mode == "RN":
                if b.high >= lo:
                    del st[z]                            # 碰回區間了，不是「沒碰回」
                    continue
                if b.high >= lo - 0.5 * w and b.close >= s_["low1"]:
                    s_["att"] = True
                elif s_["att"] and b.close < s_["low1"]:
                    return Entry(i, -1, stop, None, "S2N", w, f"區間{lo:g}～{hi:g}下緣下二攻不過", lo)
    return None


def second_trace(ctx: DayCtx, lo: float, hi: float, last_min: int = 120) -> dict | None:
    """一個區間當天第一次「預備」（碰進來後第一次收破下緣）之後發生什麼：照 setup_second 的 RH、RN 規則逐根記錄。
    回傳 {i_arr, i_first, h1, low1, rh: (i, 說明) 或 None, rn: …, end: (i, 原因) }；
    end 的原因：'RH'／'RN'＝那根成立（下一根空）、'cancel'＝兩條路都斷了、'time'＝時間到還沒成立。沒有預備回 None。"""
    d, w, st = ctx.bars, hi - lo, None
    for i, b in enumerate(d):
        if minute_of(b) >= last_min:
            return None
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        if st is None:
            if ref < lo <= b.high:
                st = {"i_arr": i, "ext": b.high}
            else:
                continue
        st["ext"] = max(st["ext"], b.high)
        if b.close > hi:
            st = None
            continue
        if b.close < lo:
            st.update(i_first=i, h1=st["ext"], low1=b.low)
            break
    else:
        return None
    if st is None or "i_first" not in st:
        return None
    out = {**st, "rh": None, "rn": None, "end": None}
    rh_alive, rn_alive, rh_att, rn_att = True, True, None, None
    for i in range(st["i_first"] + 1, len(d)):
        b = d[i]
        if minute_of(b) >= last_min:
            out["end"] = (i, "time")
            return out
        if b.close > hi:
            out["end"] = (i, "cancel")
            out["why"] = f"收在上緣 {round(hi, 2):g} 以上（收 {round(b.close, 2):g}），整個重來"
            return out
        if rh_alive and b.high >= lo:
            if b.high > st["h1"]:
                rh_alive = False
                out["rh"] = (i, f"反彈最高 {round(b.high, 2):g} 超過一攻高 {round(st['h1'], 2):g}，RH 取消")
            elif rh_att is None:
                rh_att = i
        if rn_alive:
            if b.high >= lo:
                rn_alive = False
                out["rn"] = (i, f"反彈碰到下緣 {round(lo, 2):g}（最高 {round(b.high, 2):g}），RN 不算（改看 RH）")
            elif b.high >= lo - 0.5 * w and b.close >= st["low1"] and rn_att is None:
                rn_att = i
            elif rn_att is not None and b.close < st["low1"]:
                out.update(end=(i, "RN"), i_2=rn_att)
                return out
        if rh_alive and rh_att is not None and b.close < lo:
            out.update(end=(i, "RH"), i_2=rh_att)
            return out
        if not rh_alive and not rn_alive:
            out["end"] = (i, "cancel")
            out["why"] = "RH、RN 兩條路都斷了"
            return out
    out["end"] = (len(d) - 1, "time")
    return out


# ---------------------------------------------------------------- 回測

TACTICS = {
    # 名稱: (方向, 函式(ctx, zones, last_min))
    "Z 衝上壓回空": (-1, lambda c, z, lm: setup_zone(c, z, -1, last_min=lm)),
    "ZL 跌到支撐站回多": (1, lambda c, z, lm: setup_zone(c, z, 1, last_min=lm)),
    "B 跌破支撐續空": (-1, lambda c, z, lm: setup_break(c, z, -1, last_min=lm)),
    "BL 突破壓力續多": (1, lambda c, z, lm: setup_break(c, z, 1, last_min=lm)),
    "G 跳空進壓力區失敗空": (-1, lambda c, z, lm: setup_gapfail(c, z)),
    "S 假跌破站回多": (1, lambda c, z, lm: setup_false(c, z, 1, last_min=lm)),
    "U 假突破收回空": (-1, lambda c, z, lm: setup_false(c, z, -1, last_min=lm)),
}

DAY_FILTERS = {
    "不限": lambda r: True,
    "昨漲≥1%": lambda r: r is not None and r >= 0.01,
    "昨跌≥1%": lambda r: r is not None and r <= -0.01,
}


def trade(ctx: DayCtx, e: Entry) -> dict | None:
    """照訊號進出，回傳這筆的明細；進場價已經在停損外面（跳過停損）就不算。"""
    i_e = e.i_sig + 1
    if i_e >= len(ctx.bars):
        return None
    px = ctx.bars[i_e].open
    if e.stop is not None and (px - e.stop) * e.side <= 0:
        return None
    ex, j, why = run_exit(ctx.bars, i_e, e.side, e.stop, None, "hold")
    return {"day": ctx.day, "i_sig": e.i_sig, "i_e": i_e, "j": j, "entry": px, "exit": ex, "why": why,
            "stop": e.stop, "side": e.side, "note": e.note, "ret": net_ret(px, ex, e.side)}


def baseline(ctx: DayCtx, side: int) -> float | None:
    """同一檔同一天，09:05（第二根）開盤直接進同方向、抱到收盤、不設停損。"""
    if len(ctx.bars) < 3:
        return None
    return net_ret(ctx.bars[1].open, ctx.bars[-1].close, side)


def quality_ok(daily: list, day) -> bool:
    """現行名單的條件：前一天收盤 ≥50 元、非嚴重套牢（用這天以前的 120 根日 K；ctx.hist 只留 60 根，不能拿來算）。"""
    h = [b for b in daily if b.time(8).date() < day][-120:]
    return bool(h) and h[-1].close >= 50 and not ZT.trapped(ZT.overhead(h))


def load_daily(pool_dir: str, syms) -> dict:
    return {s: load(os.path.join(pool_dir, f"{s}_1d_1y.json")) for s in syms}


def study(pool: dict, last_min: int = 60, dailies: dict | None = None) -> list[dict]:
    """每個打法 × 昨日漲跌濾網：筆數、淨報酬、t、勝率、停損率、同股同日 09:05 盲做的配對差。
    dailies（{代號: 1 年日 K}）有給＝只算收盤≥50 元且非嚴重套牢（現行名單的條件）。"""
    acc: dict = {}
    for sym, (ctxs, _) in pool.items():
        zm = daily_zones(ctxs)
        for c in ctxs:
            if c.day not in zm:
                continue
            if dailies is not None and not quality_ok(dailies[sym], c.day):
                continue
            zs = zm[c.day]["密集"]
            pr = prev_ret(c)
            for name, (side, fn) in TACTICS.items():
                e = fn(c, zs, last_min)
                if e is None:
                    continue
                t = trade(c, e)
                if t is None:
                    continue
                base = baseline(c, side)
                for fname, ok in DAY_FILTERS.items():
                    if ok(pr):
                        acc.setdefault((name, fname), []).append((t, base))
    rows = []
    for (name, fname), xs in acc.items():
        by: dict = {}
        diff: dict = {}
        for t, base in xs:
            by.setdefault(t["day"], []).append(t["ret"])
            if base is not None:
                diff.setdefault(t["day"], []).append(t["ret"] - base)
        mu, tv, n, g = cluster_mean_t(by)
        dmu, dt_, _, _ = cluster_mean_t(diff)
        flat = [t for t, _ in xs]
        rows.append({"tactic": name, "filter": fname, "n": n, "days": g, "mean": mu, "t": tv,
                     "win": sum(t["ret"] > 0 for t in flat) / n, "stop": sum(t["why"] == "stop" for t in flat) / n,
                     "worst": min(t["ret"] for t in flat), "diff": dmu, "diff_t": dt_})
    order = list(TACTICS)
    forder = list(DAY_FILTERS)
    rows.sort(key=lambda r: (order.index(r["tactic"]), forder.index(r["filter"])))
    return rows


def fmt_rows(rows: list[dict], min_n: int = 1) -> str:
    out = ["| 打法 | 昨日 | 筆數 | 天數 | 每筆淨 | t | 勝率 | 停損率 | 最差 | 比 09:05 盲做 | 配對 t |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["n"] < min_n:
            continue
        out.append(f"| {r['tactic']} | {r['filter']} | {r['n']} | {r['days']} | {r['mean']:+.2%} | {r['t']:+.1f} | "
                   f"{r['win']:.0%} | {r['stop']:.0%} | {r['worst']:+.1%} | {r['diff']:+.2%} | {r['diff_t']:+.1f} |")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="區間的其他打法：一起回測、和 09:05 盲做配對比較")
    ap.add_argument("--pool", required=True, help="<代號>_5m_60d.json 配 <代號>_1d_1y.json 的資料夾")
    ap.add_argument("--last-min", type=int, default=60, help="開盤後幾分鐘以前的訊號才做（預設 60＝09:00～10:00）")
    ap.add_argument("--quality", action="store_true", help="只算收盤≥50 元且非嚴重套牢")
    ap.add_argument("--json", help="另外把結果寫成 JSON（給 case_book.py 的實戰案例頁）")
    a = ap.parse_args(argv)
    pool = load_pool(a.pool)
    rows = study(pool, a.last_min, load_daily(a.pool, pool) if a.quality else None)
    print(fmt_rows(rows))
    if a.json:
        import json
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump([{k: (round(v, 5) if isinstance(v, float) else v) for k, v in r.items()} for r in rows],
                      f, ensure_ascii=False, indent=0)


if __name__ == "__main__":
    main()

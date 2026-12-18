"""§7.15：用 1 分 K 重新定義「攻」和「破」，搭配盤前畫好的區間，找期望最顯著的空單打法。

條件：前一天兩個標籤（量 ≥5,000 張、週轉率前 100）、昨漲 ≥1%；--full 再加昨收 ≥50 元、非套牢（現行名單）。
區間＝20 天＋長期（和 5 分 K 版一樣，開盤前畫好）。訊號 09:00～11:00，下一根 1 分 K 開盤空，抱到 13:25 前最後一根收盤。
所有打法都在同一批股票日上比，另附 5 分 K 的 Z、二攻，以及 09:05 開盤直接空（不看訊號）的盲做對照。

1 分 K 的「攻」與「破」：
  攻（碰進）：前一根收在下緣以下，這根最高碰到下緣（和 5 分 K 一樣）。
  破：
    Z1      1 分 K 收在下緣以下（5 分 K 的 Z 直接換 1 分 K）
    Z1×2    連 2 根 1 分 K 收在下緣以下
    Z1−¼    1 分 K 收在「下緣−¼ 個區間寬」以下
  二攻：
    RH1／RN1  5 分 K 的 RH／RN 規則直接用在 1 分 K（setup_second 不限 K 棒週期）
  結構轉折（1 分 K 的道氏結構；轉折用收盤確認：收盤反向走超過門檻才算，轉折價記那一段的最高／最低價）：
    碰進後確認一個轉折高 H1（≥下緣，攻擊高點）→ 確認轉折低 L1 → 確認轉折高 H2 ≤ H1（二攻沒過）
    → 1 分 K 收破 L1 → 空。H2 > H1 就把 H2 當新的 H1 重來；收在上緣以上整個重來。門檻＝¼ 或 ½ 個區間寬。
停損：
  區間停損  碰進來以來最高（至少上緣）＋1 檔（現行）
  二攻高停損  二攻那一段的最高（RH1／RN1：第一次收破之後到訊號；結構：H2 之後到訊號，至少 H2）＋1 檔

  python3 tools/m1_rules_study.py            # 標籤＋昨漲 ≥1%
  python3 tools/m1_rules_study.py --full     # 再加 50 元以上、非套牢（現行名單）
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import case_book as CB  # noqa: E402
import entry_examples as EX  # noqa: E402
import intraday as I  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402
import zone_playbook as Z  # noqa: E402
from intraday import DayCtx, ceil_tick, minute_of, tick  # noqa: E402
from market_data import load  # noqa: E402
from tick_entry import day_m1  # noqa: E402
from zone_playbook import Entry  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAST = 120


def _stop(x: float) -> float:
    return ceil_tick(x + tick(x) * 0.5)


def setup_break(ctx: DayCtx, zones: list, need: int = 1, margin: float = 0.0, last_min: int = LAST) -> Entry | None:
    """攻（從下面碰進）之後，連 need 根收在「下緣−margin×寬」以下 → 空；收上上緣重來。停損＝區間停損。"""
    d, st = ctx.bars, {}
    for i, b in enumerate(d):
        if minute_of(b) >= last_min:
            return None
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        for z, zone in enumerate(zones):
            lo, hi = zone[0], zone[1]
            s = st.get(z)
            if s is None:
                if not (ref < lo <= b.high):
                    continue
                s = st[z] = {"ext": b.high, "cnt": 0}
            s["ext"] = max(s["ext"], b.high)
            if b.close > hi:
                del st[z]
                continue
            s["cnt"] = s["cnt"] + 1 if b.close < lo - margin * (hi - lo) else 0
            if s["cnt"] >= need:
                return Entry(i, -1, _stop(max(s["ext"], hi)), None, "Z1", hi - lo, f"區間{lo:g}～{hi:g}", lo)
    return None


def setup_structure(ctx: DayCtx, zones: list, thr_w: float = 0.25, last_min: int = LAST,
                    h2_stop: bool = False) -> Entry | None:
    """1 分 K 結構轉折：碰進後 H1（≥下緣）→ L1 → H2 ≤ H1 → 收破 L1 → 空（見檔頭）。
    轉折用收盤確認（收盤從這一段的最高收盤回落 thr_w×區間寬＝確認轉折高；反之確認轉折低），
    轉折的價位記這一段的最高價／最低價。只用當下那根收盤以前的資料。"""
    d, st = ctx.bars, {}
    for i, b in enumerate(d):
        if minute_of(b) >= last_min:
            return None
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        for z, zone in enumerate(zones):
            lo, hi = zone[0], zone[1]
            thr = thr_w * (hi - lo)
            s = st.get(z)
            if s is None:
                if not (ref < lo <= b.high):
                    continue
                s = st[z] = {"ext": b.high, "mode": "up", "cx": b.close, "px": b.high, "H1": None, "L1": None,
                             "H2": None, "h2x": None}
            else:
                s["ext"] = max(s["ext"], b.high)
            if b.close > hi:
                del st[z]
                continue
            if s["H2"] is not None:
                s["h2x"] = max(s["h2x"], b.high)
                if b.high > s["H1"]:                  # 二攻其實過了一攻高：當成新的攻擊重來
                    s.update(mode="up", cx=b.close, px=b.high, H1=None, L1=None, H2=None, h2x=None)
                    continue
                if b.close < s["L1"]:
                    stop = _stop(s["h2x"]) if h2_stop else _stop(max(s["ext"], hi))
                    return Entry(i, -1, stop, None, "ST", hi - lo, f"區間{lo:g}～{hi:g}結構", lo)
                continue
            if s["mode"] == "up":
                s["cx"], s["px"] = max(s["cx"], b.close), max(s["px"], b.high)
                if b.close <= s["cx"] - thr:          # 轉折高確認
                    h = s["px"]
                    if s["H1"] is None or s["L1"] is None or h > s["H1"]:
                        if h >= lo:
                            s.update(H1=h, L1=None)
                    else:
                        s.update(H2=h, h2x=max(h, b.high))
                    s.update(mode="down", cx=b.close, px=b.low)
            else:
                s["cx"], s["px"] = min(s["cx"], b.close), min(s["px"], b.low)
                if b.close >= s["cx"] + thr:          # 轉折低確認
                    if s["H1"] is not None:
                        s["L1"] = s["px"]
                    s.update(mode="up", cx=b.close, px=b.high)
    return None


def second_h2_stop(ctx: DayCtx, e: Entry, mode: str) -> Entry:
    """RH1／RN1 的停損改成「第一次收破之後到訊號那根的最高」＋1 檔。"""
    mk = EX.marks(ctx, e, None, mode)
    h2 = max(b.high for b in ctx.bars[mk["i_first"] + 1:e.i_sig + 1])
    return replace(e, stop=_stop(h2))


def _first(*es):
    es = [e for e in es if e is not None]
    return min(es, key=lambda e: e.i_sig) if es else None


def _second_h2(c, zs):
    out = []
    for mode in ("RH", "RN"):
        e = T.setup_second(c, zs, mode, LAST)
        out.append(second_h2_stop(c, e, mode) if e is not None else None)
    return out


VARIANTS: dict = {
    "Z1 收破下緣": lambda c, zs: setup_break(c, zs),
    "Z1×2 連 2 根收破": lambda c, zs: setup_break(c, zs, need=2),
    "Z1−¼ 收破下緣−¼寬": lambda c, zs: setup_break(c, zs, margin=0.25),
    "RH1 區間停損": lambda c, zs: T.setup_second(c, zs, "RH", LAST),
    "RH1 二攻高停損": lambda c, zs: _second_h2(c, zs)[0],
    "RN1 區間停損": lambda c, zs: T.setup_second(c, zs, "RN", LAST),
    "RN1 二攻高停損": lambda c, zs: _second_h2(c, zs)[1],
    "RH1＋RN1 區間停損": lambda c, zs: _first(T.setup_second(c, zs, "RH", LAST), T.setup_second(c, zs, "RN", LAST)),
    "RH1＋RN1 二攻高停損": lambda c, zs: _first(*_second_h2(c, zs)),
    "結構¼寬 區間停損": lambda c, zs: setup_structure(c, zs, 0.25),
    "結構¼寬 H2停損": lambda c, zs: setup_structure(c, zs, 0.25, h2_stop=True),
    "結構½寬 區間停損": lambda c, zs: setup_structure(c, zs, 0.5),
    "結構½寬 H2停損": lambda c, zs: setup_structure(c, zs, 0.5, h2_stop=True),
}
BASE5: dict = {
    "（5 分 K）Z 第一次收回": lambda c, zs: Z.setup_zone(c, zs, -1, last_min=LAST),
    "（5 分 K）二攻 RH＋RN": lambda c, zs: _first(T.setup_second(c, zs, "RH", LAST), T.setup_second(c, zs, "RN", LAST)),
}


def run(pool_dir: str, long_dir: str, m1_dir: str, full: bool) -> tuple[dict, list]:
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    ds = {f[:-11]: load(os.path.join(pool_dir, f)) for f in os.listdir(pool_dir) if f.endswith("_1d_1y.json")}
    tags = CB.tag_table(ds, {k: v.get("shares") for k, v in names.items()})
    res: dict = {}
    sds: list = []
    for sym, (ctxs, _) in sorted(Z.load_pool(pool_dir).items()):
        paths = sorted(glob.glob(os.path.join(m1_dir, f"{sym}_1m_*.json")))
        if not paths:
            continue
        m1d = day_m1(paths)
        p60 = os.path.join(long_dir, f"{sym}_60m_2y.json")
        b60 = load(p60) if os.path.exists(p60) else []
        zm = I.daily_zones(ctxs)
        daily = ds[sym]
        for c in ctxs:
            m1 = m1d.get(c.day)
            if c.day not in zm or not m1 or len(m1) < 200 or (Z.prev_ret(c) or 0) < 0.01:
                continue
            if not CB.tagged(tags, sym, daily, c.day) or (full and not T.quality_ok(daily, c.day)):
                continue
            h = [b for b in daily if b.time(8).date() < c.day][-120:]
            before = [b for b in b60 if b.time(8).date() < c.day]
            zs = ZT.merge_zones(zm[c.day]["密集"], ZT.long_zones(before, h[-1].close) if before else [])
            c1 = DayCtx(c.day, m1, c.prev_close)
            blind = T.net_ret(m1[5].open, m1[-1].close, -1) if len(m1) > 6 else None   # 09:05 開盤空、抱到收盤、不設停損
            sds.append((sym, c.day, blind))
            for name, fn in list(VARIANTS.items()) + list(BASE5.items()):
                cc = c if name in BASE5 else c1
                e = fn(cc, zs)
                t = T.trade(cc, e) if e is not None else None
                if t is not None:
                    res.setdefault(name, []).append((c.day, t["ret"], t["why"] == "stop", blind, sym))
    return res, sds


def report(res: dict, sds: list) -> str:
    days = sorted({d for _, d, _ in sds})
    mid = days[len(days) // 2]
    n_sd = len(sds)
    out = [f"股票日 {n_sd}（{days[0]}～{days[-1]}，{len(days)} 天）；前半＝{days[0]}～{days[len(days) // 2 - 1]}，後半＝{mid}～{days[-1]}",
           "| 打法 | 筆數 | 天數 | 每筆淨 | 分群 t | 勝率 | 被停損 | 每股票日 | 比盲做 | 配對 t | 前半每筆 | 後半每筆 |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    bl = {}
    for _, d, b in sds:
        if b is not None:
            bl.setdefault(d, []).append(b)
    mu, t, n, g = I.cluster_mean_t(bl)
    out.append(f"| 09:05 開盤直接空（不看訊號、不停損） | {n} | {g} | {mu:+.2%} | {t:.1f} | "
               f"{sum(x > 0 for v in bl.values() for x in v) / n:.0%} | — | {mu * n / n_sd:+.2%} | — | — | — | — |")
    for name in list(BASE5) + list(VARIANTS):
        rs = res.get(name, [])
        if not rs:
            continue
        by, df = {}, {}
        for d, r, s, b, _ in rs:
            by.setdefault(d, []).append(r)
            if b is not None:
                df.setdefault(d, []).append(r - b)
        mu, t, n, g = I.cluster_mean_t(by)
        dm, dt_, _, _ = I.cluster_mean_t(df)
        h1 = [r for d, r, *_ in rs if d < mid]
        h2 = [r for d, r, *_ in rs if d >= mid]
        out.append(f"| {name} | {n} | {g} | {mu:+.2%} | {t:.1f} | {sum(r > 0 for _, r, *_ in rs) / n:.0%} | "
                   f"{sum(s for _, _, s, *_ in rs) / n:.0%} | {sum(r for _, r, *_ in rs) / n_sd:+.2%} | {dm:+.2%} | {dt_:.1f} | "
                   f"{(sum(h1) / len(h1)) if h1 else 0:+.2%}（{len(h1)}） | {(sum(h2) / len(h2)) if h2 else 0:+.2%}（{len(h2)}） |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pool", default=f"{ROOT}/data/raw/nightly", help="227 檔的 1d_1y＋5m_60d（nightly 下載）")
    ap.add_argument("--long", default=f"{ROOT}/data/raw/2026-12-17/long")
    ap.add_argument("--m1", default=f"{ROOT}/data/raw/2026-12-17/m1")
    ap.add_argument("--full", action="store_true", help="再加 50 元以上、非套牢（現行名單）")
    a = ap.parse_args(argv)
    print(report(*run(a.pool, a.long, a.m1, a.full)))


if __name__ == "__main__":
    main()

"""日內均價線（VWAP）的一攻／二攻／三攻做空，和「區間與均價重疊」時的一攻／二攻（使用者 12/21）。

均價線＝當天累計（典型價×量）÷ 累計量（intraday.vwap；看盤軟體用成交價算，會有一點差）。
判斷「碰到」用前一根收盤時的均價（盤中當下看得到的值），判斷「收回均價下」用這根收盤後的均價。

空單規則＝把均價線當成一條沒有寬度的區間，照 zone_tactics.setup_second 的 RH 改寫：
  到了：前一根收在均價下、這根最高 ≥ 均價。之後收在均價上＝穿過去，取消（要重新從下面碰上來）。
  一攻：到了以後第一次收回均價下 → 下一根開盤空。
  二攻：一攻完成不做；之後又碰到均價（最高 ≥ 均價）、沒過前面的最高，再收回均價下 → 空。過了前高就取消。
  三攻：同上再一次（第三次碰到、沒過前兩次的最高、收回均價下）。
  停損＝max(到了以來最高, 均價)＋1 檔（和區間的二攻一樣，盤中碰到就出）；沒停損就 13:20 那根收盤出場。
  訊號只看 11:00 以前。
重疊：
  4／5（均價訊號＋在區間裡）：均價的一攻／二攻成立那根，均價在某個密集區的上下緣之間。
  4b／5b（區間訊號＋均價在區間裡）：區間的一攻（Z 第一次收回）／二攻（RH＋RN）成立那根，均價在那個區間的上下緣之間。
選股：每天照當時的全市場名單（market_universe.py 的 pit_lists.csv），加上 ≥50 元、非套牢（和 sj_backtest 一樣）。

用法：python tools/vwap_study.py --universe data/universe/pit_lists.csv --out <報告>
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tool as ZT  # noqa: E402
from daily_zone_study import DESIGN_START, _half, features  # noqa: E402
from market_data import load  # noqa: E402

ROOT = B.ROOT
LAST_MIN = 120
RULES = (("v1", "1. 均價一攻"), ("v2", "2. 均價二攻"), ("v3", "3. 均價三攻"),
         ("o1", "4. 均價一攻＋在區間裡"), ("o2", "5. 均價二攻＋在區間裡"),
         ("z1", "4b. 區間一攻＋均價在區間裡"), ("z2", "5b. 區間二攻＋均價在區間裡"),
         ("Z", "對照：區間一攻（Z，全部）"), ("second", "對照：區間二攻（RH＋RN，現行）"), ("blind", "對照：09:05 盲空"))


def vwap_attacks(bars: list, n_max: int = 3, last_min: int = LAST_MIN) -> dict:
    """回傳 {n: (訊號那根 index, 停損, 那根的均價)}，n＝1、2、3（第 n 攻不過）；每一種只取當天第一個。"""
    v = I.vwap(bars)
    out: dict = {}
    st = None
    for i in range(1, len(bars)):
        b = bars[i]
        if I.minute_of(b) >= last_min or len(out) == n_max:
            break
        vp = v[i - 1]
        if st is None:
            if not (bars[i - 1].close < vp <= b.high):
                continue
            st = {"k": 0, "ext": b.high, "hmax": b.high, "att": True}
        else:
            st["ext"] = max(st["ext"], b.high)
            if b.high >= vp and not st["att"]:
                if b.high > st["hmax"]:                  # 過了前面的最高：取消
                    st = None
                    continue
                st["att"] = True
        if b.close > v[i]:                               # 收在均價上：穿過去，取消
            st = None
            continue
        if st["att"] and b.close < v[i]:
            st["k"] += 1
            st["att"] = False
            st["hmax"] = st["ext"]
            k = st["k"]
            if k <= n_max and k not in out:
                ref = max(st["ext"], vp)
                out[k] = (i, I.ceil_tick(ref + I.tick(ref) * 0.5), v[i])
    return out


def _trade(bars: list, i_sig: int, stop: float | None) -> float | None:
    i_e = i_sig + 1
    if i_e >= len(bars):
        return None
    px = bars[i_e].open
    if stop is not None and px >= stop:
        return None
    ex, _ = B.tp_exit(bars, i_e, stop, None)
    return Z.net_ret(px, ex, -1)


def _inside(x: float, zs: list) -> bool:
    return any(z[0] <= x <= z[1] for z in zs)


def day_rules(c, zs) -> dict:
    d = c.bars
    out = {}
    va = vwap_attacks(d)
    for k in (1, 2, 3):
        if k in va:
            r = _trade(d, va[k][0], va[k][1])
            if r is not None:
                out[f"v{k}"] = r
                if k <= 2 and _inside(va[k][2], zs):
                    out[f"o{k}"] = r
    v = I.vwap(d)
    for key, zk, e in (("Z", "z1", Z.setup_zone(c, zs, -1, LAST_MIN)), ("second", "z2", B.second_entry(c, zs))):
        if e is None:
            continue
        r = _trade(d, e.i_sig, e.stop)
        if r is None:
            continue
        out[key] = r
        lo = e.level if e.level is not None else None
        if lo is not None and lo <= v[e.i_sig] <= lo + e.width:
            out[zk] = r
    out["blind"] = Z.net_ret(d[1].open, d[-1].close, -1) if len(d) > 1 else None
    if out["blind"] is None:
        del out["blind"]
    return out


def collect(sj_dir: str, daily_dir: str, end: dt.date, universe: set, fn=None) -> list[dict]:
    """fn(c, zs) → {規則: 淨報酬}；不給＝day_rules（均價線）。"""
    fn = fn or day_rules
    files = sorted(f for f in os.listdir(sj_dir) if f.endswith("_5m_sj.json"))
    rows = []
    for n, f in enumerate(files, 1):
        sym = f[:-len("_5m_sj.json")]
        p = os.path.join(daily_dir, f"{sym}_1d_5y.json")
        if not os.path.exists(p):
            continue
        print(f"[{n}/{len(files)}] {sym}", file=sys.stderr, flush=True)
        bars5 = [b for b in load(os.path.join(sj_dir, f)) if b.time(8).date() <= end]
        if not bars5:
            continue
        daily, _ = B.fix_daily([b for b in load(p) if b.time(8).date() <= end], B.raw_daily(bars5))
        ctxs = I.build_ctxs(bars5, daily, None, min_last=I.CONT_END - 10)
        zm = I.daily_zones(ctxs)
        days60 = [I.resample_day(d, 60) for d in ZT.by_day(bars5)]
        dates60 = [d[0].time(8).date() for d in days60]
        didx = {b.time(8).date(): i for i, b in enumerate(daily)}
        for c in ctxs:
            i = didx.get(c.day)
            if c.day not in zm or i is None or i < 121 or (daily[i - 1].time(8).date(), sym) not in universe:
                continue
            h = daily[i - 120:i]
            if not (h[-1].close >= 50 and not ZT.trapped(ZT.overhead(h))):
                continue
            j = sum(1 for x in dates60 if x < c.day)
            pc = daily[i - 1].close
            zs = ZT.merge_zones(zm[c.day]["密集"], ZT.long_zones([b for d in days60[max(0, j - ZT.LONG_DAYS):j] for b in d], pc))
            row = {"day": c.day, "sym": sym, "prev": pc / daily[i - 2].close - 1}
            row.update(features(daily, i))
            row["r"] = fn(c, zs)
            rows.append(row)
    return rows


def _stats(rs: list, k: str) -> list[str]:
    by: dict = {}
    for r in rs:
        if k in r["r"]:
            by.setdefault(r["day"], []).append(r["r"][k])
    n = sum(len(v) for v in by.values())
    if n < 10:
        return [f"—（{n}）"] + ["—"] * 6
    mu, t, n, _ = I.cluster_mean_t(by)
    early = {d: v for d, v in by.items() if d < DESIGN_START}
    eo = I.cluster_mean_t(early) if sum(len(v) for v in early.values()) >= 10 else None
    allv = [x for v in by.values() for x in v]
    cum = peak = mdd = 0.0
    for d in sorted({r["day"] for r in rs}):
        cum += sum(by[d]) / len(by[d]) if d in by else 0.0
        peak = max(peak, cum)
        mdd = min(mdd, cum - peak)
    return [str(n), f"{mu:+.2%}（{t:.1f}）", f"{eo[0]:+.2%}（{eo[1]:.1f}）" if eo else "—",
            f"{sum(x > 0 for x in allv) / n:.0%}", f"{min(allv):.1%}", f"{cum:+.1%}", f"{mdd:.1%}"]


def report(rows: list, uni_path: str) -> str:
    days = sorted({r["day"] for r in rows})
    sel = [("全部（名單＋≥50 元＋非套牢）", rows), ("昨漲 ≥3%", [r for r in rows if r["prev"] >= 0.03]),
           ("昨漲 ≥3%＋昨天收最高", [r for r in rows if r["prev"] >= 0.03 and r["clv"] >= 0.95]),
           ("昨漲 ≥9.5%（漲停）", [r for r in rows if r["prev"] >= 0.095])]
    o = ["#### 日內均價線的一攻／二攻／三攻做空（使用者 12/21）", "",
         f"期間 {days[0]}～{days[-1]}（{len(days)} 天），{len({r['sym'] for r in rows})} 檔；選股＝當時的全市場名單 A（{uni_path}）＋≥50 元＋非套牢。"
         "成本 0.435%；停損＝到了以來最高或均價取高＋1 檔；沒停損就 13:20 那根收盤出場；訊號只看 11:00 以前。"
         "均價＝典型價×量累計（看盤軟體用成交價，會有一點差）。規則見 tools/vwap_study.py 開頭。", ""]
    for nm, rs in sel:
        o += [f"**{nm}**（{len(rs)} 個股票日）", "",
              "| 規則 | 筆數 | 每筆淨（t） | 樣本外（2026-09-20 以前） | 勝率 | 最差一筆 | 累積 | 最大回落 |",
              "|---|---|---|---|---|---|---|---|"]
        for k, lab in RULES:
            o.append(f"| {lab} | " + " | ".join(_stats(rs, k)) + " |")
        o.append("")
    for nm, rs in (sel[3], sel[1]):
        halves = sorted({_half(r["day"]) for r in rs}, key=lambda x: (x[:4], x[4] != "上"))
        o += [f"**{nm}：每半年（每筆淨（t），筆數）**", "", "| 規則 | " + " | ".join(halves) + " |", "|---|" + "---|" * len(halves)]
        for k, lab in RULES:
            cells = []
            for h in halves:
                s = _stats([r for r in rs if _half(r["day"]) == h], k)
                cells.append(f"{s[1]}，{s[0]}" if s[1] != "—" else s[0])
            o.append(f"| {lab} | " + " | ".join(cells) + " |")
        o.append("")
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sj", default=f"{ROOT}/data/raw/sj5m")
    ap.add_argument("--daily", default=f"{ROOT}/data/raw/daily5y")
    ap.add_argument("--universe", default=f"{ROOT}/data/universe/pit_lists.csv")
    ap.add_argument("--universe-key", default="A", choices=["A", "B"])
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:                                       # noqa: BLE001
        pass
    rows = collect(a.sj, a.daily, dt.date.fromisoformat(a.end), B.load_universe(a.universe, a.universe_key))
    txt = report(rows, a.universe)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(txt + "\n")
        print(f"寫好了：{a.out}", file=sys.stderr)
    else:
        print(txt)


if __name__ == "__main__":
    main()

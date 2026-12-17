"""「訊號出來後再看盤找更好的價位」：用 1 分 K 模擬中等程度的主觀進場（沒有 tick 資料，1 分 K 是最細的）。

訊號＝zone_playbook 的區間反壓空（昨天漲 ≥1%、09:00～10:00 的 5 分 K 碰進區間後收回下緣以下），停損不變，抱到 13:25 前最後一根。
同一個訊號，比較幾種進場：
  B0   訊號那根 5 分 K 收完，下一分鐘開盤直接空（＝原本的回測）。另算「市價多滑 1 檔」B0s。
  L    掛限價空在下緣（lo）往下 1 檔，等 wait 分鐘；1 分 K 最高 ≥ 掛價＋1 檔才算成交（排隊保守一點）。沒成交就不做。
  T    二攻反轉（中庸版）：wait 分鐘內，先出現一根 1 分 K 高點比前一根高、而且反彈到 retest 以上
       （retest＝訊號收盤＋frac×(下緣−訊號收盤)），之後一根 1 分 K 收盤跌破那根反彈 K 的低點 → 下一分鐘開盤空。
       等的時候價格碰到停損 → 訊號作廢、不做。等不到 → 不做（T），或時間到市價追空（Tc）。
「中庸」的意思：不假設抓到最高點；要反彈、要確認跌回來才進，進場用下一根開盤，不是 K 棒裡的最好價。

  python3 tools/tick_entry.py --pool data/raw/2026-12-17/xsec --m1 data/raw/2026-12-17/m1
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import os
import statistics as st
import sys
from collections import defaultdict
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(__file__))
import zone_playbook as Z  # noqa: E402
from intraday import CONT_END, cluster_mean_t, daily_zones, minute_of, tick  # noqa: E402
from market_data import Bar, load  # noqa: E402

TZ = 8


@dataclass
class Fill:
    how: str
    entry: float | None      # None＝沒做
    i: int | None            # 進場那根 1 分 K
    why: str = ""            # 沒做的原因：miss（等不到）／void（先碰停損）


def exit_1m(m1: list[Bar], i: int, entry: float, stop: float, at_open: bool) -> tuple[float, str]:
    """空單從第 i 根 1 分 K 進場（at_open＝這根開盤成交；否則是這根盤中限價成交），停損或最後一根收盤出場。
    限價成交的那一根如果最高也碰到停損，算停損（保守）。"""
    for j in range(i, len(m1)):
        b = m1[j]
        if j > i and b.open >= stop:
            return b.open, "stop"
        if b.high >= stop:
            return stop, "stop"
    return m1[-1].close, "close"


def entries(m1: list[Bar], t0: int, lo: float, sig_close: float, stop: float,
            wait: int = 15, frac: float = 0.5) -> dict[str, Fill]:
    """m1：當天的 1 分 K（連續撮合時段）；t0：訊號 5 分 K 收完後的第一根 1 分 K。"""
    out: dict[str, Fill] = {}
    if t0 >= len(m1):
        return out
    b0 = m1[t0].open
    out["B0"] = Fill("B0", b0, t0)
    out["B0s"] = Fill("B0s", b0 - tick(b0), t0)
    end = min(t0 + wait, len(m1))
    # L：限價掛下緣−1 檔
    lim = round(lo - tick(lo - 1e-9), 4)
    out["L"] = Fill("L", None, None, "miss")
    for j in range(t0, end):
        b = m1[j]
        if b.high >= stop:
            out["L"] = Fill("L", None, None, "void")
            break
        if b.high >= lim + tick(lim):
            out["L"] = Fill("L", max(lim, b.open), j)   # 開盤就跳過掛價，用開盤價成交
            break
    # T：二攻反轉
    retest = sig_close + frac * (lo - sig_close)
    push = None
    t_fill = Fill("T", None, None, "miss")
    for j in range(t0, end):
        b = m1[j]
        if b.high >= stop:
            t_fill = Fill("T", None, None, "void")
            break
        prev_high = m1[j - 1].high if j > 0 else b.open
        if b.high > prev_high and b.high >= retest:
            if push is None or b.high >= m1[push].high:
                push = j
            continue
        if push is not None and b.close < m1[push].low and j + 1 < len(m1):
            t_fill = Fill("T", m1[j + 1].open, j + 1)
            break
    out["T"] = t_fill
    if t_fill.entry is None and t_fill.why == "miss" and end < len(m1):
        out["Tc"] = Fill("Tc", m1[end].open, end)
    else:
        out["Tc"] = Fill("Tc", t_fill.entry, t_fill.i, t_fill.why)
    return out


def second_push(m1: list[Bar], t0: int, lo: float, cap: float, stop: float, wait: int = 15) -> Fill:
    """使用者說的「二攻不過」：訊號後 wait 分鐘內，價格反彈回區間（某根 1 分 K 最高 ≥ 下緣 lo，＝第二次攻），
    但這段反彈的最高一直 < cap（cap＝區間上緣，或一攻的最高點），之後一根 1 分 K 收盤跌破反彈最高那根的低點
    → 下一分鐘開盤空。反彈碰到 cap 以上 → 這次不做（已經過了，不算「不過」）；碰到停損 → 作廢。
    停損不變（和原本一樣）。"""
    end = min(t0 + wait, len(m1))
    push = None
    for j in range(t0, end):
        b = m1[j]
        if b.high >= stop:
            return Fill("P", None, None, "void")
        if b.high >= cap:
            return Fill("P", None, None, "over")
        if b.high >= lo and (push is None or b.high >= m1[push].high):
            push = j
            continue
        if push is not None and b.close < m1[push].low and j + 1 < len(m1):
            return Fill("P", m1[j + 1].open, j + 1)
    return Fill("P", None, None, "miss")


def study_cases(cases_json: str, m1_dir: str, wait: int = 15) -> list[tuple]:
    """用 case_book 產生的案例（每天照標籤挑的現行打法）逐筆換進場：
    B0＝訊號 5 分 K 收完下一分鐘開盤（原本）；P1＝二攻回到區間、沒過一攻高點；P2＝二攻回到區間、沒過區間上緣；
    T＝舊的二攻反轉（反彈到訊號收盤和下緣中間就算）。停損、出場都不變。
    回傳 (代號, 日期, 方式, 進場, 出場, 淨報酬, 原因)。"""
    import json
    d = json.load(open(cases_json, encoding="utf-8"))
    rows = []
    cache: dict = {}
    for c in d["cases"]:
        if c["kind"] != "main":
            continue
        ysym = next((os.path.basename(p).split("_")[0] for p in glob.glob(os.path.join(m1_dir, f"{c['sym']}.*_1m_*.json"))), None)
        if ysym is None:
            continue
        if ysym not in cache:
            cache[ysym] = day_m1(sorted(glob.glob(os.path.join(m1_dir, f"{ysym}_1m_*.json"))))
        day = dt.date.fromisoformat(c["day"])
        m1 = cache[ysym].get(day)
        if not m1:
            continue
        hh, mm = map(int, c["bars"][c["i_e"]][0].split(":"))
        t0 = next((k for k, b in enumerate(m1) if (b.time(TZ).hour, b.time(TZ).minute) >= (hh, mm)), None)
        if t0 is None:
            continue
        lo, hi = c["zone"]
        h1 = max(b[2] for b in c["bars"][c["i_arr"]:c["i_sig"] + 1])
        sig_close = c["bars"][c["i_sig"]][4]
        fs = {"B0": Fill("B0", m1[t0].open, t0),
              "P1": second_push(m1, t0, lo, h1, c["stop"], wait),
              "P2": second_push(m1, t0, lo, hi, c["stop"], wait),
              "T": entries(m1, t0, lo, sig_close, c["stop"], wait)["T"]}
        for how, f in fs.items():
            if f.entry is None:
                rows.append((ysym, day, how, None, None, None, f.why))
                continue
            ex, why = exit_1m(m1, f.i, f.entry, c["stop"], True)
            rows.append((ysym, day, how, f.entry, ex, Z.net_ret(f.entry, ex, -1), why))
    return rows


def day_m1(paths: list[str]) -> dict[dt.date, list[Bar]]:
    m: dict[int, Bar] = {}
    for p in paths:
        for b in load(p):
            m[b.ts] = b
    days: dict[dt.date, list[Bar]] = defaultdict(list)
    for k in sorted(m):
        b = m[k]
        if 0 <= minute_of(b, TZ) < CONT_END:
            days[b.time(TZ).date()].append(b)
    return days


def study(pool_dir: str, m1_dir: str, wait: int = 15, frac: float = 0.5, last_min: int = 60):
    pool = Z.load_pool(pool_dir)
    rows = []
    for sym, (cs, _) in pool.items():
        paths = sorted(glob.glob(os.path.join(m1_dir, f"{sym}_1m_*.json")))
        if not paths:
            continue
        m1d = day_m1(paths)
        zm = daily_zones(cs)
        for c in cs:
            if c.day not in m1d or (Z.prev_ret(c) or 0) < 0.01:
                continue
            e = Z.setup_zone(c, zm.get(c.day, {}).get("密集", []), -1, last_min=last_min)
            if e is None or e.i_sig + 1 >= len(c.bars):
                continue
            sig = c.bars[e.i_sig]
            t_end = c.bars[e.i_sig + 1].ts            # 訊號 5 分 K 收完的時間
            m1 = m1d[c.day]
            t0 = next((k for k, b in enumerate(m1) if b.ts >= t_end), None)
            if t0 is None or c.bars[e.i_sig + 1].open >= e.stop:
                continue
            fs = entries(m1, t0, e.level, sig.close, e.stop, wait, frac)
            for how, f in fs.items():
                if f.entry is None:
                    rows.append((sym, c.day, how, None, None, None, f.why))
                    continue
                at_open = how != "L" or f.entry == m1[f.i].open
                ex, why = exit_1m(m1, f.i, f.entry, e.stop, at_open)
                rows.append((sym, c.day, how, f.entry, ex, Z.net_ret(f.entry, ex, -1), why))
    return rows


def report(rows) -> None:
    sig = {(r[0], r[1]) for r in rows}
    base = {(r[0], r[1]): r for r in rows if r[2] == "B0"}
    names = {"B0": "直接空（下一分鐘開盤）", "B0s": "直接空，市價多滑 1 檔", "L": "掛下緣−1 檔等反彈",
             "T": "二攻反轉才進（等不到就不做）", "Tc": "二攻反轉，等不到時間到追空"}
    print(f"訊號 {len(sig)} 個（{len({r[1] for r in rows})} 天）")
    for how in ("B0", "B0s", "L", "T", "Tc"):
        rs = [r for r in rows if r[2] == how]
        done = [r for r in rs if r[3] is not None]
        by = defaultdict(list)
        for r in done:
            by[r[1]].append(r[5])
        mu, t, n, g = cluster_mean_t(by) if done else (0, 0, 0, 0)
        imp = [(r[3] - base[(r[0], r[1])][3]) / base[(r[0], r[1])][3] for r in done]
        # 沒做的算 0，看「每個訊號」的平均
        per_sig = defaultdict(list)
        for r in rs:
            per_sig[r[1]].append(r[5] if r[3] is not None else 0.0)
        mu_s, t_s, _, _ = cluster_mean_t(per_sig)
        miss = sum(r[6] == "miss" for r in rs)
        void = sum(r[6] == "void" for r in rs)
        print(f"  {names[how]}：做了 {n}/{len(rs)}（等不到 {miss}、先碰停損作廢 {void}），"
              f"進場價比直接空 {st.mean(imp) if imp else 0:+.2%}，勝率 {sum(x[5] > 0 for x in done) / max(n, 1):.0%}，"
              f"被停損 {sum(x[6] == 'stop' for x in done) / max(n, 1):.0%}，淨 {mu:+.2%}/筆（t {t:+.1f}）；"
              f"每個訊號平均 {mu_s:+.2%}（t {t_s:+.1f}）")
    # 配對：T 有做的那些，跟同一筆直接空比
    for how in ("L", "T"):
        d = defaultdict(list)
        for r in rows:
            if r[2] == how and r[3] is not None:
                b = base[(r[0], r[1])]
                d[r[1]].append(r[5] - b[5])
        if d:
            mu, t, n, _ = cluster_mean_t(d)
            print(f"  配對（{names[how]} 有做的 {n} 筆 vs 同一筆直接空）：差 {mu:+.2%}/筆（t {t:+.1f}）")
    for how in ("L", "T"):
        sk = [base[(r[0], r[1])][5] for r in rows if r[2] == how and r[3] is None]
        if sk:
            print(f"  {names[how]} 沒做的 {len(sk)} 筆，如果直接空：平均 {st.mean(sk):+.2%}、勝率 {sum(x > 0 for x in sk) / len(sk):.0%}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pool", required=True)
    ap.add_argument("--m1", required=True)
    ap.add_argument("--wait", type=int, nargs="*", default=[15])
    ap.add_argument("--frac", type=float, nargs="*", default=[0.5])
    ap.add_argument("--last-min", type=int, default=60)
    a = ap.parse_args(argv)
    for w in a.wait:
        for f in a.frac:
            print(f"=== 等 {w} 分鐘，反彈要到 訊號收盤＋{f:.0%}×(下緣−收盤) ===")
            report(study(a.pool, a.m1, w, f, a.last_min))


if __name__ == "__main__":
    main()

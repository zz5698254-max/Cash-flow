"""一檔一天不只一次二攻訊號：全部都進，期望值會不會提升（使用者 12/23）。

現行（看盤頁、手機單檔版、sj_backtest）一檔一天只取第一個二攻訊號。這裡把每一次都找出來：
同一個區間出過訊號後要重新從下面碰進來才算下一次；RH、RN、不同區間各自找，同一根 K 棒只算一次。
每次的進場、停損、出場和正式版一樣（下一根開盤空、停損＝那次碰進來以來最高或上緣＋1 檔、13:20 那根收盤出、成本 0.435%）。
選股＝名單 A＋昨收 ≥50 元＋非套牢＋昨漲 ≥3%。
用法：python tools/multi_signal_study.py --cache data/raw/multi_rows.pkl --out <報告>    # 沒有快取約 2～3 分鐘
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import review_rules_study as R  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_tactics as T  # noqa: E402
from daily_zone_study import DESIGN_START, _half  # noqa: E402

LATE = 240                                                                       # 最晚找到 13:00，報告再切 11:00


def signals(ctx, zones: list, mode: str, last_min: int = LATE) -> list:
    """同 zone_tactics.setup_second 的 RH／RN，但出過訊號只清掉那個區間的狀態、繼續找。"""
    out, st, d = [], {}, ctx.bars
    for i, b in enumerate(d):
        if I.minute_of(b) >= last_min:
            break
        ref = d[i - 1].close if i else (ctx.prev_close if ctx.prev_close is not None else b.open)
        for z, zone in enumerate(zones):
            lo, hi = zone[0], zone[1]
            w = hi - lo
            s = st.get(z)
            if s is None:
                if not (ref < lo <= b.high):
                    continue
                s = st[z] = {"out": False, "ext": b.high, "h1": None, "low1": None, "att": False}
            else:
                s["ext"] = max(s["ext"], b.high)
            if b.close > hi:
                del st[z]
                continue
            if not s["out"]:
                if b.close < lo:
                    s.update(out=True, h1=s["ext"], low1=b.low)
                continue
            top = max(s["ext"], hi)
            e = T.Entry(i, -1, I.ceil_tick(top + I.tick(top) * .5), None, "S2" + mode[1], w, "", lo)
            if mode == "RH":
                if b.high >= lo:
                    if b.high > s["h1"]:
                        del st[z]
                        continue
                    s["att"] = True
                if s["att"] and b.close < lo:
                    out.append(e)
                    del st[z]
            else:
                if b.high >= lo:
                    del st[z]
                    continue
                if b.high >= lo - .5 * w and b.close >= s["low1"]:
                    s["att"] = True
                if s["att"] and b.close < s["low1"]:
                    out.append(e)
                    del st[z]
    return out


def day(c, zs) -> dict:
    es: dict = {}
    for m in ("RH", "RN"):                                                       # 同一根兩種都有，取 RH（和 _first 一樣）
        for e in signals(c, zs, m):
            es.setdefault(e.i_sig, e)
    ts = [t for t in (T.trade(c, es[i]) for i in sorted(es)) if t]
    e = B.second_entry(c, zs)
    t = T.trade(c, e) if e else None
    return {"s": [{"i": t_["i_sig"], "m": I.minute_of(c.bars[t_["i_sig"]]), "j": t_["j"], "px": t_["entry"], "ex": t_["exit"], "stop": t_["why"] == "stop", "ret": t_["ret"]} for t_ in ts],
            "old": (t["i_sig"], t["ret"]) if t else None}


def label(ss: list) -> list:
    """每次訊號加上：第幾次、出現時前面那些部位的狀況、空手才進的做法會不會進。"""
    free = -1
    for k, s in enumerate(ss):
        prev = ss[:k]
        op = [p for p in prev if p["j"] > s["i"]]                                # 訊號收盤時還沒出場的
        s["n"] = k + 1
        s["st"] = "first" if not k else "flat" if not op else "win" if op[0]["px"] > s["px"] else "lose"
        s["solo"] = s["i"] >= free
        if s["solo"]:
            free = s["j"]
    return ss


def rows_of(rows: list, last: int) -> list:
    out = []
    for r in rows:
        if r["prev"] < .03 or r["trap"]:
            continue
        ss = label([dict(s) for s in r["r"].get("s", []) if s["m"] < last])
        if ss:
            out.append({"day": r["day"], "sym": r["sym"], "prev": r["prev"], "s": ss})
    return out


def P(rs: list, f=lambda s: True) -> list:
    return [(r["day"], s["ret"]) for r in rs for s in r["s"] if f(s)]


def book(rs: list, f) -> tuple:
    """每檔每次放一樣多錢：每天所有損益加總，除以天數；回傳（每天平均, 最差一天, 最大回落, 同時最多幾筆同一檔）。單位＝一筆的本金。"""
    by: dict = {}
    for d, x in P(rs, f):
        by[d] = by.get(d, 0) + x
    cum = peak = dd = 0.0
    for d in sorted(by):
        cum += by[d]
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    return cum, min(by.values()), dd


def line(nm: str, xs: list, stops: list | None = None) -> str:
    e = R.stat([x for x in xs if x[0] < DESIGN_START])
    w = f"{sum(stops) / len(stops):.0%}" if stops else "—"
    return f"| {nm} | {R.fmt(R.stat(xs))} | {w} | {e[1]:+.2%}（{e[2]:.1f}） | {min((x for _, x in xs), default=0):+.1%} |"


H = ["| | 每筆淨 | 被停損 | 2026-09-20 以前（t） | 最差一筆 |", "|---" * 5 + "|"]


def section(rs: list, nm: str) -> list[str]:
    st = lambda f: [s["stop"] for r in rs for s in r["s"] if f(s)]               # noqa: E731
    g = lambda n, f: line(n, P(rs, f), st(f))                                    # noqa: E731
    first, solo, al = (lambda s: s["n"] == 1), (lambda s: s["solo"]), (lambda s: True)
    o = [f"## {nm}", "", f"{len(rs)} 個有訊號的股票日，其中 {sum(len(r['s']) > 1 for r in rs) / len(rs):.0%} 不只一次；總共 {sum(len(r['s']) for r in rs)} 次。", "", "### 三種做法", ""] + H
    o += [g("只做第一次（現行）", first), g("前一筆出場了才再進（同時最多一筆）", solo), g("每次都進（會重疊加碼）", al), "",
          "| | 累積（以一筆本金為 1） | 最差一天 | 最大回落 | 累積 ÷ 回落 |", "|---" * 5 + "|"]
    for n, f in (("只做第一次", first), ("前一筆出場了才再進", solo), ("每次都進", al)):
        c, w, dd = book(rs, f)
        o.append(f"| {n} | {c:+.2f} | {w:+.2f} | {dd:.2f} | {c / -dd if dd else 0:.1f} |")
    o += ["", "### 第幾次訊號", ""] + H + [g(f"第 {k} 次", lambda s, k=k: s["n"] == k) for k in (1, 2, 3)] + [g("第 4 次以後", lambda s: s["n"] >= 4)]
    o += ["", "### 第 2 次以後，出現時前面的部位怎樣", ""] + H + [
        g("前面都出場了（多半是被停損）", lambda s: s["st"] == "flat"), g("還抱著，價格比第一筆低（順勢加碼）", lambda s: s["st"] == "win"),
        g("還抱著，價格比第一筆高或一樣（攤平）", lambda s: s["st"] == "lose"), ""]
    return o


CONCLUSION = ("**結論（2026-12-23）**：全部都進沒有提升期望值：每筆從 +0.14% 降到 +0.10%，累積多兩成，最大回落卻變兩倍多。被停損後再進的 −0.10%，攤平的 −0.12%。"
              "例外是昨天漲停的股票：後面的訊號和第一次差不多好，還抱著、價格更低時的那種最好（+0.45%，t 2.1），但這是切很多組看到的，9/20 以前 t 只有 1.3，先當線索。11:00 以後的訊號是負的，不用延長。")


def report(rows: list) -> str:
    a = rows_of(rows, 120)
    lim = [r for r in a if r["prev"] >= .095]
    late = rows_of(rows, LATE)
    ds = [r["day"] for r in a]
    o = ["# 一檔一天的二攻訊號全部都進，期望值會不會提升", "", f"期間 {min(ds)}～{max(ds)}。規則見 `tools/multi_signal_study.py` 開頭；t 以日期分群。", "", CONCLUSION, ""]
    o += section(a, "11:00 前的訊號（現行時間）") + section(lim, "只看昨天漲停的（11:00 前）")
    o += ["## 每半年：第 1 次 vs 第 2 次以後", "", "| 半年 | 第 1 次 | 第 2 次以後 |", "|---|---|---|"]
    for h in sorted({_half(d) for d in ds}, key=lambda x: (x[:4], x[4] != "上")):
        x = [r for r in a if _half(r["day"]) == h]
        o.append(f"| {h} | {R.fmt(R.stat(P(x, lambda s: s['n'] == 1)))} | {R.fmt(R.stat(P(x, lambda s: s['n'] > 1)))} |")
    o += ["", "## 訊號出現的時間（不分第幾次，找到 13:00）", ""] + H
    for m0, m1, n in ((0, 30, "9:30 前"), (30, 60, "9:30～10:00"), (60, 90, "10:00～10:30"), (90, 120, "10:30～11:00"), (120, 180, "11:00～12:00"), (180, 240, "12:00～13:00")):
        f = lambda s, m0=m0, m1=m1: m0 <= s["m"] < m1                            # noqa: E731
        o.append(line(n, P(late, f), [s["stop"] for r in late for s in r["s"] if f(s)]))
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--cache", default=f"{B.ROOT}/data/raw/multi_rows.pkl")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if not os.path.exists(a.cache):
        rows = L.collect(f"{B.ROOT}/data/raw/sj5m", f"{B.ROOT}/data/raw/daily5y", dt.date.fromisoformat(a.end),
                         B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"), 2, day)
        with open(a.cache, "wb") as f:
            pickle.dump(rows, f)
    with open(a.cache, "rb") as f:
        rows = pickle.load(f)
    bad = 0                                                                      # 第一次訊號要和正式版逐筆相同
    for r in rows:
        s = [x for x in r["r"].get("s", []) if x["m"] < 120]
        old = r["r"].get("old")
        bad += (bool(s) != bool(old)) or bool(old and (s[0]["i"], s[0]["ret"]) != tuple(old))
    print(f"第一次訊號和正式版不同的股票日：{bad} / {len(rows)}\n")
    t = report(rows)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

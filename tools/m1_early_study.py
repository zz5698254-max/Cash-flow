"""9:30 以前改用 1 分 K 找二攻（RH＋RN），和 5 分 K 二攻比（使用者 12/23）。

區間、選股、二攻規則、停損（碰進來以來最高或上緣＋1 檔）、出場（13:25 前最後一根收盤）、成本 0.435% 都和正式版相同，只換找訊號的 K 棒週期；
訊號那根要在 9:30 以前收完，下一根同週期 K 棒開盤空。
1 分 K 來源：--m1 的資料夾，檔名 <代號>_1m_*.json。預設 data/raw/sj1m＝永豐兩年、只有符合選股條件的股票日（sj_fetch.py --days-file data/universe/m1_days.csv）；
data/raw/2026-12-17/m1 是 Yahoo 的 11/25～12/17。
用法：python tools/m1_early_study.py --cache data/raw/m1_rows.pkl --out <報告>    # 沒有快取約 3～4 分鐘
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import review_rules_study as R  # noqa: E402
import sj_backtest as B  # noqa: E402
import multi_signal_study as MS  # noqa: E402
import tick_entry as TE  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool_mobile as ZM  # noqa: E402
from daily_zone_study import DESIGN_START, _half  # noqa: E402

EARLY = 30


def keep(c, zs) -> dict:
    return {"c": c, "zs": zs}


def second(c, zs: list, n: int, last: int) -> dict | None:
    """n 分 K 的二攻；訊號那根要在開盤後 last 分鐘以前收完。"""
    e = B._first(*(T.setup_second(c, zs, m, last - n + 1) for m in ("RH", "RN")))
    t = T.trade(c, e) if e else None
    return t and {"ret": t["ret"], "stop": t["why"] == "stop", "at": I.minute_of(c.bars[t["i_sig"]]) + n, "px": t["entry"], "risk": t["stop"] / t["entry"] - 1}


def armed(c, x, zs: list, n: int, last: int) -> dict | None:
    """n 分 K 的二攻，但那一刻 5 分 K 要已經在同一個區間「預備」（收完的 5 分 K 第一次收破下緣、還沒取消）。當下就看得到。"""
    es = sorted((e for m in ("RH", "RN") for e in MS.signals(x, zs, m, last - n + 1)), key=lambda e: e.i_sig)
    for e in es:
        now = I.minute_of(x.bars[e.i_sig]) + n
        done = [b for b in c.bars if I.minute_of(b) + 5 <= now]
        pend = [p for m in ("RH", "RN") for p in ZM._second(done, c.prev_close, zs, m, 120)[1]] if done else []
        if any(p["lo"] == e.level for p in pend):
            t = T.trade(x, e)
            if t:
                return {"ret": t["ret"], "stop": t["why"] == "stop", "at": now, "px": t["entry"], "risk": t["stop"] / t["entry"] - 1}
    return None


def one_day(c, zs: list, m1: list) -> dict:
    out = {"m5_1100": second(c, zs, 5, 120), "m5_0930": second(c, zs, 5, EARLY),
           "blind": {"ret": Z.net_ret(c.bars[1].open, c.bars[-1].close, -1), "stop": False, "at": 5, "px": c.bars[1].open, "risk": 0}}
    for n in (1, 2, 3):
        x = I.DayCtx(c.day, m1 if n == 1 else I.resample_day(m1, n), c.prev_close)
        out[f"m{n}_0930"], out[f"m{n}_1100"] = second(x, zs, n, EARLY), second(x, zs, n, 120)
    for n in (1, 2):
        x = I.DayCtx(c.day, m1 if n == 1 else I.resample_day(m1, n), c.prev_close)
        out[f"a{n}_0930"], out[f"a{n}_1100"] = armed(c, x, zs, n, EARLY), armed(c, x, zs, n, 120)
    out["mix"] = out["m1_0930"] or out["m5_1100"]
    out["mix2"] = out["m2_0930"] or out["m5_1100"]
    return out


NAMES = [("m1_0930", "**1 分 K 二攻，9:30 前**"), ("m2_0930", "2 分 K 二攻，9:30 前"), ("m3_0930", "3 分 K 二攻，9:30 前"), ("m5_0930", "5 分 K 二攻，9:30 前"),
         ("m1_1100", "1 分 K 二攻，11:00 前"), ("m2_1100", "2 分 K 二攻，11:00 前"), ("m3_1100", "3 分 K 二攻，11:00 前"),
         ("m5_1100", "5 分 K 二攻，11:00 前（現行）"), ("mix", "9:30 前用 1 分 K，沒有才用 5 分 K 找到 11:00"), ("mix2", "9:30 前用 2 分 K，沒有才用 5 分 K 找到 11:00"), ("a1_0930", "5 分 K 先預備，再用 1 分 K 二攻進，9:30 前"), ("a2_0930", "同上，用 2 分 K，9:30 前"), ("a1_1100", "5 分 K 先預備，再用 1 分 K 二攻進，11:00 前"), ("a2_1100", "同上，用 2 分 K，11:00 前"), ("blind", "對照：09:05 盲空、不停損")]


def table(rs: list) -> list[str]:
    o = ["| 做法 | 每筆淨 | 被停損 | 停損距離中位數 | 訊號時間中位數 | 最差一筆 |", "|---" * 6 + "|"]
    for k, nm in NAMES:
        x = [(r["day"], r["r"][k]) for r in rs if r["r"][k]]
        if not x:
            o.append(f"| {nm} | 0 筆 |" + " — |" * 4)
            continue
        med = lambda q: sorted(t[q] for _, t in x)[len(x) // 2]                  # noqa: E731
        o.append(f"| {nm} | {R.fmt(R.stat([(d, t['ret']) for d, t in x]))} | {sum(t['stop'] for _, t in x) / len(x):.0%} | {med('risk'):.1%} | "
                 f"{9 + med('at') // 60}:{med('at') % 60:02d} | {min(t['ret'] for _, t in x):+.1%} |")
    return o + [""]


def X(rs: list, k: str, f=lambda r: True) -> list:
    return [(r["day"], r["r"][k]["ret"]) for r in rs if r["r"][k] and f(r)]


def pairs(rs: list, a: str, nm: str) -> list[str]:
    o = [f"| 同一檔同一天，兩種都有訊號 | {nm} | 另一種 | 差（t） |", "|---|---|---|---|"]
    for k, n in NAMES:
        if k in ("m5_0930", "m5_1100", "blind"):
            f = lambda r, k=k: r["r"][a] and r["r"][k]                           # noqa: E731
            x, y = X(rs, a, f), X(rs, k, f)
            d = R.stat([(p[0], p[1] - q[1]) for p, q in zip(x, y)])
            o.append(f"| {n} | {R.fmt(R.stat(x))} | {R.fmt(R.stat(y))} | {d[1]:+.2%}（{d[2]:.1f}） |")
    return o + [""]


def split(rs: list, a: str, nm: str) -> list[str]:
    """快週期的訊號拆開看：5 分 K 後來也確認的、和只有快週期才有的。"""
    o = [f"| {nm} 的訊號 | 每筆淨 | 2026-09-20 以前（t） |", "|---|---|---|"]
    for n, f in (("5 分 K 在 9:30 前也有訊號", lambda r: r["r"]["m5_0930"]), ("5 分 K 在 9:30～11:00 才有", lambda r: r["r"]["m5_1100"] and not r["r"]["m5_0930"]),
                 ("5 分 K 到 11:00 都沒有", lambda r: not r["r"]["m5_1100"]), ("9:15 以前收完", lambda r: r["r"][a]["at"] <= 15), ("9:16～9:30", lambda r: r["r"][a]["at"] > 15)):
        e = R.stat(X(rs, a, lambda r: f(r) and r["day"] < DESIGN_START))
        o.append(f"| {n} | {R.fmt(R.stat(X(rs, a, f)))} | {e[1]:+.2%}（{e[2]:.1f}） |")
    return o + [""]


def halves(rs: list) -> list[str]:
    ks = ["m1_0930", "m2_0930", "m5_0930", "m5_1100", "m2_1100", "m3_1100", "a1_1100", "a2_1100"]
    o = ["| 半年 | " + " | ".join(dict(NAMES)[k].replace("**", "") for k in ks) + " |", "|---" * (len(ks) + 1) + "|"]
    for h in sorted({_half(r["day"]) for r in rs}, key=lambda x: (x[:4], x[4] != "上")):
        o.append(f"| {h} | " + " | ".join(f"{s[1]:+.2%}（{s[0]}）" for s in (R.stat(X([r for r in rs if _half(r["day"]) == h], k)) for k in ks)) + " |")
    e = [R.stat(X([r for r in rs if r["day"] < DESIGN_START], k)) for k in ks]
    return o + ["| 2026-09-20 以前（t） | " + " | ".join(f"{s[1]:+.2%}（{s[2]:.1f}）" for s in e) + " |", ""]


def load_rows(a) -> tuple:
    if a.cache and os.path.exists(a.cache):
        with open(a.cache, "rb") as f:
            return pickle.load(f)
    d0, d1 = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    files: dict = {}
    for p in glob.glob(f"{a.m1}/*_1m_*.json"):
        files.setdefault(os.path.basename(p).split("_1m_")[0], []).append(p)
    uni = {(d, s) for d, s in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A") if d0 - dt.timedelta(days=12) <= d <= d1}
    rows = L.collect(f"{B.ROOT}/data/raw/sj5m", f"{B.ROOT}/data/raw/daily5y", d1, uni, 2, keep)
    rows = sorted((r for r in rows if d0 <= r["day"] <= d1 and r["prev"] >= .03 and not r["trap"]), key=lambda r: (r["sym"], r["day"]))
    use, sym, m1 = [], None, {}
    for r in rows:
        if r["sym"] != sym:
            sym = r["sym"]
            m1 = TE.day_m1(files.get(sym, []))
        bs = m1.get(r["day"], [])
        if len(bs) >= 2:                                                         # 不能用根數篩：鎖漲停的日子根數少，剔掉等於偷看
            use.append({"day": r["day"], "sym": sym, "prev": r["prev"], "r": one_day(r["r"]["c"], r["r"]["zs"], bs)})
    out = (len(rows), use)
    if a.cache:
        with open(a.cache, "wb") as f:
            pickle.dump(out, f)
    return out


def report(n: int, use: list) -> str:
    days = sorted({r["day"] for r in use})
    o = ["# 9:30 以前用 1／2 分 K 找二攻", "", f"期間 {days[0]}～{days[-1]}；符合條件 {n} 個股票日，其中有 1 分 K 的 {len(use)} 個（{len(days)} 天、{len({r['sym'] for r in use})} 檔）。規則見 `tools/m1_early_study.py` 開頭；t 以日期分群。", "", NOTE, ""]
    o += ["## 全部", ""] + table(use) + ["## 每半年（括號＝筆數）", ""] + halves(use)
    for k, nm in (("m1_0930", "1 分 K"), ("m2_0930", "2 分 K")):
        o += [f"## {nm}：配對與拆解", ""] + pairs(use, k, nm) + split(use, k, nm)
    o += ["## 2 分 K 找到 11:00：配對、依訊號時間", ""] + pairs(use, "m2_1100", "2 分 K，11:00 前")
    o += ["| 2 分 K 訊號 | 每筆淨 | 2026-09-20 以前（t） |", "|---|---|---|"]
    for n_, f in [(f"{9 + a // 60}:{a % 60:02d}～{9 + b // 60}:{b % 60:02d}", lambda r, a=a, b=b: r["r"]["m2_1100"] and a < r["r"]["m2_1100"]["at"] <= b) for a, b in ((0, 30), (30, 60), (60, 90), (90, 120))] + [
            ("5 分 K 到 11:00 也有訊號", lambda r: r["r"]["m5_1100"]), ("5 分 K 到 11:00 都沒有", lambda r: not r["r"]["m5_1100"])]:
        e = R.stat(X(use, "m2_1100", lambda r: f(r) and r["day"] < DESIGN_START))
        o.append(f"| {n_} | {R.fmt(R.stat(X(use, 'm2_1100', f)))} | {e[1]:+.2%}（{e[2]:.1f}） |")
    o.append("")
    for k, nm in (("a1_1100", "5 分 K 預備＋1 分 K 進"), ("a2_1100", "5 分 K 預備＋2 分 K 進")):
        o += [f"## {nm}（11:00 前）", ""] + pairs(use, k, nm)
    lim, oth = [r for r in use if r["prev"] >= .095], [r for r in use if r["prev"] < .095]
    return "\n".join(o + ["## 只看昨天漲停的", ""] + table(lim) + halves(lim) + ["## 昨漲 3～9.5%", ""] + table(oth))


NOTE = ("**結論（2026-12-23）**：9:30 前改用 1 分 K（+0.02%）或 2 分 K（+0.12%）沒有比 5 分 K 好，1 分 K 停損率 40%。同一檔 5 分 K 也有訊號時，快週期每筆多賺 0.2～0.3%（t 約 5），但那要事後才知道；"
        "5 分 K 到 11:00 都沒訊號的那些，1 分 K 做了 −0.84%（t −5.4），把好處吃光。改成當下就能判斷的「5 分 K 先預備、再用快週期進」也只有 +0.05～0.17%，和現行差不多。找到 11:00 也一樣：1 分 K +0.02%、2 分 K +0.07%、3 分 K +0.11%、5 分 K +0.14%，週期越快越差、停損率越高。正式規則不改。\n\n"
        "檢查：11:00 前的 5 分 K 二攻 2,203 筆 +0.14%，和正式回測一致。不能要求 1 分 K 根數（會剔掉鎖漲停的日子，等於偷看）。"
        "sj5m 裡第一分鐘沒成交的日子（抽 556 天有 7 天）整天早標了 1 分鐘，`sj_fetch.to_5m` 已修，舊檔沒重抓。")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--m1", default=f"{B.ROOT}/data/raw/sj1m")
    ap.add_argument("--start", default="2024-12-01")
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--cache")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t = report(*load_rows(a))
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

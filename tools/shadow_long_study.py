"""昨天或前天「長上影線＋紅 K」之後做多（使用者 12/22）：開盤買、突破密集區、站穩密集區、突破早盤第一根 5 分 K 高點。

長上影線＋紅 K＝收盤 > 開盤，上影線（最高−收盤）> 當天振幅的 1/3（和 12/21 上影線分組同一個門檻）、而且 ≥ 股價 1%（去掉幾乎沒波動的小 K 棒）。
選股＝當時的全市場名單 A、≥50 元，不限漲跌；停損盤中碰到就出，沒停損 13:20 那根收盤出；成本 0.435%；訊號都在 11:00 以前。
  open    09:00 第一根開盤買，不設停損（open3＝停損 3%）
  brk     突破密集區：前一根（第一根看昨收）收在上緣以下、這根收過上緣 → 下一根開盤買；停損＝下緣−1 檔
  hold    站穩（回測）：突破後拉回碰到上緣、沒收破下緣，再收回上緣以上 → 下一根開盤買；停損＝拉回最低−1 檔
  hold3   站穩（連續 3 根）：突破那根起連續 3 根都收在上緣以上 → 下一根開盤買；停損＝下緣−1 檔
  long2   二站（long_second_study：從上面拉回區間、二次守住）
  or5     收盤過第一根 5 分 K 最高 → 下一根開盤買；停損＝第一根最低−1 檔
  or5t    碰到第一根最高＋1 檔就買（跳空超過就用開盤價）；停損同上，進場那根的最低碰到停損也算停損（保守）
  or30    收盤過前 30 分鐘最高 → 下一根開盤買；停損＝前 30 分鐘最低−1 檔
進場價已經在漲停價的算買不到，不計。
收緊版（使用者 12/22 追加，--tight）：上影線 > 振幅 1/2 且 ≥ 股價 2%；而且到昨天為止連續 3 天收盤都在 3% 以內（區間盤）。
  另加兩個買點，停損＝該區下緣−1 檔：cbrk／chold＝突破／站穩「3 天收盤的最高～最低」；hbrk／hhold＝突破／站穩「3 天最高收盤～最高價」（過上影線高點）
用法：python tools/shadow_long_study.py --out <報告> [--cache data/raw/shadow_rows.pkl]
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
import sj_backtest as B  # noqa: E402
import vwap_study as V  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
from daily_zone_study import _half, limit_up  # noqa: E402

LAST_MIN = 120
RULES = (("open", "開盤買，不設停損"), ("open3", "開盤買，停損 3%"), ("brk", "突破密集區"), ("hold", "站穩：回測上緣守住"),
         ("hold3", "站穩：連續 3 根收在上緣上"), ("long2", "二站（拉回區間二次守住）"), ("or5", "收過第一根 5 分 K 高"),
         ("or5t", "碰到第一根 5 分 K 高就買"), ("or30", "收過前 30 分鐘高"))
BOX = (("cbrk", "突破 3 天盤整區"), ("chold", "站穩 3 天盤整區"), ("hbrk", "突破上影線高點"), ("hhold", "站穩上影線高點"))
SHORT = ("open", "brk", "hold", "hold3", "or5")


def below(x: float) -> float:
    """x 往下 1 檔。"""
    return L.floor_tick(x - I.tick(x) * 0.5)


def zone_entries(c, zs) -> dict:
    """每種規則當天第一個訊號：{規則: Entry}。"""
    d, out, st = c.bars, {}, {}
    for i, b in enumerate(d):
        if I.minute_of(b) >= LAST_MIN:
            break
        ref = d[i - 1].close if i else c.prev_close
        for z, zone in enumerate(zs):
            lo, hi = zone[0], zone[1]
            s = st.get(z)
            if s is None:
                if ref <= hi < b.close:
                    st[z] = {"n": 1, "run": True, "pb": None}
                    out.setdefault("brk", T.Entry(i, 1, below(lo), None, "BRK", hi - lo, "", lo))
                continue
            if b.close < lo:
                del st[z]                                   # 跌回區間下面，這次突破作廢
                continue
            if s["run"]:
                s["n"] += 1
                s["run"] = b.close > hi
                if s["run"] and s["n"] == 3:
                    out.setdefault("hold3", T.Entry(i, 1, below(lo), None, "H3", hi - lo, "", lo))
                    s["run"] = False
            if b.low <= hi or s["pb"] is not None:
                s["pb"] = min(b.low, s["pb"] if s["pb"] is not None else b.low)
                if b.close > hi:
                    out.setdefault("hold", T.Entry(i, 1, below(s["pb"]), None, "HOLD", hi - lo, "", lo))
                    s["pb"] = None
    return out


def or_entry(c, n: int):
    """收盤過前 n 根最高。"""
    d = c.bars
    top, low = max(b.high for b in d[:n]), min(b.low for b in d[:n])
    for i in range(n, len(d)):
        if I.minute_of(d[i]) >= LAST_MIN:
            return None
        if d[i].close > top:
            return T.Entry(i, 1, below(low), None, "OR", top - low, "", top)
    return None


def or_touch(c, cap: float):
    d = c.bars
    trig, stop = d[0].high + I.tick(d[0].high), below(d[0].low)
    for i in range(1, len(d)):
        b = d[i]
        if I.minute_of(b) >= LAST_MIN:
            return None
        if b.high >= trig - 1e-9:
            px = max(b.open, trig)
            if px >= cap - 1e-9:
                return None
            ex, _, why = Z.run_exit(d, i, 1, stop, None, "hold")
            return Z.net_ret(px, ex, 1), why
    return None


def day_multi(c, zs) -> dict:
    d = c.bars
    if len(d) < 10:
        return {}
    cap, out, why = limit_up(c.prev_close), {}, {}
    if d[0].open < cap - 1e-9:
        out["open"] = Z.net_ret(d[0].open, d[-1].close, 1)
        ex, _, why["open3"] = Z.run_exit(d, 0, 1, L.floor_tick(d[0].open * 0.97), None, "hold")
        out["open3"] = Z.net_ret(d[0].open, ex, 1)
    es = zone_entries(c, zs)
    es["long2"] = B._first(L.setup_long(c, zs, "RH"), L.setup_long(c, zs, "RN"))
    es["or5"], es["or30"] = or_entry(c, 1), or_entry(c, 6)
    for k, e in es.items():
        t = T.trade(c, e) if e else None
        if t and t["entry"] < cap - 1e-9:
            out[k], why[k] = t["ret"], t["why"]
    t = or_touch(c, cap)
    if t:
        out["or5t"], why["or5t"] = t
    out["_"] = why
    return out


def day_box(c, zs) -> dict:
    """day_multi 再加上最近 3 天盤整區的突破、站穩。"""
    out = day_multi(c, zs)
    if not out:
        return out
    cap, h = limit_up(c.prev_close), c.hist[-3:]
    lo, hi, top = min(b.close for b in h), max(b.close for b in h), max(b.high for b in h)
    for p, z in (("c", (lo, hi)), ("h", (hi, top))):
        es = zone_entries(c, [z]) if z[1] > z[0] else {}
        for k in ("brk", "hold"):
            t = T.trade(c, es[k]) if k in es else None
            if t and t["entry"] < cap - 1e-9:
                out[p + k], out["_"][p + k] = t["ret"], t["why"]
    return out


def box(h: list, n: int = 3, band: float = 0.03) -> bool:
    """最近 n 天收盤價最高和最低差不超過 band。"""
    cs = [b[3] for b in h[-n:]]
    return len(cs) == n and max(cs) / min(cs) - 1 <= band


def shadow(bar: tuple, frac: float = 1 / 3, size: float = 0.01) -> bool:
    o, h, lo, c = bar
    return c > o and h > lo and (h - c) / (h - lo) > frac and (h - c) / c >= size


def table(rs: list, rules=RULES) -> list[str]:
    o = ["| 做法 | 筆數 | 每筆淨（t） | 2026-09-20 以前 | 勝率 | 被停損 | 最差一筆 |", "|---|---|---|---|---|---|---|"]
    for k, lab in rules:
        s = V._stats(rs, k)
        w = [r["r"]["_"].get(k) == "stop" for r in rs if k in r["r"]]
        o.append(f"| {lab} | {s[0]} | {s[1]} | {s[2]} | {s[3]} | " + ("—" if k == "open" or not w else f"{sum(w) / len(w):.0%}") + f" | {s[4]} |")
    return o + [""]


def diff(a: list, b: list, k: str) -> str:
    """a 組平均 − b 組平均；t 用同一天的差（兩組當天都有的日子，先各自平均）。"""
    ma, mb = {}, {}
    for rs, m in ((a, ma), (b, mb)):
        for r in rs:
            if k in r["r"]:
                m.setdefault(r["day"], []).append(r["r"][k])
    by = {d: [sum(ma[d]) / len(ma[d]) - sum(mb[d]) / len(mb[d])] for d in ma if d in mb}
    if len(by) < 10:
        return "—"
    mu, t, n, _ = I.cluster_mean_t(by)
    return f"{mu:+.2%}（{t:.1f}，{n} 天）"


def cross(first: str, groups: list, keys=SHORT) -> list[str]:
    names = dict(RULES + BOX)
    o = [f"| {first} | 股票日 | " + " | ".join(names[k] for k in keys) + " |", "|---" * (len(keys) + 2) + "|"]
    for nm, rs in groups:
        o.append(f"| {nm} | {len(rs)} | " + " | ".join((lambda s: f"{s[1]}，{s[0]}" if s[1] != "—" else s[0])(V._stats(rs, k)) for k in keys) + " |")
    return o + [""]


def report(rows: list) -> str:
    rows = [r for r in rows if "_" in r["r"]]
    days = sorted({r["day"] for r in rows})
    y = [r for r in rows if shadow(r["h"][-1])]
    p = [r for r in rows if shadow(r["h"][-2])]
    e = [r for r in rows if shadow(r["h"][-1]) or shadow(r["h"][-2])]
    rest = [r for r in rows if not (shadow(r["h"][-1]) or shadow(r["h"][-2]))]
    o = ["#### 昨天或前天長上影線＋紅 K，隔天做多（使用者 12/22）", "",
         f"期間 {days[0]}～{days[-1]}（{len(days)} 天），{len({r['sym'] for r in rows})} 檔，名單 A＋≥50 元共 {len(rows)} 個股票日。規則見 tools/shadow_long_study.py 開頭。", ""]
    for nm, rs in (("昨天或前天有（使用者的條件）", e), ("昨天有", y), ("前天有", p), ("對照：昨天、前天都沒有", rest)):
        o += [f"**{nm}**（{len(rs)} 個股票日）", ""] + table(rs)
    o += ["**條件有沒有幫助：同一天，有長上影的 − 沒有的**", "", "| 做法 | 昨天或前天 | 只看昨天 |", "|---|---|---|"]
    o += [f"| {lab} | {diff(e, rest, k)} | {diff(y, rest, k)} |" for k, lab in RULES] + [""]
    strict = lambda f, s=.01: [r for r in rows if shadow(r["h"][-1], f, s) or shadow(r["h"][-2], f, s)]      # noqa: E731
    o += ["**上影線要多長（昨天或前天）**", ""] + cross("門檻", [(">1/3、≥1%（主要）", e), (">1/2、≥1%", strict(.5)), (">1/2、≥2%", strict(.5, .02)),
                                                    (">1/3、≥3%", strict(1 / 3, .03)), (">2/3、≥1%", strict(2 / 3))])
    g = lambda a, b: [r for r in e if a <= r["gap"] < b]                         # noqa: E731
    o += ["**當天開盤**", ""] + cross("開盤", [("開低 >1%", g(-1, -.01)), ("−1%～+1%", g(-.01, .01)), ("開高 1～3%", g(.01, .03)), ("開高 ≥3%", g(.03, 1))])
    q = lambda a, b: [r for r in e if a <= r["prev"] < b]                        # noqa: E731
    o += ["**昨天漲跌**", ""] + cross("昨天", [("跌 >1%", q(-1, -.01)), ("−1%～+1%", q(-.01, .01)), ("漲 1～3%", q(.01, .03)), ("漲 3～9.5%", q(.03, .095)), ("漲停", q(.095, 1))])
    o += ["**套牢（上方賣壓重）**", ""] + cross("", [("非套牢", [r for r in e if not r["trap"]]), ("套牢重", [r for r in e if r["trap"]])])
    hs = sorted({_half(r["day"]) for r in rows}, key=lambda x: (x[:4], x[4] != "上"))
    o += ["**每半年**", ""] + cross("期間", [(h, [r for r in e if _half(r["day"]) == h]) for h in hs])
    return "\n".join(o)


def report_tight(rows: list) -> str:
    rows = [r for r in rows if "_" in r["r"]]
    either = lambda h, f=.5, s=.02: shadow(h[-1], f, s) or shadow(h[-2], f, s)     # noqa: E731
    sel = lambda f: [r for r in rows if f(r["h"])]                               # noqa: E731
    main_ = sel(lambda h: either(h) and box(h))
    only_box = sel(lambda h: box(h) and not either(h, 1 / 3, .01))
    rules = RULES + BOX
    o = ["#### 收緊：上影線夠長＋區間盤至少 3 天，隔天做多（使用者 12/22）", ""]
    for nm, rs in (("上影線 >1/2 且 ≥2%（昨天或前天）＋3 天收盤在 3% 以內", main_), ("對照：一樣盤 3 天，但沒有長上影", only_box)):
        o += [f"**{nm}**（{len(rs)} 個股票日，{len({r['sym'] for r in rs})} 檔）", ""] + table(rs, rules)
    o += ["**同一天，有長上影的 − 沒有的（都盤 3 天）**", "", "| 做法 | 差（t，天數） |", "|---|---|"]
    o += [f"| {lab} | {diff(main_, only_box, k)} |" for k, lab in rules] + [""]
    keys = ("open", "brk", "hold", "or5", "cbrk", "chold", "hbrk", "hhold")
    prior = lambda h: any(shadow(h[-k], .5, .02) and box(h[:len(h) - k]) for k in (1, 2))   # noqa: E731
    o += ["**換不同的盤整定義、上影線長度**", ""] + cross("條件", [
        ("主要：>1/2、≥2%＋3 天 3%", main_),
        ("盤更窄：3 天 1.7%（一個區間寬）", sel(lambda h: either(h) and box(h, 3, .017))),
        ("盤寬一點：3 天 5%", sel(lambda h: either(h) and box(h, 3, .05))),
        ("盤更久：5 天 5%", sel(lambda h: either(h) and box(h, 5, .05))),
        ("先盤 3 天（3%），再出長上影", sel(prior)),
        ("上影 >2/3、≥2%＋3 天 3%", sel(lambda h: either(h, 2 / 3) and box(h))),
        ("上影 >1/2、≥4%＋3 天 3%", sel(lambda h: either(h, .5, .04) and box(h))),
        ("只看昨天長上影＋3 天 3%", sel(lambda h: shadow(h[-1], .5, .02) and box(h)))], keys)
    g = lambda a, b: [r for r in main_ if a <= r["gap"] < b]                     # noqa: E731
    o += ["**主要條件：當天開盤**", ""] + cross("開盤", [("開低 >1%", g(-1, -.01)), ("−1%～+1%", g(-.01, .01)), ("開高 ≥1%", g(.01, 1))], keys)
    hs = sorted({_half(r["day"]) for r in rows}, key=lambda x: (x[:4], x[4] != "上"))
    o += ["**主要條件：每半年**", ""] + cross("期間", [(h, [r for r in main_ if _half(r["day"]) == h]) for h in hs], keys)
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--cache")
    ap.add_argument("--tight", action="store_true", help="收緊版報告（快取要另外一份）")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cache and os.path.exists(a.cache):
        rows = pickle.load(open(a.cache, "rb"))
    else:
        rows = L.collect(f"{B.ROOT}/data/raw/sj5m", f"{B.ROOT}/data/raw/daily5y", dt.date.fromisoformat(a.end),
                         B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"), a.jobs, day_box if a.tight else day_multi)
        if a.cache:
            pickle.dump(rows, open(a.cache, "wb"))
    open(a.out, "w", encoding="utf-8").write((report_tight if a.tight else report)(rows) + "\n")


if __name__ == "__main__":
    main()

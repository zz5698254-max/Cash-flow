"""5 分 K 四條均線（10／20／30／40，跨日連續算）能不能提升期望值（使用者 12/23）。

三種用法：①當二攻的進場濾網、②二攻的出場、③不看區間、只用均線空。
選股＝名單 A（當時全市場週轉率前 100 且量 ≥5,000 張）＋昨收 ≥50 元＋非套牢＋昨漲 ≥3%；二攻規則和正式版相同（11:00 前、13:20 那根收盤出、成本 0.435%）。
均線只用到當根收盤為止，訊號都在收盤確認、下一根開盤成交。條件在看結果以前就定好。
用法：python tools/ma_study.py --cache data/raw/ma_rows.pkl --out <報告>    # 沒有快取約 3 分鐘
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import pickle
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import review_rules_study as R  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tactics as T  # noqa: E402
from daily_zone_study import DESIGN_START, _half  # noqa: E402
from market_data import load as _load  # noqa: E402

WS = (10, 20, 30, 40)
LAST = 120                                                                       # 11:00 前收完的那根
_PRE: dict = {}                                                                  # 每天之前的最後 45 根收盤（每個行程、每檔換一次）


def mas(pre: list, closes: list) -> dict:
    """{期數: 當天每根收盤時的均線}；根數不夠是 None。"""
    c, o = pre + closes, len(pre)
    return {w: [sum(c[o + i - w + 1:o + i + 1]) / w if o + i + 1 >= w else None for i in range(len(closes))] for w in WS}


def bear(m: dict, i: int) -> bool:
    return m[10][i] < m[20][i] < m[30][i] < m[40][i]


def bull(m: dict, i: int) -> bool:
    return m[10][i] > m[20][i] > m[30][i] > m[40][i]


def below_all(m: dict, p: float, i: int) -> bool:
    return all(p < m[w][i] for w in WS)


def armed(m: list, bars: list, i0: int) -> list:
    """出場用的均線：i0 起要先收在均線下面過一次才生效，免得進場就在線上、馬上被洗掉。"""
    out, on = [None] * len(bars), False
    for i in range(i0, len(bars)):
        out[i] = m[i] if on else None
        on = on or bars[i].close < m[i]
    return out


def feat(m: dict, bars: list, i: int) -> dict:
    p = bars[i].close
    v = [m[w][i] for w in WS]
    j = max(range(i + 1), key=lambda k: bars[k].high)
    turn = {w: any(bars[k].high >= m[w][k] for k in range(max(0, i - 2), i + 1)) and p < m[w][i] for w in WS}
    return {"p": p, "v": v, "turn": turn, "s40": m[40][i] / (m[40][i - 6] if i >= 6 else m[40][0]) - 1, "j": j}


def day(c, zs) -> dict:
    pre = _PRE.get(c.day)
    bars = c.bars
    if not pre or len(pre) < 45 or len(bars) < 20:
        return {}
    m = mas(pre, [b.close for b in bars])
    out: dict = {"blind": Z.net_ret(bars[1].open, bars[-1].close, -1)}
    e = B.second_entry(c, zs)
    t = T.trade(c, e) if e else None
    if t:
        i, k = t["i_sig"], t["i_e"]
        out.update(second=t["ret"], stop=t["why"] == "stop", f=feat(m, bars, i))
        for w in WS:
            out[f"x{w}"] = Z.net_ret(t["entry"], Z.run_exit(bars, k, -1, t["stop"], None, "trail", ma10=armed(m[w], bars, k))[0], -1)
        al = [None] * len(bars)                                                  # 四條轉成多頭排列、又收在全部上面才出
        for q in range(k, len(bars)):
            if bull(m, q) and bars[q].close > m[10][q]:
                al[q] = -1.0
        out["xbull"] = Z.net_ret(t["entry"], Z.run_exit(bars, k, -1, t["stop"], None, "trail", ma10=al)[0], -1)
        for nm, ok in (("wbelow", lambda q: below_all(m, bars[q].close, q)), ("wbear", lambda q: bear(m, q) and bars[q].close < m[10][q])):
            for q in range(i, len(bars) - 1):                                    # 等均線確認才進；等的時候碰到停損就放棄
                if I.minute_of(bars[q]) + 5 > LAST or (q > i and bars[q].high >= t["stop"]):
                    break
                if ok(q):
                    if bars[q + 1].open < t["stop"]:
                        out[nm] = Z.net_ret(bars[q + 1].open, Z.run_exit(bars, q + 1, -1, t["stop"], None, "hold")[0], -1)
                    break
    for nm, ok in (("abear", lambda q: bear(m, q) and not bear(m, q - 1) and bars[q].close < m[10][q]),
                   ("a40", lambda q: bars[q].close < m[40][q] and bars[q - 1].close >= m[40][q - 1]),
                   ("a20", lambda q: bear(m, q) and bars[q].high >= m[20][q] and bars[q].close < m[20][q])):
        for q in range(3, len(bars) - 1):                                        # 不看區間：09:15 收完的那根之後，第一次出現就空，停損當天最高
            if I.minute_of(bars[q]) + 5 > LAST:
                break
            if ok(q):
                st = I.ceil_tick(max(b.high for b in bars[:q + 1])) + I.tick(max(b.high for b in bars[:q + 1]))
                if bars[q + 1].open < st:
                    out[nm] = Z.net_ret(bars[q + 1].open, Z.run_exit(bars, q + 1, -1, st, None, "hold")[0], -1)
                break
    return out


def one(job: tuple) -> list:
    raw = _load(job[0])
    L.load = lambda p: raw if p == job[0] else _load(p)                          # 同一個檔不要讀兩次
    _PRE.clear()
    cl: list = []
    cur = None
    for b in raw:
        if not 0 <= I.minute_of(b) < I.CONT_END:
            continue
        d = b.time(8).date()
        if d != cur:
            _PRE[d], cur = cl[-45:], d
        cl.append(b.close)
    return L.collect_one(job)


def collect(end: dt.date, jobs: int = 2) -> list:
    by: dict = {}
    for d, s in B.load_universe(f"{B.ROOT}/data/universe/pit_lists.csv", "A"):
        by.setdefault(s, set()).add(d)
    todo = []
    for s, ds in sorted(by.items()):
        a, b = f"{B.ROOT}/data/raw/sj5m/{s}_5m_sj.json", f"{B.ROOT}/data/raw/daily5y/{s}_1d_5y.json"
        if os.path.exists(a) and os.path.exists(b):
            todo.append((a, b, s, end, ds, day))
    with Pool(jobs) as p:
        rs = [r for x in p.imap_unordered(one, todo, chunksize=4) for r in x]
    return sorted((r for r in rs if r["r"]), key=lambda r: (r["day"], r["sym"]))


def _d(f: dict, w: int) -> float:
    return f["p"] / f["v"][WS.index(w)] - 1


FILTERS = [
    ("四條空頭排列（10＜20＜30＜40）", lambda f: f["v"][0] < f["v"][1] < f["v"][2] < f["v"][3]),
    ("四條多頭排列（10＞20＞30＞40）", lambda f: f["v"][0] > f["v"][1] > f["v"][2] > f["v"][3]),
    ("收在四條全部下面", lambda f: f["p"] < min(f["v"])),
    ("收在四條全部上面", lambda f: f["p"] > max(f["v"])),
    ("收在 40 均下面", lambda f: _d(f, 40) < 0),
    ("40 均往下（和 30 分鐘前比）", lambda f: f["s40"] < 0),
    ("10 均在 20 均下面", lambda f: f["v"][0] < f["v"][1]),
    ("反彈碰 20 均就轉下（近 3 根碰到、收在下面）", lambda f: f["turn"][20]),
    ("反彈碰 40 均就轉下", lambda f: f["turn"][40]),
    ("四條糾結（最高最低差 0.5% 以內）", lambda f: max(f["v"]) / min(f["v"]) - 1 <= .005),
    ("比 40 均高 2% 以上", lambda f: _d(f, 40) >= .02),
    ("比 40 均低 2% 以上", lambda f: _d(f, 40) <= -.02),
]

CONCLUSION = ("**結論（2026-12-23）**：順著均線空沒有提升，方向反而相反。40 均往下、四條空頭排列時的二攻沒有優勢，40 均沒往下時較好，但差的 t 只有 −2.4～−2.6，"
              "看了 22 條，還不到約 3 的門檻，只能當線索。均線出場全部比抱到 13:20 差（t −4 以下）；等均線確認才進會少賺（好的那批本來就會往下，等到時價位已經差了）；只看均線空是負的。正式規則不改。")


def pts(rs: list, k: str) -> list:
    return [(r["day"], r["r"][k]) for r in rs if k in r["r"]]


def pair(rs: list, k: str) -> tuple:
    return R.stat([(r["day"], r["r"][k] - r["r"]["second"]) for r in rs if k in r["r"] and "second" in r["r"]])


def halves(rs: list, fn) -> str:
    """每半年：符合減不符合。"""
    o = []
    for h in sorted({_half(r["day"]) for r in rs}, key=lambda x: (x[:4], x[4] != "上")):
        x = [r for r in rs if _half(r["day"]) == h]
        a, b = [r["r"]["second"] for r in x if fn(r["r"]["f"])], [r["r"]["second"] for r in x if not fn(r["r"]["f"])]
        o.append(f"{(sum(a) / len(a) - sum(b) / len(b)) * 100:+.1f}" if min(len(a), len(b)) >= 10 else "—")
    return "／".join(o)


def ftable(rs: list) -> list[str]:
    o = ["| 訊號那根收盤時 | 符合：每筆淨 | 被停損 | 不符合：每筆淨 | 被停損 | 差（t） | 每半年的差（%） |", "|---" * 7 + "|"]
    st = lambda x: f"{sum(r['r']['stop'] for r in x) / len(x):.0%}" if x else "—"    # noqa: E731
    for nm, fn in FILTERS:
        a, b = [r for r in rs if fn(r["r"]["f"])], [r for r in rs if not fn(r["r"]["f"])]
        d = R.diff_t(pts(a, "second"), pts(b, "second")) if min(len(a), len(b)) >= 10 else (0, 0)
        o.append(f"| {nm} | {R.fmt(R.stat(pts(a, 'second')))} | {st(a)} | {R.fmt(R.stat(pts(b, 'second')))} | {st(b)} | {d[0]:+.2%}（{d[1]:.1f}） | {halves(rs, fn)} |")
    return o + [""]


def report(rows: list) -> str:
    al = [r for r in rows if r["prev"] >= .03 and not r["trap"]]
    s = [r for r in al if "second" in r["r"]]
    lim = [r for r in s if r["prev"] >= .095]
    ds = sorted(r["day"] for r in al)
    o = ["# 5 分 K 四條均線（10／20／30／40）能不能提升期望值", "", f"期間 {ds[0]}～{ds[-1]}，{len({r['sym'] for r in al})} 檔、{len(al)} 個股票日；二攻 {len(s)} 筆。規則見 `tools/ma_study.py` 開頭。t 以日期分群。",
         f"一次看了 {len(FILTERS)} 個濾網＋5 種出場＋2 種等確認＋3 種單獨用，單一條要 t 絕對值約 3 才算數。", "",
         f"**原本（不看均線）**：{R.fmt(R.stat(pts(s, 'second')))}；其中昨天漲停 {R.fmt(R.stat(pts(lim, 'second')))}", "", CONCLUSION, "", "## ① 當進場濾網", ""] + ftable(s)
    o += ["### 只看昨天漲停的", ""] + ftable(lim)
    o += ["## ② 改用均線出場（進場、停損不變）", "", "| 出場 | 每筆淨 | 比原本多（t） | 漲停組每筆淨 | 漲停組比原本多（t） |", "|---" * 5 + "|"]
    for k, nm in [("second", "原本：抱到 13:20")] + [(f"x{w}", f"跌破過 {w} 均之後，又收回 {w} 均上面就出") for w in WS] + [("xbull", "四條轉多頭排列、又收在上面才出")]:
        p, q = pair(s, k), pair(lim, k)
        o.append(f"| {nm} | {R.fmt(R.stat(pts(s, k)))} | {p[1]:+.2%}（{p[2]:.1f}） | {R.fmt(R.stat(pts(lim, k)))} | {q[1]:+.2%}（{q[2]:.1f}） |")
    o += ["", "## ③ 二攻出來後，等均線確認才進（11:00 前）", "", "| 等什麼 | 等到的：每筆淨 | 同一批照原本進 | 等的比原本多（t） | 沒等到的照原本進 |", "|---" * 5 + "|"]
    for k, nm in (("wbelow", "收在四條全部下面"), ("wbear", "四條空頭排列、收在 10 均下面")):
        g, n = [r for r in s if k in r["r"]], [r for r in s if k not in r["r"]]
        p = pair(g, k)
        o.append(f"| {nm} | {R.fmt(R.stat(pts(g, k)))} | {R.fmt(R.stat(pts(g, 'second')))} | {p[1]:+.2%}（{p[2]:.1f}） | {R.fmt(R.stat(pts(n, 'second')))} |")
    o += ["", "## ④ 不看區間，只用均線空（09:20～11:00 第一次出現，停損當天最高）", "", "| 進場 | 每筆淨 | 2026-09-20 以前 | 昨天漲停 |", "|---|---|---|---|"]
    for k, nm in (("blind", "對照：09:05 盲空、不停損"), ("abear", "四條剛轉成空頭排列"), ("a40", "剛跌破 40 均"), ("a20", "空頭排列中，反彈碰 20 均又收在下面")):
        o.append(f"| {nm} | {R.fmt(R.stat(pts(al, k)))} | {R.fmt(R.stat(pts([r for r in al if r['day'] < DESIGN_START], k)))} | {R.fmt(R.stat(pts([r for r in al if r['prev'] >= .095], k)))} |")
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--cache", default=f"{B.ROOT}/data/raw/ma_rows.pkl")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if not os.path.exists(a.cache):
        rows = collect(dt.date.fromisoformat(a.end))
        with open(a.cache, "wb") as f:
            pickle.dump(rows, f)
    with open(a.cache, "rb") as f:
        rows = pickle.load(f)
    t = report(rows)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)


if __name__ == "__main__":
    main()

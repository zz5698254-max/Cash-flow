"""銅期貨（COMEX，HG）現在進場的期望值（使用者 12/31 晚上問；當天美國宣布精煉銅關稅，銅急漲約 12%）。

看成績以前寫死的：
  進場＝那天收盤；抱 1／5／20／60 個交易日，收盤出；做多報酬，做空就是反號；成本另外扣（COST）
  A 平常任何一天  B 單日漲 ≥5% 的隔天起（20 天內只算第一次）  C 單日漲 ≥4 倍標準差（前 60 天），銅自己
  D 同 C，換成 13 種商品期貨一起看（樣本才夠），t 以日期分群  E 位置像現在：離一年最高收盤 5%～15%、又在 250 日均上下 5% 內
  月底最後 3 個、月初前 2 個交易日的跳動可能是連續月換約造成的，不算事件
  要說有優勢：|t| 約 3，而且前後兩段同方向；其他只算線索
  資料：Yahoo 連續近月（沒有還原換約），只用收盤；CPER（銅 ETF，含換倉成本）當對照
  python tools/copper_study.py --fetch --out validation/2026-12-31_銅期貨急漲後進場.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import statistics as st
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(ROOT, "data", "raw", "index")
ALL = ["HG=F", "GC=F", "SI=F", "PL=F", "PA=F", "CL=F", "NG=F", "ZC=F", "ZW=F", "ZS=F", "KC=F", "SB=F", "CT=F"]
H = (1, 5, 20, 60)
COST = .0003                                                                    # 來回：進出各滑 1 檔加手續費，約 HG 一口 0.03%
CUT = dt.date(2014, 1, 1)


def path(s: str) -> str:
    return os.path.join(DIR, s.replace("=", "_") + "_1d_max.json")


def fetch() -> None:
    os.makedirs(DIR, exist_ok=True)
    for s in ALL + ["CPER"]:
        u = f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?period1=946684800&period2={int(time.time())}&interval=1d"
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
            d = r.read()
        with open(path(s), "wb") as f:
            f.write(d)
        time.sleep(.4)


def load(s: str) -> list:
    """[(日期, 收盤)]；開高低是 0 的（今天還沒收）不要。"""
    with open(path(s), encoding="utf-8") as f:
        r = json.load(f)["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    return [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date(), c) for t, o, c in zip(r["timestamp"], q["open"], q["close"]) if o and c and c > 0]


def roll(B: list, i: int) -> bool:
    """月底最後 3 個、月初前 2 個交易日。"""
    m = lambda j: B[j][0].month if 0 <= j < len(B) else None                    # noqa: E731
    return any(m(i + k) not in (m(i), None) for k in (1, 2, 3)) or any(m(i - k) not in (m(i), None) for k in (1, 2))


def events(B: list, pct: float | None = None, sig: float | None = None, gap: int = 20) -> list:
    out, last = [], -10 ** 9
    r = [0.] + [B[i][1] / B[i - 1][1] - 1 for i in range(1, len(B))]
    for i in range(61, len(B)):
        if (pct and r[i] >= pct or sig and r[i] >= sig * st.pstdev(r[i - 60:i])) and not roll(B, i) and i - last >= gap:
            out.append(i)
            last = i
    return out


def fwd(B: list, i: int, h: int) -> float | None:
    return B[i + h][1] / B[i][1] - 1 if i + h < len(B) else None


def stat(P: list) -> tuple:
    """P＝[(日期, 報酬)]，同一天先平均。(筆數, 平均, t)"""
    g: dict = {}
    for d, x in P:
        g.setdefault(d, []).append(x)
    m = [sum(v) / len(v) for v in g.values()]
    return len(P), sum(x for _, x in P) / len(P), (st.mean(m) / (st.stdev(m) / len(m) ** .5) if len(m) > 2 else 0.)


def cells(P: dict, over: bool = False) -> str:
    """over＝每天都算、會重疊：t 用不重疊的筆數（筆數 ÷ h）。"""
    o = []
    for h in H:
        x = P[h]
        if len(x) < 3:
            o.append("—")
            continue
        n, m, t = stat(x)
        o.append(f"{m:+.2%}（t {t / (h ** .5 if over else 1):.1f}；漲 {sum(v > 0 for _, v in x) / n:.0%}）")
    return " | ".join(o)


def pick(B: list, idx: list) -> dict:
    return {h: [(B[i][0], f) for i in idx if (f := fwd(B, i, h)) is not None] for h in H}


def like(B: list) -> list:
    return [i for i in range(250, len(B)) if .85 <= B[i][1] / max(c for _, c in B[i - 249:i + 1]) <= .95 and abs(B[i][1] / (sum(c for _, c in B[i - 249:i + 1]) / 250) - 1) <= .05]


def report() -> str:
    D = {s: load(s) for s in ALL}
    B = D["HG=F"]
    hd = ["| | 次數 | 抱 1 天 | 抱 5 天 | 抱 20 天 | 抱 60 天 |", "|---|---|---|---|---|---|"]
    o = [f"資料 {B[0][0]}～{B[-1][0]}。都是**做多**、沒扣成本（來回約 {COST:.2%}）；做空反號。", ""] + hd
    row = lambda n, idx, P, ov=False: f"| {n} | {idx} | {cells(P, ov)} |"        # noqa: E731
    a = list(range(61, len(B)))
    o.append(row("A 平常任何一天", len(a), pick(B, a), True))
    for n, idx in (("B 單日漲 ≥5%", events(B, .05)), ("C 單日漲 ≥4 倍標準差", events(B, None, 4))):
        o.append(row(n, len(idx), pick(B, idx)))
        for m, k in (("　2013 以前", [i for i in idx if B[i][0] < CUT]), ("　2014 以後", [i for i in idx if B[i][0] >= CUT])):
            o.append(row(m, len(k), pick(B, k)))
    P: dict = {h: [] for h in H}
    n = 0
    for s in ALL:
        e = events(D[s], None, 4)
        n += len(e)
        for h, v in pick(D[s], e).items():
            P[h] += v
    o.append(row("D 13 種商品，單日漲 ≥4 倍標準差", n, P))
    for m, f in (("　2013 以前", lambda d: d < CUT), ("　2014 以後", lambda d: d >= CUT)):
        o.append(row(m, "", {h: [x for x in v if f(x[0])] for h, v in P.items()}))
    e = like(B)
    o.append(row("E 位置像現在", len(e), pick(B, e), True))
    c = load("CPER")
    o.append(row("對照：CPER 平常任何一天（2011 起，含換倉）", len(c) - 61, pick(c, list(range(61, len(c)))), True))
    o += ["", "## 銅單日漲 ≥5% 的每一次", "", "| 日期 | 當天 | 之後 1 天 | 5 天 | 20 天 | 60 天 | 20 天內收盤最多虧（做多／做空） |", "|---" * 7 + "|"]
    for i in events(B, .05):
        w = [B[j][1] / B[i][1] - 1 for j in range(i + 1, min(len(B), i + 21))]
        o.append(f"| {B[i][0]} | {B[i][1] / B[i - 1][1] - 1:+.1%} | " + " | ".join("—" if (f := fwd(B, i, h)) is None else f"{f:+.1%}" for h in H) + f" | {min(w + [0]):+.1%}／{-max(w + [0]):+.1%} |")
    sd = {h: st.pstdev([x for _, x in pick(B, a)[h]]) for h in H}
    o += ["", "平常每抱一段的起伏（標準差）：" + "、".join(f"{h} 天 {sd[h]:.1%}" for h in H)]
    return "\n".join(o) + "\n"


HEAD = """# 銅期貨急漲後進場

產生：`python tools/copper_study.py --fetch --out validation/2026-12-31_銅期貨急漲後進場.md`（資料 `data/raw/index/*_1d_max.json` 不進 git，`--fetch` 重抓）

## 結論（12/31 晚上）

背景：美國 12/31（台灣時間）宣布 2027-01-01 起對精煉銅課 15% 關稅、2028 年 30%（[首爾經濟日報](https://en.sedaily.com/world/2026/12/31/copper-futures-surge-18-percent-as-trump-imposes-15-percent)、[globaleye24](https://globaleye24.com/news/us-imposes-15-pct-tariff-on-refined-copper-sending-prices-surging-7725)）。3 月合約 5.4795 → 6.1245（17:04，約 +12%），盤中一度約 +18%。

1. **急漲之後追多，沒有正期望值的依據**：銅單日漲 5% 以上 20 次，抱 1／5／20 天平均 −1.09%／−1.46%／−2.05%，t 只有 −0.7～−1.5。
2. **放空也不算有優勢**：同一批反過來是正的，但沒到 t 3；13 種商品 129 次急漲，抱 20 天 −0.76%（t −0.6），沒有明顯方向。
3. 平常任何一天做多，抱 20 天 +0.84%（t 2.0），但是沒還原換約；含換倉成本的 CPER 只有 +0.29%（t 0.6）。
4. 最像的前例 2025-07-08（宣布銅關稅，+13.3%）：20 天後 −22.7%，因為 7/31 精煉銅被排除在外、一天跌 22.3%。只有一次，不能當機率。
5. 不能說的：這次的漲幅是美國和其他地方的價差，由政策決定，歷史價格估不出來；用的是收盤價，沒有測停損和盤中進場。

"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.fetch:
        fetch()
    t = report()
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(HEAD + t)
    sys.stdout.reconfigure(encoding="utf-8")
    print(t)


if __name__ == "__main__":
    main()

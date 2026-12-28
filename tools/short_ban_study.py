"""限空令有沒有影響二攻做空的期望值、平盤下的訊號過濾掉划不划算（使用者 12/29）。

限空令期間（validation/2026-12-29_限空令.md 有來源；平盤下禁空有幾檔用證交所每天的名單 TWT92U 對過）：
  2020-04-01～06-08、2022-10-24～2023-02-23、2026-11-20：**前一天收盤跌 3.5% 以上**的隔天才不能在平盤下空
  2022-10-03～10-21、2025-04-07～05-23、2026-11-09～11-19：只縮借券額度、提高融券保證金，平盤下照樣可以空
  2026-11-23 起：全部股票都不能在平盤以下空（2015 年以來第一次）
這個打法只做昨天漲 3% 以上的，所以前兩種從來沒有直接擋到任何一筆；只有第三種會。

  ① 期間內和期間外的期望值差多少；期間前後各 60 個交易日、平常振幅也大的日子當對照（限空令都在大跌之後，不能只和全部比）
  ② 用進場價在平盤（昨收）以上／以下分開看：全面禁空時只剩平盤以上的，剩下的好不好、少掉多少（看過全部和主打那組的總平均之後才寫這支，其他切法沒先看）
  ③ 平盤下的訊號被擋掉以後，有沒有別的做法：訊號後把單掛在平盤價等到 11:00、同一檔後來又在平盤上出訊號再做
  沒抽過的訊號、2 折成本，扣滑價＝進出各滑半檔；t 以日期分群。拿掉停券、暫停先賣後買、不能融券的（margin_study.nox）。
  python tools/short_ban_study.py --out validation/2026-12-29_限空令.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import margin_study as G  # noqa: E402
import multi_signal_study as MS  # noqa: E402

I, T, R = G.I, G.T, G.R
from intraday import ceil_tick, tick  # noqa: E402

D = dt.date
BANS = [("2020（跌 3.5% 的隔天）", D(2020, 4, 1), D(2020, 6, 8)), ("2022-10～2023-02（縮借券；10/24 起加跌 3.5% 的隔天）", D(2022, 10, 3), D(2023, 2, 23)),
        ("2025-04～05（只縮借券、提高保證金）", D(2025, 4, 7), D(2025, 5, 23)), ("2026-11-09～11-20（縮借券；11/20 加跌 3.5% 的隔天）", D(2026, 11, 9), D(2026, 11, 20)),
        ("2026-11-23 起（全面平盤下禁空）", D(2026, 11, 23), D(2099, 1, 1))]
END_1100 = 120                                                                   # 11:00＝開盤後第 120 分鐘


def which(day: dt.date) -> int | None:
    return next((k for k, (_, a, b) in enumerate(BANS) if a <= day <= b), None)


def short(bars: list, i: int, px: float, st: float) -> tuple:
    """第 i 根以 px 空，停損 st（碰到就出，跳空用開盤價；進場那根也算），13:20 那根收盤出。bars＝[第幾根, 開, 高, 低, 收, 量]。回傳（報酬 2 折, 有沒有停損, 出場價）。"""
    ex, stop = bars[-1][4], False
    for j in range(i, len(bars)):
        b = bars[j]
        if j > i and b[1] >= st or b[2] >= st - 1e-9:
            ex, stop = b[1] if j > i and b[1] >= st else st, True
            break
        if b[0] * 5 >= 260:
            ex = b[4]
            break
    return (px - ex - .001425 * .2 * (px + ex) - .0015 * px) / px, stop, ex


def rest_at_par(bars: list, i: int, pc: float, st: float) -> tuple | None:
    """訊號後（第 i 根起）把空單掛在平盤價，11:00 前最高超過平盤 1 檔才算成交（開在平盤以上就用開盤價）；停損同原訊號。沒成交回 None。"""
    for j in range(i, len(bars)):
        b = bars[j]
        if b[0] * 5 >= END_1100:
            return None
        px = max(b[1], ceil_tick(pc))
        if px >= st:
            return None
        if b[1] >= pc or b[2] >= ceil_tick(pc) + tick(pc) - 1e-9:
            return (*short(bars, j, px, st), px)
    return None


def later(v: dict) -> tuple | None:
    """第一個訊號在平盤下、被過濾之後，同一檔 11:00 前下一個進場價在平盤以上的二攻。"""
    t0 = int(dt.datetime.combine(v["day"], dt.time(9), dt.timezone(dt.timedelta(hours=8))).timestamp())
    c = types.SimpleNamespace(bars=[T.B.Bar(t0 + b[0] * 300, *b[1:6]) for b in v["d"]], prev_close=v["pc"])
    es: dict = {}
    for m in ("RH", "RN"):
        for e in MS.signals(c, v["z"], m, END_1100):
            es.setdefault(e.i_sig, e)
    for i in sorted(es):
        if i > v["i"] and i + 1 < len(v["d"]) and v["pc"] - 1e-9 <= v["d"][i + 1][1] < es[i].stop:
            px = v["d"][i + 1][1]
            return (*short(v["d"], i + 1, px, es[i].stop), px)
    return None


def load() -> list:
    P, _ = G.load()
    with open(T.S.OUT, encoding="utf-8") as f:
        seen = {r["id"] for r in json.load(f)}
    H = {(v["day"], v["sym"]): v for v in T.F.held(seen).values()}
    with open(I.IDX, encoding="utf-8") as f:
        tw = I.series(json.load(f)["^TWII"], 8)
    amp = {}
    for p in P:
        v, d = H[(p["day"], p["sym"])], p["day"]
        if d not in amp:
            q = [x for x in tw if x[0] < d][-5:]
            amp[d] = sum((x[2] - x[3]) / x[4] for x in q) / 5
        p.update(par=v["px"] >= v["pc"] - 1e-9, ban=which(d), amp=amp[d])
        if not p["par"]:
            for k, x in (("rest", rest_at_par(v["d"], v["e"], v["pc"], v["st"])), ("later", later(v))):
                p[k] = x and dict(p, r=x[0], stop=x[1], slip=(tick(x[3]) + tick(x[2])) / 2 / x[3])
    return P


def curve(g: list) -> tuple:
    """（合計, 最大回落），扣滑價，單位＝一筆的本金。"""
    by: dict = {}
    for v in g:
        by[v["day"]] = by.get(v["day"], 0) + I.NET(v)
    s = top = dd = 0.0
    for d in sorted(by):
        s += by[d]
        top = max(top, s)
        dd = min(dd, s - top)
    return s, dd


HD = ["", "| | 每筆（t） | 扣滑價 | 賠錢 | 停損 |", "|---|---|---|---|---|"]


def row(nm: str, g: list) -> str:
    if not g:
        return f"| {nm} | 0 筆 | | | |"
    if len(g) < 20:
        return f"| {nm} | {len(g)} 筆 {sum(v['r'] for v in g) / len(g):+.2%}（太少，不能看） | {sum(map(I.NET, g)) / len(g):+.2%} | {sum(v['r'] < 0 for v in g) / len(g):.0%} | {sum(v['stop'] for v in g) / len(g):.0%} |"
    return f"| {nm} | {I.cell(g)} | {I.cell(g, I.NET).split(' ', 2)[-1]} | {sum(v['r'] < 0 for v in g) / len(g):.0%} | {sum(v['stop'] for v in g) / len(g):.0%} |"


def near_days(days: list, a: dt.date, b: dt.date, n: int = 60) -> set:
    """期間前後各 n 個有訊號的日子（不含任何限空令期間）。"""
    pre, post = [d for d in days if d < a and which(d) is None][-n:], [d for d in days if d > b and which(d) is None][:n]
    return set(pre + post)


def report(P: list) -> str:
    P = [v for v in P if G.nox(v)]
    days = sorted({v["day"] for v in P})
    near = set().union(*(near_days(days, a, b) for _, a, b in BANS))
    amps = sorted(v["amp"] for v in P)
    hi = amps[len(amps) * 2 // 3]
    o = [f"資料 {days[0]}～{days[-1]}，{len(P):,} 筆二攻，主打那組 {sum(v['best'] for v in P):,} 筆（都已拿掉停券、暫停先賣後買、不能融券的）。"]
    for w, S in (("全部二攻", P), ("主打那組", [v for v in P if v["best"]])):
        inn, out = [v for v in S if v["ban"] is not None], [v for v in S if v["ban"] is None]
        o += ["", f"## ① 限空令期間：{w}"] + HD + [row("限空令期間（全部）", inn), row("其他時間", out), row("對照：期間前後各 60 個交易日", [v for v in out if v["day"] in near]), row("對照：其他時間裡大盤振幅大的三分之一", [v for v in out if v["amp"] >= hi])]
        o += [row("　" + nm, [v for v in S if v["ban"] == k]) for k, (nm, _, _) in enumerate(BANS)]
        o += ["", f"期間內減其他時間 {I.diff(inn, out)}；減前後 60 天 {I.diff(inn, [v for v in out if v['day'] in near])}；減振幅大的日子 {I.diff(inn, [v for v in out if v['amp'] >= hi])}"]
    o += ["", "## ② 進場價在平盤以上／以下"]
    for w, S in (("全部二攻", P), ("主打那組", [v for v in P if v["best"]]), ("主打以外", [v for v in P if not v["best"]]), ("昨天漲停", [v for v in P if v["lim"]]), ("昨天沒漲停", [v for v in P if not v["lim"]])):
        up, dn = [v for v in S if v["par"]], [v for v in S if not v["par"]]
        h = [I.diff([v for v in up if v["per"] == p], [v for v in dn if v["per"] == p]) for p in ("old", "recent")]
        o += ["", f"**{w}**"] + HD + [row("平盤以上（禁空時留下的）", up), row("平盤以下（過濾掉的）", dn), row("沒過濾", S), "", f"以上減以下 {I.diff(up, dn)}；2020～2024 {h[0]}、最近兩年 {h[1]}"]
    m = (days[-1] - days[0]).days / 30.44
    o += ["", "過濾前後，一筆放一樣多錢：", "", "| | 一個月幾筆 | 每筆扣滑價 | 一個月合計 | 最大回落 |", "|---|---|---|---|---|"]
    for w, S in (("全部二攻，沒過濾", P), ("全部二攻，只做平盤以上", [v for v in P if v["par"]]), ("主打那組，沒過濾", [v for v in P if v["best"]]), ("主打那組，只做平盤以上", [v for v in P if v["best"] and v["par"]])):
        s, dd = curve(S)
        o.append(f"| {w} | {len(S) / m:.0f} | {s / len(S):+.2%} | {s / m:+.1%} | {dd:.0%} |")
    dn = [v for v in P if not v["par"]]
    o += ["", "## ③ 平盤下的訊號被擋掉，換別的做法"] + HD
    for w, S in (("全部", dn), ("主打", [v for v in dn if v["best"]])):
        a, b = [v["rest"] for v in S if v["rest"]], [v["later"] for v in S if v["later"]]
        o += [row(f"{w}：原本直接空（禁空時做不到）", S), row(f"{w}：掛平盤價等到 11:00，成交 {len(a) / len(S):.0%}", a), row(f"{w}：等同一檔又在平盤上出訊號", b)]
    f = [v for v in P if v["ban"] == 4]
    o += ["", f"## 這次全面禁空到目前為止（{BANS[4][1]}～{days[-1]}）"] + HD + [row("平盤以上", [v for v in f if v["par"]]), row("平盤以下", [v for v in f if not v["par"]]), row("主打，平盤以上", [v for v in f if v["par"] and v["best"]]), row("主打，平盤以下", [v for v in f if not v["par"] and v["best"]])]
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t = report(load())
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(HEAD + t)
    sys.stdout.reconfigure(encoding="utf-8")
    print(t)


HEAD = """# 限空令對二攻做空的影響

產生：`python tools/short_ban_study.py --out validation/2026-12-29_限空令.md`

## 結論（12/29）

1. **限空令沒有讓這個打法變差**：主打那組在限空令期間 73 筆 +1.06%，其他時間 1,200 筆 +0.55%（差 t 1.3，分不出高下）。和期間前後 60 個交易日、大盤振幅大的日子比也一樣，只能說「沒有變差」，不能說限空令期間比較好。
2. **以前幾次沒有直接擋到過任何一筆**：2020、2022～2023、2026/11/20 限制的是前一天跌 3.5% 以上的股票，這個打法只做昨天漲 3% 以上的；2025 年只縮借券額度、提高融券保證金。只有 2026/11/23 起的全面禁空會擋到。
3. **過濾平盤下的訊號，主打那組影響很小**：1,273 筆裡只有 159 筆在平盤下（12%），留下的 1,114 筆 +0.58%，和沒過濾一樣；一個月從 16 筆變 14 筆。
4. **主打以外的本來就不該做**：平盤下的 2,785 筆扣滑價 −0.11%（t −2.0）。全部二攻平盤以上 +0.47%、以下 +0.16%（差 t 3.6，兩段時間同方向），差別大半來自主打那組幾乎都在平盤以上，不是新的條件。
5. **被擋掉的不要改成掛平盤價等**：11:00 前成交 25%，成交的 −0.14%（扣滑價 −0.38%，t −4.2），停損率 46%。等同一檔又在平盤上出訊號 151 筆 +0.11%，扣滑價也是負的。所以看盤頁過濾掉以後，那一檔當天不再找。
6. 這次全面禁空到 12/18 只有 4 週，平盤以上的主打 12 筆，看不出影響，要繼續累積。

## 限空令是什麼、什麼時候（已查證）

| 期間 | 內容 | 擋得到這個打法嗎 |
|---|---|---|
| 2020-03-19～06-09 | 借券額度 30%→10%；跌 3.5% 以上的隔天不能在平盤下空 | 不會（昨天漲 3% 以上的才做） |
| 2022-10-01～2023-02-23 | 借券額度 30%→20%→10%、融券保證金 90%→100%→120%；10/24 起加「跌 3.5% 的隔天」 | 不會 |
| 2025-04-07～05-25 | 借券額度 →3%、融券保證金 →130% | 不會 |
| 2026-11-09 | 借券額度 →3%、融券保證金 →130% | 不會 |
| 2026-11-20 | 借券額度 →1%；加「跌 3.5% 的隔天」 | 不會 |
| **2026-11-23 起** | **全部上市櫃股票不能在平盤（前一天收盤）以下融券、借券賣出**；保證金 →150%。沒有公布結束日期 | **會** |

- 來源：[中央社 2026-11-21](https://www.cna.com.tw/news/afe/202611210127.aspx)、[經理人（歷次整理）](https://www.managertoday.com.tw/articles/view/73308)、[TVBS（11/23 起的規則）](https://news.tvbs.com.tw/money/4046794)、[中央社 2025-05-23 解除](https://www.cna.com.tw/news/afe/202505230285.aspx)、[中時 2023-02-24 解除](https://wantrich.chinatimes.com/news/20230224900203-420501)。
- 用證交所每天的「平盤下得融(借)券賣出之證券名單」（TWT92U）對過：2026-11-23 一般股票 1,000 檔全部禁止平盤下；2026-12-29 還是 1,001 檔全部禁止；2026-11-19 只有 2 檔、2026-10-29 只有 1 檔（前一天跌停的）。
- 當沖先賣後買算不算：[nStock](https://www.nstock.tw/author/article?id=2484) 寫「同樣適用」；經理人、TVBS 引用 11/20 公告，寫的是「平盤下先賣、當天沒買回的，不能改成融券或借券」。說法不一致，看盤頁照使用者說的「平盤以下不能空」處理，實際以券商為準。

## 數字

"""

if __name__ == "__main__":
    main()

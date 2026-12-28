"""從期貨高人的規則找靈感，初步掃一遍主打那組（上方區間＋還在 40 均上面、停損沒超過漲停）能不能再好一點（使用者 12/28）。

看成績以前寫死的 8 題，每題一種切法；都用沒抽過的訊號、2 折成本，t 以日期分群。看了 8 題，單題要 t 約 3、兩段時間同方向才算數，其他只是要不要往下做的線索。
  ① 大盤穩不穩（H-31）：加權前 5 天平均日振幅，用 2020～2024 的三分位切
  ② 大盤位置：加權昨收在 20 日均上面／下面
  ③ 昨晚美股（H-20、19.25）：費半最近一個交易日 ≥+1%／中間／≤−1%
  ④ 事件（H-15）：台指期結算日（每月第三個週三）、星期一
  ⑤ 跳動檔位（1.11 獲利看 % 不看股價）：一檔占股價 ≤0.15%／0.15～0.3%／>0.3%，扣掉進出各滑半檔
  ⑥ 掛單等價位、不追（19.10）：訊號後掛在當下價位，15 分鐘內最高超過 1 檔才算成交；等不到就市價空，或不做
  ⑦ 先寫最多虧多少再寫部位（1.23）：每筆一樣多錢 vs 每筆停損虧一樣多錢（最多 2 倍）
  ⑧ 短單處理好才升級（1.9、19.21）：13:20 還賺錢的留到隔天開盤，多扣一般證交稅 0.15%、沒算借券費和除息
  python tools/idea_scan_study.py --out validation/2026-12-28_高人靈感初步掃描.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import two_bar_study as T  # noqa: E402

B, F, H, R, S = T.B, T.F, T.H, T.R, T.S
from intraday import tick  # noqa: E402

IDX = f"{B.ROOT}/data/raw/index/twii_sox_1d_10y.json"


def third_wed(d: dt.date) -> bool:
    return d.weekday() == 2 and 15 <= d.day <= 21


def series(rows: list, tz: int) -> list:
    return [(dt.datetime.fromtimestamp(r[0], dt.timezone(dt.timedelta(hours=tz))).date(), *r[1:]) for r in rows]


def market(tw: list, sox: list, day: dt.date) -> dict:
    """day 開盤前就知道的：加權前 5 天平均振幅、離 20 日均、費半最近一晚漲跌（比加權上一個交易日還舊就不算）。"""
    p = [x for x in tw if x[0] < day][-20:]
    u = [x for x in sox if x[0] < day][-2:]
    return {"amp": sum((x[2] - x[3]) / x[4] for x in p[-5:]) / 5, "ma": p[-1][4] / (sum(x[4] for x in p) / 20) - 1, "sox": u[1][4] / u[0][4] - 1 if u[1][0] >= p[-1][0] else None}


def limit(v: dict, wait: int = 3) -> tuple:
    """(掛在當下價位有沒有成交, 沒成交時改市價空的價位)。"""
    e, px = v["e"], v["px"]
    if max(b[2] for b in v["d"][e:e + wait]) >= px + tick(px) - 1e-9:
        return True, px
    return False, v["d"][min(e + wait, v["x"])][1]


def load() -> list:
    with open(S.OUT, encoding="utf-8") as f:
        seen = {r["id"] for r in json.load(f)}
    with open(IDX, encoding="utf-8") as f:
        j = json.load(f)
    tw, sox, mk, daily, out = series(j["^TWII"], 8), series(j["^SOX"], -5), {}, {}, []
    for v in F.held(seen).values():
        best = v["up"] and v["pos"] == 2 and not v["b"]["over"]
        d, old = v["day"], v["day"] <= H.END
        if d not in mk:
            mk[d] = market(tw, sox, d)
        nx = None
        if best and v["why"] != "stop" and not T.at_limit(v["d"][-1][4], v["pc"]):
            q = f"{H.DAILY if old else B.ROOT + '/data/raw/daily5y'}/{v['sym']}_1d_5y.json"
            if q not in daily:
                daily[q] = [b for b in T.load(q) if b.volume > 0]
            nx = next((b.open / a.close for a, b in zip(daily[q], daily[q][1:]) if a.time(8).date() == d), None)
        tk = tick(v["px"]) / v["px"]
        out.append({**mk[d], "best": best, "early": max(b[1] for b in v["k"][-5:-1]) > v["k"][-1][1], "day": d, "sym": v["sym"], "t": v["d"][v["i"]][0], "r": v["r2"], "per": "old" if old else "recent", "tk": tk, "slip": (tick(v["px"]) + tick(v["ex"])) / 2 / v["px"], "stop": v["why"] == "stop",
                    "risk": v["st"] / v["px"] - 1, "lim": limit(v), "px": v["px"], "ex": v["ex"], "nx": None if nx is None else -(v["d"][-1][4] / v["ex"] * nx - 1) * v["ex"] / v["px"] - .0015})
    return sorted(out, key=lambda v: (v["day"], v["t"]))


def NET(v: dict) -> float:
    return v["r"] - v["slip"]


def pts(g: list, k="r") -> list:
    return [(v["day"], k(v) if callable(k) else v[k]) for v in g]


def cell(g: list, k="r") -> str:
    if len(g) < 20:
        return f"{len(g)} 筆，太少"
    s = R.stat(pts(g, k))
    return f"{s[0]:,} 筆 {s[1]:+.2%}（{s[2]:.1f}）"


def diff(a: list, b: list, k="r") -> str:
    if min(len(a), len(b)) < 20:
        return "太少"
    d, t = R.diff_t(pts(a, k), pts(b, k))
    return f"{d:+.2%}（{t:.1f}）"


def split(nm: str, G: list, sets: list, k="r") -> list:
    """第一組減最後一組。"""
    o = ["", f"### {nm}", "", "| | 每筆（t） | 停損率 |", "|---|---|---|"]
    o += [f"| {n} | {cell(g, k)} | " + (f"{sum(v['stop'] for v in g) / len(g):.0%} |" if g else "|") for n, g in sets]
    a, b = sets[0][1], sets[-1][1]
    h = [diff([v for v in a if v["per"] == p], [v for v in b if v["per"] == p], k) for p in ("old", "recent")]
    return o + ["", f"{sets[0][0]}減{sets[-1][0]}：{diff(a, b, k)}；2020～2024 {h[0]}、最近兩年 {h[1]}"]


def terc(G: list, key: str) -> tuple:
    z = sorted(v[key] for v in G if v["per"] == "old")
    return z[len(z) // 3], z[len(z) * 2 // 3]


def curve(G: list, k) -> dict:
    """每筆一樣多錢，照日期加起來：每月、最大回落、最長連虧。"""
    m, eq, top, dd, run, worst = {}, 0., 0., 0., 0, 0
    for v in G:
        x = k(v)
        m[v["day"].strftime("%Y-%m")] = m.get(v["day"].strftime("%Y-%m"), 0) + x
        eq += x
        top = max(top, eq)
        dd = max(dd, top - eq)
        run = run + 1 if x < 0 else 0
        worst = max(worst, run)
    return {"n": len(m), "pos": sum(x > 0 for x in m.values()) / len(m), "worst": min(m.values()), "dd": dd, "run": worst, "sum": eq}


def coarse(A: list) -> list:
    """看了⑤才拆的：一檔占股價多少，毛利本身有沒有差、換門檻、逐年、別的二攻是不是也這樣。"""
    G, X = [v for v in A if v["best"]], [v for v in A if not v["best"]]
    o = ["", "## ⑤ 拆開看（看了上面才切的）", "", "一檔超過股價 0.3%＝股價 100～166 元、1,000～1,666 元；兩個價位帶剛換到比較大的跳動單位。", "", "| | 沒扣滑價 | 扣進出各滑半檔 | 一檔 ≤0.3% 扣滑價 | 差（t） | 2020～2024 | 最近兩年 |", "|---" * 7 + "|"]
    for nm, g, c in (("主打那組，>0.3%", G, .003), ("主打那組，門檻改 0.25%", G, .0025), ("主打那組，門檻改 0.35%", G, .0035), ("主打以外的二攻，>0.3%", X, .003), ("全部二攻，>0.3%", A, .003)):
        a, b = [v for v in g if v["tk"] > c], [v for v in g if v["tk"] <= c]
        h = [diff([v for v in a if v["per"] == p], [v for v in b if v["per"] == p], NET) for p in ("old", "recent")]
        o.append(f"| {nm} | {cell(a)} | {cell(a, NET)} | {cell(b, NET)} | {diff(a, b, NET)} | {h[0]} | {h[1]} |")
    a, b = [v for v in G if v["tk"] > .003], [v for v in G if v["tk"] <= .003]
    o += ["", f"沒扣滑價的差：主打那組 {diff(a, b)}、全部二攻 {diff([v for v in A if v['tk'] > .003], [v for v in A if v['tk'] <= .003])}。滑價平均：>0.3% 的 {sum(v['slip'] for v in a) / len(a):.2%}，其他 {sum(v['slip'] for v in b) / len(b):.2%}。",
          "", "| 主打那組的股價 | 筆數、沒扣滑價 | 扣進出各滑半檔 |", "|---|---|---|"]
    for lo, hi in ((50, 100), (100, 167), (167, 250), (250, 500), (500, 1000), (1000, 1667), (1667, 1e9)):
        g = [v for v in G if lo <= v["px"] < hi]
        o.append(f"| {lo:,}～{'' if hi > 1e8 else format(hi, ',')} 元 | {cell(g)} | {cell(g, NET)} |")
    ys = sorted({v["day"].year for v in G})
    o += ["", "| 主打那組，每年扣滑價 | " + " | ".join(map(str, ys)) + " |", "|---" * (len(ys) + 1) + "|"]
    for nm, g in ((">0.3%", a), ("≤0.3%", b)):
        o.append(f"| {nm} | " + " | ".join(cell([v for v in g if v["day"].year == y], NET).split("（")[0] for y in ys) + " |")
    o += ["", "| 主打那組，兩條線索疊起來（扣滑價） | 每筆（t） | 2020～2024 | 最近兩年 | 每月 | 正的月份 | 最大回落 |", "|---" * 7 + "|"]
    for nm, g in (("全部", G), ("一檔 ≤0.3%", b), ("一檔 ≤0.3%，而且高點在前面（昨天的高沒過前 4 天）", [v for v in b if v["early"]]), ("一檔 ≤0.3%，昨天又創 5 天新高", [v for v in b if not v["early"]])):
        c = curve(g, NET)
        o.append(f"| {nm} | {cell(g, NET)} | " + " | ".join(cell([v for v in g if v["per"] == p], NET) for p in ("old", "recent")) + f" | {len(g) / 81:.0f} 筆 | {c['pos']:.0%} | {c['dd']:.0%} |")
    lm = lambda v, s: v["r"] if v["lim"][0] else v["r"] + (v["lim"][1] - v["px"]) / v["px"] - s * v["tk"]    # noqa: E731
    for w in (.5, 1):
        d = R.stat(pts(a, lambda v: lm(v, w) - v["r"] + w * v["tk"]))
        o += [""] * (w == .5) + [f"- >0.3% 的如果先掛在當下價位 15 分鐘、等不到再市價（市價滑 {w} 檔）：比直接市價每筆 {d[1]:+.2%}（t {d[2]:.1f}）"]
    return o


def report(A: list) -> str:
    G, net = [v for v in A if v["best"]], NET
    o = ["# 從期貨高人的規則找靈感：初步掃描", "", __doc__.split("\n\n")[1].split("\n  python")[0], "", "## 結論（12/28）", "",
         "1. **一檔占股價超過 0.3% 的不值得做**（股價 100～166 元、1,000～1,666 元）：主打那組 390 筆扣進出各滑半檔 −0.02%，其他 955 筆 +0.56%（差 t −3.2，兩段時間同方向，換 0.25%、0.35% 也一樣）；全部二攻差 t −5.9。一大半是滑價（0.39% 對 0.17%），毛利本身也比較差。只做其他的，賺的總和沒有變少，最大回落從 48% 降到 30%。",
         "2. **不要留倉**：13:20 沒停損的留到隔天開盤，每筆再少 0.61%（t −7.5），賺 2% 以上的留也一樣（−0.69%）。",
         "3. **訊號出來就做，不要等更好的價位**：掛在當下價位 15 分鐘，85% 會成交，沒成交的 15% 正好是最會跌的（+1.50%）。掛單只在跳動大的股票、市價會滑滿 1 檔時有一點用。",
         "4. 大盤穩不穩、昨晚費半、結算日、同一天幾個訊號、每筆停損虧一樣多：都沒有用，或兩段時間方向相反。大盤在 20 日均下面（t 1.4）、避開星期一（t 1.3）只是很弱的線索，不加。",
         "5. 滑價是假設（進出各半檔），不是實際成交；第 1 條要靠使用者自己的成交紀錄確認。看了 8 題，第 1 條的門檻 0.3% 是看成績以前就寫好的。", "", f"## 起點：主打那組 {cell(G)}，扣進出各滑半檔 {cell(G, net)}"]
    a, b = terc(G, "amp")
    o += split(f"① 大盤穩不穩（切在 {a:.2%}、{b:.2%}）", G, [("最不穩", [v for v in G if v["amp"] > b]), ("中間", [v for v in G if a < v["amp"] <= b]), ("最穩", [v for v in G if v["amp"] <= a])])
    o += split("② 大盤位置", G, [("20 日均上面", [v for v in G if v["ma"] >= 0]), ("20 日均下面", [v for v in G if v["ma"] < 0])])
    q = [v for v in G if v["sox"] is not None]
    o += split("③ 昨晚費半", q, [("漲 1% 以上", [v for v in q if v["sox"] >= .01]), ("中間", [v for v in q if -.01 < v["sox"] < .01]), ("跌 1% 以上", [v for v in q if v["sox"] <= -.01])])
    o += split("④ 結算日", G, [("結算日", [v for v in G if third_wed(v["day"])]), ("其他", [v for v in G if not third_wed(v["day"])])])
    o += split("④ 星期一", G, [("星期一", [v for v in G if v["day"].weekday() == 0]), ("其他", [v for v in G if v["day"].weekday()])])
    o += split("⑤ 一檔占股價多少（已扣進出各滑半檔）", G, [("≤0.15%", [v for v in G if v["tk"] <= .0015]), ("0.15～0.3%", [v for v in G if .0015 < v["tk"] <= .003]), (">0.3%", [v for v in G if v["tk"] > .003])], net)
    for w, s in (("進場市價滑半檔", .5), ("進場市價滑 1 檔", 1)):
        mk = lambda v, s=s: v["r"] - s * v["tk"]                                 # noqa: E731
        lm = lambda v, s=s: v["r"] if v["lim"][0] else v["r"] + (v["lim"][1] - v["px"]) / v["px"] - s * v["tk"]   # noqa: E731
        d = R.stat(pts(G, lambda v: lm(v) - mk(v)))
        o += (["", "### ⑥ 掛在當下價位", "", f"15 分鐘內成交 {sum(v['lim'][0] for v in G) / len(G):.0%}；成交的 {cell([v for v in G if v['lim'][0]])}，沒成交的（如果照原價空到）{cell([v for v in G if not v['lim'][0]])}", ""] if s == .5 else [])
        o.append(f"- {w}：直接市價 {cell(G, mk)}；先掛 15 分鐘、等不到改市價 {cell(G, lm)}，每筆差 {d[1]:+.2%}（t {d[2]:.1f}）；等不到就不做，攤到每個訊號 {cell(G, lambda v: v['r'] if v['lim'][0] else 0.)}")
    o += ["", "### ⑦ 每筆虧一樣多", "", "| 部位 | 每一塊錢平均賺 | 以日計 t | 正的月份 | 最差一個月 | 最大回落 | 最長連虧 |", "|---" * 7 + "|"]
    med = sorted(v["risk"] for v in G)[len(G) // 2]
    for nm, wt in (("每筆一樣多錢", lambda v: 1.), (f"停損虧一樣多（停損 {med:.1%} 做 1 份，最多 2 份）", lambda v: min(2., med / v["risk"]))):
        W = sum(wt(v) for v in G) / len(G)
        k = lambda v, wt=wt, W=W: net(v) * wt(v) / W                             # noqa: E731
        s, c = R.stat(pts(G, k)), curve(G, k)
        o.append(f"| {nm} | {s[1]:+.2%} | {s[2]:.1f} | {c['pos']:.0%}（{c['n']} 個月） | {c['worst']:+.1%} | {c['dd']:.1%} | {c['run']} 筆 |")
    o += ["", "百分比是「一份部位」的倍數，全部訊號照日期加起來，已扣進出各滑半檔。"]
    o += split("⑦ 停損遠近", G, [("停損 ≤2%", [v for v in G if v["risk"] <= .02]), ("2～3.5%", [v for v in G if .02 < v["risk"] <= .035]), (">3.5%", [v for v in G if v["risk"] > .035])])
    N = [v for v in G if v["nx"] is not None]
    o += ["", "### ⑧ 留到隔天開盤多賺多少", "", "| 13:20 時 | 多賺（t） | 2020～2024 | 最近兩年 | 隔天開盤反而虧 5% 以上 |", "|---" * 5 + "|"]
    for nm, g in (("全部沒停損的", N), ("賺 2% 以上", [v for v in N if v["r"] >= .02]), ("賺 0～2%", [v for v in N if 0 < v["r"] < .02]), ("賠錢", [v for v in N if v["r"] <= 0])):
        o.append(f"| {nm} | {cell(g, 'nx')} | {cell([v for v in g if v['per'] == 'old'], 'nx')} | {cell([v for v in g if v['per'] == 'recent'], 'nx')} | {sum(v['nx'] < -.05 for v in g) / len(g):.1%} |")
    by = {}
    for v in G:
        by.setdefault(v["day"], []).append(v)
    for v in G:
        v["n"], v["ord"] = len(by[v["day"]]), by[v["day"]].index(v)
    o += split("附：同一天有幾個主打訊號", G, [("只有 1 個", [v for v in G if v["n"] == 1]), ("2 個", [v for v in G if v["n"] == 2]), ("3 個以上", [v for v in G if v["n"] > 2])])
    return "\n".join(o + coarse(A)) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t = report(load())
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    sys.stdout.reconfigure(encoding="utf-8")
    print(t)


if __name__ == "__main__":
    main()

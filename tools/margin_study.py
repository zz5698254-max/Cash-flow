"""融券怎麼影響二攻做空的期望值（使用者 12/28：先看融券，挑三個最有可能的方向量化）。

看成績以前寫死的；都用看盤日前一個交易日收盤後公布的餘額（晚上 9 點多才有，17:30 的名單還看不到，隔天開盤前看得到）：
  ① 軋空燃料＝券資比：融券餘額 ÷ 融資餘額。猜：越高越差（空單多，一拉就被迫回補）
  ② 昨天是誰在買＝昨天融券增減 ÷ 昨天成交量。猜：融券增加的比較差（新空單被套在下面，隔天要回補）；融券減少的比較好（回補的買盤用完了）
  ③ 回補要幾天＝融券餘額 ÷ 前 20 天平均成交量。猜：越高越差
  切法：用 2020～2024 全部二攻的三分位切三份，比最高和最低那份；主打那組用同一把尺。單題要 t 約 3、兩段時間同方向才算數，t 2～3 只算線索
  另外列：停券中（註記 X）、不能融券（限額 0）、證交所「暫停先賣後買當沖」期間的訊號——這些可能根本空不到
沒抽過的訊號、2 折成本（另列扣進出各滑半檔），t 以日期分群。資料：tools/margin_fetch.py。
  python tools/margin_study.py --out validation/2026-12-28_融券與二攻做空.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import idea_scan_study as I  # noqa: E402
import margin_fetch as MF  # noqa: E402

T, R = I.T, I.R
KEYS = [("a", "① 券資比（融券 ÷ 融資）", "{:.1%}"), ("b", "② 昨天融券增減 ÷ 昨天成交量", "{:+.2%}"), ("c", "③ 融券餘額 ÷ 20 日均量（幾天的量）", "{:.3f}")]


def feats(m: list, vols: list) -> dict | None:
    """m＝[資昨, 資今, 資限額, 券昨, 券今, 券限額, 註記]；vols＝到前一個交易日為止的日成交量（張）。不能融券的回 None。"""
    if not m or not m[5] or not m[1] or not vols[-1]:
        return None
    return {"a": m[4] / m[1], "b": (m[4] - m[3]) / vols[-1], "c": m[4] / (sum(vols[-20:]) / len(vols[-20:]))}


def roc(s: str) -> dt.date:
    y, m, d = s.strip().split("/")
    return dt.date(int(y) + 1911, int(m), int(d))


def load() -> tuple:
    """(全部二攻, 還沒抓到資料的筆數)。"""
    with open(T.S.OUT, encoding="utf-8") as f:
        seen = {r["id"] for r in json.load(f)}
    with open(I.IDX, encoding="utf-8") as f:
        days = [x[0] for x in I.series(json.load(f)["^TWII"], 8)]
    prev, tw, otc, out, miss = {b: a for a, b in zip(days, days[1:])}, {}, {}, [], 0
    halt = {}
    if os.path.exists(f"{MF.ROOT}/halt.json"):
        with open(f"{MF.ROOT}/halt.json", encoding="utf-8") as f:
            for c, a, b in json.load(f):
                halt.setdefault(c, []).append((roc(a), roc(b)))
    for v in T.F.held(seen).values():
        code, mk = v["sym"].split(".")
        key, box, kind = (prev[v["day"]].isoformat(), tw, "twse") if mk == "TW" else (code, otc, "finmind")
        if key not in box:
            p = f"{MF.ROOT}/{kind}/{key}.json"
            box[key] = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None
        if box[key] is None:
            miss += 1
            continue
        m = box[key].get(code if mk == "TW" else prev[v["day"]].isoformat())
        out.append({"day": v["day"], "sym": v["sym"], "code": code, "tw": mk == "TW", "r": v["r2"], "slip": (I.tick(v["px"]) + I.tick(v["ex"])) / 2 / v["px"], "tk": I.tick(v["px"]) / v["px"], "stop": v["why"] == "stop",
                    "up": max(b[2] for b in v["d"][v["e"]:v["x"] + 1]) / v["px"] - 1, "lim": v["chg"] >= .095, "per": "old" if v["day"] <= T.H.END else "recent", "early": max(b[1] for b in v["k"][-5:-1]) > v["k"][-1][1],
                    "best": v["up"] and v["pos"] == 2 and not v["b"]["over"], "adr": sum((b[1] - b[2]) / b[3] for b in v["k"][-20:]) / 20, "m": m, "f": feats(m, [b[4] for b in v["k"]]), "halt": any(a <= v["day"] <= b for a, b in halt.get(code, []))})
    return out, miss


def cuts(P: list, k: str) -> tuple:
    z = sorted(v["f"][k] for v in P if v["f"] and v["per"] == "old")
    return z[len(z) // 3], z[len(z) * 2 // 3]


def line(nm: str, g: list) -> str:
    if len(g) < 20:
        return f"| {nm} | {len(g)} 筆，太少 | | | | |"
    return f"| {nm} | {I.cell(g)} | {I.cell(g, I.NET).split(' ', 2)[-1]} | {sum(v['r'] < 0 for v in g) / len(g):.0%} | {sum(v['stop'] for v in g) / len(g):.0%} | {sum(v['up'] for v in g) / len(g):.2%} |"


def versus(a: list, b: list) -> str:
    h = [I.diff([v for v in a if v["per"] == p], [v for v in b if v["per"] == p]) for p in ("old", "recent")]
    return f"{I.diff(a, b)}；2020～2024 {h[0]}、最近兩年 {h[1]}"


HD = ["", "| | 每筆（t） | 扣滑價 | 賠錢 | 停損 | 碰到的最高（對進場價） |", "|---" * 6 + "|"]


def block(P: list, k: str, nm: str, fmt: str) -> list:
    x, y = cuts(P, k)
    o = ["", f"## {nm}", "", f"切在 {fmt.format(x)}、{fmt.format(y)}"]
    for w, G in (("全部二攻", P), ("主打那組", [v for v in P if v["best"]])):
        G = [v for v in G if v["f"]]
        lo, mid, hi = [v for v in G if v["f"][k] <= x], [v for v in G if x < v["f"][k] <= y], [v for v in G if v["f"][k] > y]
        o += ["", f"**{w}**"] + HD + [line("最低", lo), line("中間", mid), line("最高", hi), "", f"最高減最低：{versus(hi, lo)}"]
    return o


def nox(v: dict) -> bool:
    """確定空得到的：沒停券、沒在暫停先賣後買期間、可以融券。停券不一定不能當沖做空，這裡從嚴。"""
    return bool(v["f"]) and "X" not in v["m"][6].upper() and not v["halt"]


def pair(nm: str, a: list, b: list) -> str:
    h = [I.diff([v for v in a if v["per"] == p], [v for v in b if v["per"] == p]) for p in ("old", "recent")]
    return f"| {nm} | {I.cell(a)} | {I.cell(b)} | {I.diff(a, b)} | {h[0]} | {h[1]} |"


def apart(P: list) -> list:
    """看了上面才拆的。"""
    best, ok = [v for v in P if v["best"]], [v for v in P if nox(v)]
    X = [v for v in P if v["tw"] and v["m"] and "X" in v["m"][6].upper()]
    H = [v for v in P if v["halt"]]
    o = ["", "## 拆開看（看了上面才切的，只算線索）", "", "### 可能空不到的把成績灌高多少", "",
         f"上市的訊號裡，停券中 {len(X)} 筆，其中 {sum(v['halt'] for v in X)} 筆正好在暫停先賣後買期間；暫停期間共 {len(H)} 筆。上櫃沒有暫停名單可查，用停券註記代替。"] + HD
    o += [line("全部二攻，原本", P), line("全部二攻，拿掉可能空不到的", ok), line("主打那組，原本", best), line("主打那組，拿掉可能空不到的", [v for v in ok if v["best"]]), line("主打那組，拿掉可能空不到的、一檔 ≤0.3%", [v for v in ok if v["best"] and v["tk"] <= .003])]
    hd = ["", "| | 融券減少或增加很少（最低那份） | 融券增加多（最高那份） | 高減低（t） | 2020～2024 | 最近兩年 |", "|---" * 6 + "|"]
    x, y = cuts(P, "b")
    B = [v for v in ok if v["best"]]
    lo, hi = lambda G: [v for v in G if v["f"]["b"] <= x], lambda G: [v for v in G if v["f"]["b"] > y]   # noqa: E731
    o += ["", "### ② 昨天融券增減：是不是別的東西造成的（都拿掉可能空不到的）"] + hd
    o += [pair(n, hi(G), lo(G)).replace("| " + I.cell(hi(G)) + " | " + I.cell(lo(G)), "| " + I.cell(lo(G)) + " | " + I.cell(hi(G)), 1) for n, G in (
        ("全部二攻", ok), ("主打那組", B), ("主打以外", [v for v in ok if not v["best"]]), ("全部，昨天漲停", [v for v in ok if v["lim"]]), ("全部，昨天沒漲停", [v for v in ok if not v["lim"]]), ("全部，上市", [v for v in ok if v["tw"]]), ("全部，上櫃", [v for v in ok if not v["tw"]]),
        ("全部，一檔 ≤0.3%", [v for v in ok if v["tk"] <= .003]), ("主打，一檔 ≤0.3%", [v for v in B if v["tk"] <= .003]), ("主打，高點在前面", [v for v in B if v["early"]]), ("主打，昨天又創 5 天新高", [v for v in B if not v["early"]]))]
    o += ["", "| 換切法（拿掉可能空不到的） | 全部二攻 | 主打那組 |", "|---|---|---|"]
    for n, fn in (("融券減少", lambda b: b < 0), ("增加 0～1% 的量", lambda b: 0 <= b <= .01), ("增加 1～2%", lambda b: .01 < b <= .02), ("增加 2% 以上", lambda b: b > .02)):
        o.append(f"| {n} | {I.cell([v for v in ok if fn(v['f']['b'])])} | {I.cell([v for v in B if fn(v['f']['b'])])} |")
    dn, up = lambda G: [v for v in G if v["f"]["b"] < 0], lambda G: [v for v in G if v["f"]["b"] >= 0]   # noqa: E731
    o += [""] + [f"- {n}，融券減少減其他：{versus(dn(G), up(G))}" for n, G in (("全部二攻", ok), ("主打那組", B))]
    med = sorted(v["adr"] for v in ok)[len(ok) // 2]
    o += ["", "融券減少的是不是別的東西造成的：", "", "| | 融券減少 | 其他 | 差（t） | 2020～2024 | 最近兩年 |", "|---" * 6 + "|"]
    o += [pair(n, dn(G), up(G)) for n, G in (("昨天沒漲停", [v for v in ok if not v["lim"]]), ("一檔 ≤0.3%", [v for v in ok if v["tk"] <= .003]), ("一檔 >0.3%", [v for v in ok if v["tk"] > .003]), ("平常振幅大的一半", [v for v in ok if v["adr"] >= med]), ("平常振幅小的一半", [v for v in ok if v["adr"] < med]),
          ("券資比高的那份", [v for v in ok if v["f"]["a"] > cuts(P, "a")[1]]), ("其他券資比", [v for v in ok if v["f"]["a"] <= cuts(P, "a")[1]]), ("3～8 月（股東會、除權息旺季）", [v for v in ok if 3 <= v["day"].month <= 8]), ("其他月份", [v for v in ok if not 3 <= v["day"].month <= 8]),
          ("上市", [v for v in ok if v["tw"]]), ("上櫃", [v for v in ok if not v["tw"]]), ("主打以外", [v for v in ok if not v["best"]]), ("沒扣掉可能空不到的", [v for v in P if v["f"]]))]
    ys = sorted({v["day"].year for v in ok})
    o += ["", "| 每年 | " + " | ".join(map(str, ys)) + " |", "|---" * (len(ys) + 1) + "|"] + [f"| {n} | " + " | ".join(I.cell([v for v in fn(ok) if v["day"].year == y]).split("（")[0] for y in ys) + " |" for n, fn in (("融券減少", dn), ("其他", up))]
    p1, p2 = cuts(P, "a")[1], cuts(P, "c")[1]
    o += ["", "### ① 券資比高，但融券張數其實不多的，有沒有被誤判（拿掉可能空不到的）"] + HD
    for w, G in (("全部", ok), ("主打", B)):
        o += [line(f"{w}：券資比高、回補天數也高", [v for v in G if v["f"]["a"] > p1 and v["f"]["c"] > p2]), line(f"{w}：券資比高、回補天數不高", [v for v in G if v["f"]["a"] > p1 and v["f"]["c"] <= p2]), line(f"{w}：券資比 30% 以上", [v for v in G if v["f"]["a"] >= .3])]
    o += ["", "### 主打那組，線索疊起來（拿掉可能空不到的、一檔 ≤0.3%）", "", "| | 扣滑價（t） | 2020～2024 | 最近兩年 |", "|---|---|---|---|"]
    C = [v for v in B if v["tk"] <= .003]
    for n, g in (("全部", C), ("融券沒增加多少（最低那份）", lo(C)), ("融券增加多（最高那份）", hi(C)), ("高點在前面", [v for v in C if v["early"]]), ("高點在前面＋融券不是增加多的", [v for v in C if v["early"] and v["f"]["b"] <= y]), ("昨天創新高＋融券增加多", [v for v in hi(C) if not v["early"]])):
        o.append(f"| {n} | {I.cell(g, I.NET)} | " + " | ".join(I.cell([v for v in g if v["per"] == p], I.NET) for p in ("old", "recent")) + " |")
    return o


def report(P: list, miss: int) -> str:
    F = [v for v in P if v["f"]]
    o = ["# 融券怎麼影響二攻做空", "", __doc__.split("\n\n")[1].split("\n  python")[0], "", "## 結論（12/28）", "",
         "1. **券資比（資券比倒過來）沒有用**：全部二攻最高和最低那份差 +0.01%（t 0.1）。猜「越高越會軋空、越差」是錯的，停損率也一樣；主打那組券資比 30% 以上的反而不錯（+1.21%，事後切的）。③ 回補天數也沒有用（t −1.4）。",
         "2. **② 昨天融券增減方向對，但沒過標準**：全部二攻融券增加多的 +0.18%、增加很少或減少的 +0.48%（差 t −2.8，兩段時間同方向、三份照順序排）；主打那組 +0.36% 對 +0.88%（t −2.4）。拿掉可能空不到的之後剩 t −2.4、−1.8，最近兩年差距也變小。只算線索，可以排先後，不能當不做的理由。",
         "   **換成最直接的切法「昨天融券減少」比較清楚**：617 筆 +0.61%，其他 4,049 筆 +0.22%（差 t 3.5，兩段時間都過 2，7 年每年都比較好；主打那組 +0.97% 對 +0.52%，t 1.8）。和「回補的買盤用完了」說得通。但這個切法是看了結果才換的，而且幾乎都來自 3～8 月（股東會、除權息前要強制回補的季節，t 3.8；其他月份 t 0.5），要往後追蹤才能當規則。",
         "3. **回測裡有空不到的訊號，而且那些成績特別好**：上市有 96 筆在證交所「暫停先賣後買當沖」期間（+1.02%，主打那組 25 筆 +1.78%）。從嚴把停券、暫停、不能融券的全部拿掉，主打那組從 +0.62% 降到 +0.58%（扣滑價 +0.39% → +0.35%），結論不變，但以後報成績要用拿掉的。",
         "4. 融券餘額晚上 9 點多才公布，17:30 的名單看不到；暫停名單 18:00 左右公布。", "", f"有資料 {len(P):,} 筆（還缺 {miss} 筆），能算融券的 {len(F):,} 筆；主打那組 {sum(v['best'] for v in P):,} 筆。"]
    for k, nm, fmt in KEYS:
        o += block(P, k, nm, fmt)
    o += ["", "## 可能空不到的訊號"] + HD
    for w, G in (("全部二攻", P), ("主打那組", [v for v in P if v["best"]])):
        o += [line(f"{w}：停券中（註記 X）", [v for v in G if v["m"] and "X" in v["m"][6].upper()]), line(f"{w}：不能融券（沒有資料或限額 0）", [v for v in G if not v["f"]]),
              line(f"{w}：上市，暫停先賣後買期間", [v for v in G if v["halt"]]), line(f"{w}：上市，其他", [v for v in G if v["tw"] and not v["halt"]])]
    return "\n".join(o + apart(P)) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    t = report(*load())
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    sys.stdout.reconfigure(encoding="utf-8")
    print(t)


if __name__ == "__main__":
    main()

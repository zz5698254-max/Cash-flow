"""排查頁第三批（使用者 12/28 早上寫了 54／60 張時先看，下午寫完最後 6 張）：照 review_batch3.py 檔頭寫死的方式評分，再把理由訂成條件、拿沒抽到的訊號驗證。

答案存 validation/review/reviews_batch3.json（用看結果以前的第一次選擇）。驗證用 history_ext 的兩段（2020-04～2024-12、最近兩年），扣掉三批抽過的 180 筆。
2 折成本、沒扣滑價，t 以日期分群。最後 6 張是看過 54 張的結論以後寫的，分開算（LATE）；它們的 4 條新條件也是只對過標籤就定好（CONDS6）。
條件只對過標籤、看成績以前就定好；「四均多頭只在 40 均附近才有道理」是看了成績才切的，只算線索。
  python tools/review_batch3_study.py --out validation/2026-12-28_第三批_觀念檢查.md
"""
from __future__ import annotations

import argparse
import json
import math
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import history_ext as H  # noqa: E402
import list_age_study as A  # noqa: E402
import ma_study as MA  # noqa: E402
import review_batch2_study as Q  # noqa: E402
import review_batch3 as T  # noqa: E402
import review_rules_study as R  # noqa: E402
import sample_review as S  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_near_study as Z  # noqa: E402

REV3 = f"{B.ROOT}/validation/review/reviews_batch3.json"
LATE = "2026-12-28T07"                                                           # 這之後寫的 6 張看過結論
PICK = (("go", "會進"), ("maybe", "猶豫"), ("skip", "不進"))


def base(v: dict) -> dict:
    """出訊號那根看得到的量。"""
    i, b, y = v["i"], v["d"][:v["i"] + 1], v["k"][-1]
    p, lo, hi, m = b[-1][4], min(x[3] for x in b), max(x[2] for x in b), MA.mas(v["pre"], [x[4] for x in b])
    return {"bull": MA.bull(m, i), "bear": MA.bear(m, i), "dist": T.dist(v), "off": hi / p - 1, "yl": lo / y[2] - 1, "over": v["st"] > v["pc"] * 1.1,
            "py": p / y[2] - 1, "stop": (v["st"] / p - 1) / adr(v), "p": p}


def adr(v: dict) -> float:
    k = v["k"][-20:]
    return sum((x[1] - x[2]) / x[3] for x in k) / len(k)


CONDS = [
    ("四均多頭排列", "四均線多頭中、四均仍多頭（11 次）", lambda b: b["bull"]),
    ("四均不是多頭也不是空頭", "四均亂（2 次）", lambda b: not b["bull"] and not b["bear"]),
    ("四均空頭排列", "四均空頭發散不久、四均空頭（3 次，會進）", lambda b: b["bear"]),
    ("今天低點在昨低上方 1.5% 內", "低點已到昨日強勢日K低點上方不遠（4 次）", lambda b: 0 <= b["yl"] <= .015),
    ("今天已跌破昨低", "打穿昨日強勢日K低點", lambda b: b["yl"] < 0),
    ("離日高已跌 5% 以上", "離日高殺的很多了", lambda b: b["off"] >= .05),
    ("離 40 均 0.7 個日振幅以上", "乖離大（3 次，會進）", lambda b: b["dist"] >= .7),
    ("停損價在漲停之上", "停損在漲停上 直接移除", lambda b: b["over"]),
]
CONDS6 = [
    ("現價在昨低上方 3% 內", "離昨天拉開區間的漲停K低點不遠（3 次）", lambda b: 0 <= b["py"] <= .03),
    ("已離開區間下緣 0.15 個日振幅以上", "位置不是特好 想等反彈空（3 次）", lambda b: b["away"] >= .15),
    ("做的區間轉折 9 次以下", "綠色區間弱", lambda b: b["weak"]),
    ("停損距離 0.4 個日振幅以內", "打贏報酬高 風報比夠（會進）", lambda b: b["stop"] <= .4),
]


def rank(a: list) -> list:
    s = sorted(a)
    return [(s.index(x) + len(s) - 1 - s[::-1].index(x)) / 2 for x in a]


def within(a: list, b: list, g: list) -> tuple:
    """同一種位置裡面的排名相關和 t。"""
    def res(x):
        out = [0.] * len(x)
        for k in set(g):
            ix = [i for i in range(len(x)) if g[i] == k]
            r = rank([x[i] for i in ix])
            for i, q in zip(ix, r):
                out[i] = (q - sum(r) / len(r)) / len(r)
        return out
    x, y = res(a), res(b)
    c = sum(p * q for p, q in zip(x, y)) / math.sqrt(sum(p * p for p in x) * sum(q * q for q in y))
    return c, c * math.sqrt((len(a) - 1 - len(set(g))) / (1 - c * c))


def cover(v: dict, w: int) -> float:
    """掛單在 w 均（前一根的值），碰到就補；沒碰到照原本的停損／13:20。回傳 2 折淨報酬。"""
    m, ex = MA.mas(v["pre"], [b[4] for b in v["d"]])[w], v["ex"]
    for j in range(v["e"], v["x"] + (v["why"] != "stop")):                       # 停損那根先碰哪邊看不出來，算停損
        lv, b = m[j - 1], v["d"][j]
        if lv is not None and b[3] <= lv <= v["px"]:
            ex = min(lv, b[1])
            break
    return A.cheap(v["ret"] + (v["ex"] - ex) / v["px"])


def pt(g: list) -> list:
    return [(v["day"], v["r2"]) for v in g]


def cell(g: list) -> str:
    if len(g) < 2:
        return f"{len(g)} 筆"
    s = R.stat(pt(g))
    return f"{s[0]:,} 筆 {s[1]:+.2%}"


def add(v: dict) -> bool:
    z = Z.sig_zone(v)
    v.update(up=z is not None and z[1] >= v["pc"], pos=T.place(v), dr=T.drop(v), r2=A.cheap(v["ret"]), b=base(v))
    if z is not None:
        v["b"].update(away=(z[0] / v["b"]["p"] - 1) / adr(v), weak=any(y[2] <= 9 and not y[3] and abs(y[0] - z[0]) < 1e-9 for y in v["z"]))
    return z is not None


def load() -> tuple:
    with open(S.OUT, encoding="utf-8") as f:
        seen = {r["id"] for r in json.load(f) if r["b"] <= 3}                    # 第四批另外抽，這份報告的數字不跟著變
    with open(REV3, encoding="utf-8") as f:
        V = {r["id"]: {**Q.first(r), "at": r["at"]} for r in json.load(f)}
    with open(Q.CACHE, "rb") as f:
        D = pickle.load(f)
    X = [{**D[k], "a": V[k]} for k in V]
    P = []
    for per in ("old", "recent"):
        with open(f"{B.ROOT}/data/raw/nightly/hist/detail_{per}.pkl", "rb") as f:
            P += [{**v, "per": per} for k, v in pickle.load(f).items() if v["chg"] >= .03 and v["day"] >= H.START and k not in seen]
    for v in X:
        add(v)
    return X, [v for v in P if add(v)]


def diff(a: list, b: list) -> str:
    d = R.diff_t(pt(a), pt(b))
    hs = [f"{R.diff_t(*(pt([v for v in g if v['per'] == p]) for g in (a, b)))[0]:+.2%}" if min(sum(v["per"] == p for v in g) for g in (a, b)) > 9 else "太少" for p in ("old", "recent")]
    return f"{d[0]:+.2%}（{d[1]:.1f}） | {hs[0]}／{hs[1]}"


def table(G: list, conds: list) -> list:
    o = ["| 條件 | 你的說法 | 符合 | 不符合 | 差（t） | 舊／近兩年 | 最多跌的差（t） |", "|---" * 7 + "|"]
    for cn, say, fn in conds:
        a, b = [v for v in G if fn(v["b"])], [v for v in G if not fn(v["b"])]
        if min(len(a), len(b)) < 25:
            o.append(f"| {cn} | {say} | {len(a)} 筆，太少 | | | | |")
            continue
        f = R.diff_t([(v["day"], v["dr"]) for v in a], [(v["day"], v["dr"]) for v in b])
        o.append(f"| {cn} | {say} | {cell(a)} | {cell(b)} | {diff(a, b)} | {f[0]:+.2%}（{f[1]:.1f}） |")
    return o


def last6(X: list, P: list, best: list) -> list:
    """寫完以後補的一節：最後 6 張、60 張合計、6 張裡的新理由。"""
    late = [v for v in X if v["a"]["at"] >= LATE]
    o = ["", f"## 最後 {len(late)} 張（下午寫完，看過上面的結論）", "", "| | " + " | ".join(n for _, n in PICK) + " | 會進減不進（t） |", "|---" * 5 + "|"]
    for nm, g in (("最後 6 張", late), ("60 張合計", X), ("60 張裡的上方區間＋還在 40 均上面", [v for v in X if v["up"] and v["pos"] == 2])):
        q = {d: [v for v in g if v["a"]["d"] == d] for d, _ in PICK}
        d = R.diff_t(pt(q["go"]), pt(q["skip"]))
        o.append(f"| {nm} | " + " | ".join(cell(q[d]) for d, _ in PICK) + f" | {d[0]:+.2%}（{'筆數太少，不算 t' if len(g) < 10 else f'{d[1]:.1f}'}） |")
    c = within([v["a"]["room"] for v in X], [v["dr"] for v in X], [v["pos"] for v in X])
    o += ["", f"60 張合計，猜的空間和實際最多跌（同一種位置裡）：相關 {c[0]:+.2f}，t {c[1]:.1f}，還是沒過 2。", "", "這 6 張裡的新理由，拿沒抽到的驗：", ""]
    for nm, G in (("全部的二攻", P), ("只看上方區間＋還在 40 均上面", best)):
        o += [f"{nm}（{cell(G)}）", "", *table(G, CONDS6), ""]
    return o[:-1]


def report(X: list, P: list) -> str:
    whole, X = X, [v for v in X if v["a"]["at"] < LATE]
    mean = lambda g, k: sum(v[k] for v in g) / len(g)                            # noqa: E731
    room, dr, pos = [v["a"]["room"] for v in X], [v["dr"] for v in X], [v["pos"] for v in X]
    o = [f"# 第三批排查：觀念檢查（先看 {len(X)} 張，最後 {len(whole) - len(X)} 張另列）", "", __doc__.split("\n\n")[1].split("\n  python")[0],
         "兩段資料都用來找過別的規則，不是完全沒看過的。", "", "## 結論（12/28 寫 54 張時）", "",
         "1. 「四均多頭就不做、覺得不會跌」要改：四均多頭而收盤還在 40 均上面，正是最好的那一組；拉回到 40 均附近的才沒有優勢（線索）。",
         "2. 「碰到均線就補」要改：勝率變高、每筆從 +0.61% 掉到約 0。",
         "3. 「不想做」不等於「不會跌」：猜不到 1% 的 25 張，18 張跌超過 1%。",
         "4. 「停損價在漲停之上直接移除」是對的；「低點靠近昨低」空間確實少約 0.3%，但報酬差不多，不足以單獨當不做的理由。",
         "5. 這批會進的比不進的好 0.99%（t 1.4），還不能證明眼睛選得出來。最後 6 張是看過這份結論以後寫的，分開列在最後面，合起來 60 張的看法沒有變。", "", "## 照寫死的方式評分", ""]
    c = within(room, dr, pos)
    o += [f"- ① 同一種位置裡，猜的空間和實際最多跌的排名相關 {c[0]:+.2f}，t {c[1]:.1f}；門檻 t ≥2，沒過。",
          f"- 選「不進」的 {sum(v['a']['d'] == 'skip' for v in X)} 張，空間全部猜「不到 1%」：猜空間和選不做其實是同一個答案。", "",
          "| 猜還會跌 | 張數 | 實際平均最多跌 | 實際跌 1% 以上 | 實際跌 2.5% 以上 |", "|---|---|---|---|---|"]
    for k, nm in ((1, "不到 1%"), (2, "1～2.5%"), (3, "2.5% 以上")):
        g = [v for v in X if v["a"]["room"] == k]
        o.append(f"| {nm} | {len(g)} | {mean(g, 'dr'):.2%} | {sum(v['dr'] >= .01 for v in g)} | {sum(v['dr'] >= .025 for v in g)} |")
    o += ["", f"整體 {len(P):,} 筆：不到 1% 的 {sum(v['dr'] < .01 for v in P) / len(P):.0%}，2.5% 以上的 {sum(v['dr'] >= .025 for v in P) / len(P):.0%}。", "",
          "② 三種位置裡的選擇：", "", "| 位置 | " + " | ".join(n for _, n in PICK) + " | 會進減不進（t） |", "|---" * 5 + "|"]
    for nm, g in [(T.NAMES[k], [v for v in X if v["pos"] == k]) for k in (2, 1, 0)] + [("上方區間＋還在 40 均上面", [v for v in X if v["up"] and v["pos"] == 2]), ("全部", X)]:
        q = {d: [v for v in g if v["a"]["d"] == d] for d, _ in PICK}
        d = R.diff_t(pt(q["go"]), pt(q["skip"]))
        o.append(f"| {nm} | " + " | ".join(cell(q[d]) for d, _ in PICK) + f" | {d[0]:+.2%}（{d[1]:.1f}） |")
    best, up = [v for v in P if v["up"] and v["pos"] == 2], [v for v in P if v["up"]]
    for nm, G in (("全部的二攻", P), ("只看上方區間＋還在 40 均上面", best)):
        o += ["", f"## 你的理由拿沒抽到的驗：{nm}（{cell(G)}）", "", *table(G, CONDS)]
    o += ["", "一次看 8 條、兩個範圍，單看一條要 t 絕對值約 3 才算數。", "", "## 四均多頭：要看收盤在哪裡（上方區間，事後切的，只算線索）", "",
          "| 收盤位置 | 四均多頭 | 不是多頭 | 差（t） | 舊／近兩年 |", "|---" * 5 + "|"]
    for k in (2, 1):
        a, b = ([v for v in up if v["pos"] == k and v["b"]["bull"] is w] for w in (True, False))
        o.append(f"| {T.NAMES[k]} | {cell(a)} | {cell(b)} | {diff(a, b)} |")
    a, b = ([v for v in up if v["pos"] == k and v["b"]["bull"]] for k in (2, 1))
    o += ["", f"同樣是四均多頭，收盤還在 40 均上面減附近：{diff(a, b)}。", "", "## 「乖離大時空，靠近四均多頭線上補」（上方區間＋還在 40 均上面）", "",
          "| 補的方式 | 每筆 | 勝率 | 比抱到 13:20 差（t） | 離 40 均 0.7 個日振幅以上的 |", "|---" * 5 + "|"]
    far = [v for v in best if v["b"]["dist"] >= .7]
    s, q = R.stat(pt(best)), R.stat(pt(far))
    o.append(f"| 抱到 13:20 或停損 | {s[1]:+.2%} | {s[3]:.0%} | — | {q[0]} 筆 {q[1]:+.2%} |")
    for w in (10, 20, 30, 40):
        x = {id(v): cover(v, w) for v in best}
        s, d = R.stat([(v["day"], x[id(v)]) for v in best]), R.stat([(v["day"], x[id(v)] - v["r2"]) for v in best])
        o.append(f"| 碰到 {w} 均就補 | {s[1]:+.2%} | {s[3]:.0%} | {d[1]:+.2%}（{d[2]:.1f}） | {sum(x[id(v)] for v in far) / len(far):+.2%} |")
    ov = [v for v in P if v["b"]["over"]]
    lk = lambda g: sum(v["d"][-1][4] >= v["pc"] * 1.1 * .995 for v in g)         # noqa: E731
    o += ["", "## 停損價在漲停之上", "", f"{len(ov)} 筆裡 {lk(ov)} 筆收在漲停（全部的二攻只有 {lk(P) / len(P):.0%}）。鎖住時停損碰不到、也買不回來，回測卻當成 13:20 用漲停價補得到，所以平均 {R.stat(pt(ov))[1]:+.2%} 是高估的。直接不做是對的。"]
    o += last6(whole, P, best)
    return "\n".join(o) + "\n"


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

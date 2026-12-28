"""排查頁第四批（使用者 12/28 寫完 60 張）：照 review_batch4.py 檔頭寫死的方式評分，再把這批的理由訂成條件、拿四批都沒抽到的同一組驗證。

同一組＝上方區間＋還在 40 均上面、停損價不在漲停之上，2020-04 起（2024 年以前只有 20 天區間，最近兩年含長期區間，和看盤頁一樣）。2 折成本、沒扣滑價，t 以日期分群。答案存 validation/review/reviews_batch4.json。
條件只用訊號那根（含）以前的 K 棒對過標籤，看成績以前就定好（--labels 只印標籤對不對得上）：
  早盤 U 過  先有一個高點，之後跌掉 0.3 個日振幅以上，隔 4 根以上又回到那個高點（「早盤U過」11 次；「日內多頭趨勢已成」4 次多半也是這個樣子）
  日K強勢    沿用第二批寫死的：日 K 多頭排列、比 20 日均高 10% 以上（四批合計 16 次）
  跨根同高   訊號那根和前一根都碰到區間，高點差不到 0.05 個日振幅（這批 4 次，揭曉後又提 2 次）
  停損近漲停 停損價離漲停 1% 以內（四批合計 4 次，揭曉後又提 1 次）
  黏在下緣   最近 6 根有 4 根以上的高點離區間下緣 0.1 個日振幅以內（只有 2 次，沒到 5 次的門檻，只當參考）
使用者揭曉後寫的「創完高、有訊號再進比較穩」也驗：第一個訊號不做，等創今天新高以後的下一個二攻（一樣 11:00 前）。這條也是看成績以前就定好。
  python tools/review_batch4_study.py --labels
  python tools/review_batch4_study.py --out validation/2026-12-28_第四批_挑掉的有沒有比較差.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pickle
import random
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import list_age_study as A  # noqa: E402
import multi_signal_study as MS  # noqa: E402
import review_batch2_study as Q  # noqa: E402
import review_batch3_study as Y  # noqa: E402
import review_batch4 as F  # noqa: E402
import review_rules_study as R  # noqa: E402
import sample_review as S  # noqa: E402
import sj_backtest as B  # noqa: E402
import zone_near_study as Z  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import Bar  # noqa: E402

REV4 = f"{B.ROOT}/validation/review/reviews_batch4.json"
EPS = 1e-9
SLIP = .0024


def u_turn(v: dict) -> bool:
    """早盤 U 過：先高、跌掉 0.3 個日振幅以上、4 根以後又回到那個高點。"""
    b, a = v["d"][:v["i"] + 1], Y.adr(v) * v["pc"]
    for m in range(4, len(b)):
        top = max(x[2] for x in b[:m])
        j = next(k for k in range(m) if b[k][2] >= top - EPS)
        if m - j >= 4 and b[m][2] >= top - EPS and min(x[3] for x in b[j + 1:m]) <= top - .3 * a:
            return True
    return False


def twin(v: dict) -> bool:
    """跨根同高：訊號那根和前一根都碰到區間，高點差不到 0.05 個日振幅。"""
    i, a, lo = v["i"], Y.adr(v) * v["pc"], v["zone"][0]
    p, q = v["d"][i - 1], v["d"][i]
    return i > 0 and min(p[2], q[2]) >= lo - EPS and abs(p[2] - q[2]) <= .05 * a + EPS


def stick(v: dict) -> bool:
    a, lo = Y.adr(v) * v["pc"], v["zone"][0]
    return sum(abs(x[2] - lo) <= .1 * a + EPS for x in v["d"][max(0, v["i"] - 5):v["i"] + 1]) >= 4


CONDS = [
    ("早盤 U 過", ("U過", "日內多頭趨勢已成"), u_turn),
    ("日K強勢", ("日K強勢",), lambda v: v["f"]["strong"]),
    ("跨根同高", ("跨根", "同時跨距", "同高"), twin),
    ("停損價離漲停 1% 以內", ("停損離漲停",), lambda v: v["st"] >= v["pc"] * 1.1 * .99),
]
REF = ("黏在區間下緣（參考）", ("黏", "粘"), stick)


def like(v: dict) -> bool:
    return any(fn(v) for _, _, fn in CONDS)


def prep(v: dict) -> dict:
    v["zone"], v["f"] = Z.sig_zone(v)[:2], Q.feats(v)
    return v


def after(v: dict) -> tuple | None:
    """第一個訊號不做，等到的那筆：(2 折報酬, 停損了沒, 第幾根)；等不到回 None。同時驗算第一個訊號和回測同一根。"""
    t0 = int(dt.datetime.combine(v["day"], dt.time(9), dt.timezone(dt.timedelta(hours=8))).timestamp())
    bars = [Bar(t0 + b[0] * 300, *b[1:6]) for b in v["d"]]
    c = types.SimpleNamespace(bars=bars, prev_close=v["pc"])
    es: dict = {}
    for m in ("RH", "RN"):
        for e in MS.signals(c, [tuple(z[:3]) for z in v["z"]], m, M.SECOND_LAST):
            es.setdefault(e.i_sig, e)
    assert min(es) == v["i"], v["id"]                                            # 第一個訊號要和回測同一根
    top = max(b.high for b in bars[:v["i"] + 1])
    for i in sorted(es):
        if i > v["i"] and max(b.high for b in bars[v["i"] + 1:i + 1]) > top + EPS:
            return *play(v, i, es[i].stop), i
    return None


def play(v: dict, i: int, st: float) -> tuple:
    """下一根開盤空、碰停損出（跳過去用開盤）、不然 13:20 那根收盤。"""
    d, px = v["d"], v["d"][i + 1][1]
    last = max(k for k in range(len(d)) if d[k][0] * 5 <= 260)
    for b in d[i + 1:last + 1]:
        if b[2] >= st:
            return A.cheap(B.Z.net_ret(px, max(st, b[1]), -1)), True
    return A.cheap(B.Z.net_ret(px, d[last][4], -1)), False


def labels(X: list, P: list) -> str:
    o = []
    for nm, words, fn in CONDS + [REF]:
        lab = [v for v in X if any(w in x for w in words for x in v["a"]["pros"] + v["a"]["cons"])]
        go = [v for v in X if v["a"]["d"] == "go" and v not in lab]
        o.append(f"{nm}｜標籤 {len(lab)} 張中符合 {sum(map(fn, lab))}｜會進的 {len(go)} 張中符合 {sum(map(fn, go))}｜沒抽到的同一組符合 {sum(map(fn, P)) / len(P):.0%}")
        o.append("    沒對上：" + "、".join(v["id"] for v in lab if not fn(v)))
    for d, n in Y.PICK:
        g = [v for v in X if v["a"]["d"] == d]
        o.append(f"四條符合任一條：{n} {sum(map(like, g))}/{len(g)}")
    return "\n".join(o + [f"沒抽到的同一組 {sum(map(like, P)) / len(P):.0%}"])


def load() -> tuple:
    with open(S.OUT, encoding="utf-8") as f:
        seen = {r["id"] for r in json.load(f) if r["b"] <= 4}
    with open(REV4, encoding="utf-8") as f:
        V = {r["id"]: r for r in json.load(f)}
    with open(Q.CACHE, "rb") as f:
        D = pickle.load(f)
    X = [{**D[k], "a": V[k], "id": k} for k in V]
    assert all(F.best(v) and not v["b"]["over"] for v in X) and len(X) == 60
    P = [{**v, "id": k} for k, v in F.held(seen).items() if v["up"] and v["pos"] == 2 and not v["b"]["over"]]
    for v in P:
        v["per"] = "old" if v["day"] <= F.H.END else "recent"
    return [prep(v) for v in X], [prep(v) for v in P]


def new_high(v: dict) -> bool:
    """訊號之後到 13:20 又創今天新高。"""
    top = max(x[2] for x in v["d"][:v["i"] + 1])
    return any(x[2] > top + EPS for x in v["d"][v["i"] + 1:] if x[0] * 5 <= 260)


def rate(g: list, fn) -> str:
    return f"{sum(map(fn, g)) / len(g):.0%}" if g else "—"


def stop(v: dict) -> bool:
    return v["why"] == "stop"


def line(nm: str, g: list) -> str:
    s = R.stat(Y.pt(g))
    return f"| {nm} | {s[0]:,} | {s[1]:+.2%} | {s[3]:.0%} | {rate(g, stop)} | {rate(g, new_high)} |"


def seen3() -> list:
    """前三批裡同一組的（扣掉停損在漲停之上的），用看結果以前的選擇。"""
    V = {}
    for n in (1, 2, 3):
        with open(f"{B.ROOT}/validation/review/reviews_batch{n}.json", encoding="utf-8") as f:
            V.update({r["id"]: Q.first(r) for r in json.load(f)})
    with open(Q.CACHE, "rb") as f:
        D = pickle.load(f)
    g = [{**D[k], "a": V[k], "id": k} for k in V if k in D]
    return [v for v in g if F.best(v) and not v["b"]["over"]]


def pick(g: list) -> tuple:
    q = {d: [v for v in g if v["a"]["d"] == d] for d, _ in Y.PICK}
    return q, R.diff_t(Y.pt(q["go"]), Y.pt(q["skip"]))


def report(X: list, P: list) -> str:
    O = seen3()
    (q, d), (qa, da) = pick(X), pick(O + X)
    o = ["# 第四批排查：你挑掉的，有沒有比較差", "", __doc__.split("\n\n")[1].split("\n  python")[0], "", "## 結論（12/28）", "",
         "1. 不進的沒有比會進的差（差 ≤0）。照寫死的規則：這一組以後照訊號做，不再用眼睛挑，也不再為了這件事出題。",
         "2. 四條理由都沒過。「U 過」「跨根同高」方向對，但符合的還是賺的，跳過只是少賺；「日K強勢」方向相反，不要再拿來跳過。",
         "3. 「創完高、有訊號再進」多半等不到，攤下來每個訊號少賺約 0.56%（t −5.8）。",
         "4. 停損價在漲停之上不做是對的，已加註在看盤頁；停損近漲停的不必跳過，但碰到停損時賠得比較多。",
         "5. 驗證資料補了一個缺口：最近兩年原本只有 20 天區間，漏掉做在長期區間的訊號（這一組漏 156 筆，多半是日K強勢的）。沒補以前「日K強勢」看起來是 +1.40% 對 +0.57%（t 2.2），補完剩 +0.93% 對 +0.57%（t 1.4）。",
         "", "## 照寫死的方式評分", "",
         "| 你的選擇（看結果以前） | 張數 | 每筆 | 勝率 | 被停損 | 訊號後又創新高 |", "|---" * 6 + "|"]
    o += [line(n, q[k]) for k, n in Y.PICK] + [line("60 張全部都做", X), line("沒抽到的同一組", P)]
    o += ["", f"會進減不進：{d[0]:+.2%}，t {d[1]:.1f}。",
          f"加上前三批同一組的 {len(O)} 張，共 {len(O + X)} 張：" + "、".join(f"{n} {Y.cell(qa[k])}" for k, n in Y.PICK) + f"；會進減不進 {da[0]:+.2%}，t {da[1]:.1f}。", "",
          f"## 你的理由，拿四批都沒抽到的同一組驗（{len(P):,} 筆）", "",
          "| 條件 | 符合 | 被停損 | 又創新高 | 不符合 | 被停損 | 又創新高 | 符合減不符合（t） | 舊／近兩年 |", "|---" * 9 + "|"]
    for nm, fn in [(c[0], c[2]) for c in CONDS + [REF]] + [("四條符合任一條＝你這批會跳過的樣子", like)]:
        a, b = [v for v in P if fn(v)], [v for v in P if not fn(v)]
        o.append(f"| {nm} | {Y.cell(a)} | {rate(a, stop)} | {rate(a, new_high)} | {Y.cell(b)} | {rate(b, stop)} | {rate(b, new_high)} | {Y.diff(a, b)} |")
    o += ["", "一次看 6 條，單看一條要 t 絕對值約 3 才算數。", "", "## 「創完高、有訊號再進比較穩」", "",
          "第一個訊號不做，等創今天新高以後的下一個二攻。「攤到每個訊號」把等不到的當 0。", "",
          "| | 訊號數 | 直接做 | 等到的 | 等到的每筆 | 攤到每個訊號 | 等減直接做（t） |", "|---" * 7 + "|"]
    for nm, g in (("早盤 U 過", [v for v in P if u_turn(v)]), ("跨根同高", [v for v in P if twin(v)]), ("四條符合任一條", [v for v in P if like(v)]), ("整組", P)):
        w = [(v, after(v)) for v in g]
        h = [(v["day"], x[0]) for v, x in w if x]
        e = R.stat([(v["day"], (x[0] if x else 0) - v["r2"]) for v, x in w])
        o.append(f"| {nm} | {len(g)} | {R.stat(Y.pt(g))[1]:+.2%} | {len(h)} | {R.stat(h)[1]:+.2%}（t {R.stat(h)[2]:.1f}） | {sum(x for _, x in h) / len(g):+.2%} | {e[1]:+.2%}（{e[2]:.1f}） |")
    w = [(v, after(v)) for v in P]
    a, b = ([(v["day"], x[0]) for v, x in w if x and (stop(v) and v["x"] <= x[2]) is k] for k in (True, False))
    o += ["", "## 被停損以後，創新高再出現的二攻（事後切的，只算線索）", "",
          f"等得到的 {len(a) + len(b)} 筆，照第二個訊號出現當下分：第一筆已經被停損的 {R.fmt(R.stat(a))}；第一筆還抱著的 {R.fmt(R.stat(b))}。",
          "", "## 照單全做，連輸多久算正常", "", f"從沒抽到的 {len(P):,} 筆用整天整天抽的方式重組 2 萬次（同一天的一起輸贏）。滑價用進出各半檔、合計 0.24% 估。", "",
          "| | 20 筆合起來還是輸的機會 | 60 筆合起來還是輸的機會 | 60 筆裡連輸 5 次以上 | 60 筆裡連輸 7 次以上 |", "|---" * 5 + "|"]
    for nm, cost in (("沒算滑價", 0), ("扣滑價 0.24%", SLIP)):
        o.append(f"| {nm} | " + " | ".join(f"{x:.0%}" for x in luck(P, cost)) + " |")
    ls = [v["r2"] for v in P if stop(v)]
    nr = [v for v in P if CONDS[3][2](v)]
    o += ["", f"被停損的一筆平均賠 {-sum(ls) / len(ls):.1%}；停損價離漲停 1% 以內的，被停損時平均賠 {-sum(v['r2'] for v in nr if stop(v)) / sum(map(stop, nr)):.1%}。",
          f"這 60 張裡賠最多的是 2472（2026-06-18）{min(v['r2'] for v in X):+.2%}，停損離進場 7.5%，你寫的理由就是「停損離漲停近」。"]
    return "\n".join(o) + "\n"


def luck(P: list, cost: float, n: int = 20000, seed: int = 1) -> tuple:
    days: dict = {}
    for v in sorted(P, key=lambda v: (v["day"], v["id"])):
        days.setdefault(v["day"], []).append(v["r2"] - cost)
    g, rng, k = list(days.values()), random.Random(seed), [0] * 4
    for _ in range(n):
        x: list = []
        while len(x) < 60:
            x += rng.choice(g)
        x, c, m = x[:60], 0, 0
        for r in x:
            c = c + 1 if r < 0 else 0
            m = max(m, c)
        for j, hit in enumerate((sum(x[:20]) < 0, sum(x) < 0, m >= 5, m >= 7)):
            k[j] += hit
    return tuple(x / n for x in k)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--labels", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    X, P = load()
    if a.labels:
        print(labels(X, P))
        sys.exit()
    bad = [v["id"] for v in P if abs(play(v, v["i"], v["st"])[0] - v["r2"]) > 1e-9]
    assert not bad, bad[:5]                                                      # 自己重算的進出要和回測一樣
    t = report(X, P)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    print(t)

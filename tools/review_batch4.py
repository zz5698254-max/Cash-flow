"""樣本排查第四批（使用者 12/28 寫完第三批）：全部出自現在主打的那一組「上方區間＋還在 40 均上面」，只問一件事——你要挑掉的，真的比較差嗎。

為什麼：前三批裡這一組有 56 張，使用者跳過 28 張（平均 +0.65%，和這一組全部都做差不多）、會進 21 張 +1.04%、猶豫 7 張 -0.25%；會進減不進 t 0.5，看不出挑得比較好，卻少做一半。
出題：最近兩年、前三批沒抽到的，不看輸贏隨機抽 60 題，同一檔最多 2 題。扣掉備選區的 8 個看盤例子、畫線頁的圖，和停損價在漲停之上的（這種已經確定不做）。
頁面會先講明這一組的平均成績，預設是做；想跳過要寫理由。第三批的「猜空間」沒過門檻，不再問。

寫完怎麼看（使用者開始寫以前寫死，不要改；都用看結果以前的第一次選擇、2 折成本、t 以日期分群）：
① 會進減不進。t ≥2：眼睛有加分，再出一批確認才算數。0<差、t <2：還不能拿來挑，看盤時照訊號做。差 ≤0：這一組不再用眼睛挑，也不再為了找這件事出題。
   不進的不到 10 張就不判。每筆報酬的標準差約 3.2%，兩邊各 30 張時差距要約 1.7% 才會 t ≥2，所以沒過不等於證明沒有。
② 猶豫的另外列，不併進任何一邊。
③ 理由照舊：用過 5 次以上的才訂條件，先對標籤、看成績以前定好，再拿四批都沒抽到的同一組驗證，t 絕對值約 3 才算數。
  python tools/review_batch4.py --draw --seed 20261228  # 抽題，寫進 samples.json（batch 4）並更新 coach.json
  python tools/review_batch4.py --coach                 # 只更新 coach.json（歷史成績改用 2020-04 起的全部資料）
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import history_ext as H  # noqa: E402
import list_age_study as A  # noqa: E402
import review_batch2_study as Q  # noqa: E402
import review_batch3 as T  # noqa: E402
import review_batch3_study as Y  # noqa: E402
import review_rules_study as R  # noqa: E402
import sample_review as S  # noqa: E402
import sj_backtest as B  # noqa: E402
import upper_examples as U  # noqa: E402
import zone_near_study as Z  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import load  # noqa: E402

COACH = f"{B.ROOT}/validation/review/coach.json"
B3 = [x for x in Y.CONDS + Y.CONDS6 if x[0] in ("四均多頭排列", "今天低點在昨低上方 1.5% 內", "現價在昨低上方 3% 內", "已離開區間下緣 0.15 個日振幅以上", "做的區間轉折 9 次以下", "停損距離 0.4 個日振幅以內")]
RULES = [(nm, fn) for nm, _, fn in R.RULES + Q.RULES[1:]] + [(nm, lambda v, f, fn=fn: fn(v["b"])) for nm, _, fn in B3]


def best(v: dict) -> bool:
    """上方區間＋還在 40 均上面；停損價在漲停之上的不算。"""
    return Y.add(v) and v["up"] and v["pos"] == 2


def avoid() -> set:
    """前三批、畫線頁、備選區的 8 個例子（日期, 代號）。"""
    with open(U.OUT, encoding="utf-8") as f:
        return U.used() | {(r["day"], r["code"]) for r in json.load(f)["rows"]}


def pool(D: dict, skip: set) -> list:
    return sorted(k for k, v in D.items() if (v["day"].isoformat(), v["sym"].split(".")[0]) not in skip and best(v) and not v["b"]["over"])


def draw(D: dict, ks: list, n: int, seed: int, per_sym: int = 2) -> list:
    ks, cnt, out = list(ks), {}, []
    random.Random(seed).shuffle(ks)
    for k in ks:
        s = D[k]["sym"]
        if cnt.get(s, 0) < per_sym and len(out) < n:
            cnt[s] = cnt.get(s, 0) + 1
            out.append(k)
    assert len(out) == n
    return out


def finish(r: dict, v: dict) -> dict:
    """加上做的那一區 sz；轉折數照看盤頁的算法（鎖漲停的一字 K 只算一次），顏色才會和盤中一樣。"""
    past = M.signal_past(load(f"{B.ROOT}/data/raw/sj5m/{v['sym']}_5m_sj.json"), v["day"])
    zs = [[*z[:2], z[2] if z[3] else M.recount([tuple(z[:3])], past)[0][2], z[3]] for z in r["z"]]
    sz = [S.rnd(x) for x in Z.sig_zone(v)[:2]]
    assert sz in [z[:2] for z in zs], r["id"]
    return {**r, "z": zs, "sz": sz}


def held(seen: set) -> dict:
    """驗證用：2020-04 起、四批都沒抽到的二攻（昨漲 ≥3%）。
    最近兩年用排查頁自己的快取（20 天＋長期區間，和看盤頁一樣）；history_ext 的 recent 只有 20 天區間，會漏掉一成多、多半是創高的強勢股（12/28 寫完第四批才發現）。"""
    with open(f"{H.HIST}/detail_old.pkl", "rb") as f:
        out = {k: v for k, v in pickle.load(f).items() if v["chg"] >= .03 and v["day"] >= H.START}
    with open(Q.CACHE, "rb") as f:
        out.update(pickle.load(f))
    return {k: v for k, v in out.items() if k not in seen and Y.add(v)}


def scores(P: dict, F: dict, ks: list) -> dict:
    st = lambda q: R.stat([(P[k]["day"], P[k]["r2"]) for k in q])                # noqa: E731
    al, rules = st(ks), []
    for nm, fn in RULES:
        a, b = [k for k in ks if fn(P[k], F[k])], [k for k in ks if not fn(P[k], F[k])]
        x, y = (st(q) if len(q) > 1 else (len(q), 0, 0, 0) for q in (a, b))
        rules.append({"t": nm, "n": x[0], "m": round(x[1], 5), "w": round(x[3], 3), "o": round(y[1], 5)})
    return {"all": {"n": al[0], "m": round(al[1], 5), "w": round(al[3], 3), "stop": round(sum(P[k]["why"] == "stop" for k in ks) / len(ks), 3)}, "rules": rules}


def coach(D: dict, batch: dict) -> dict:
    """揭曉後的對照。第四批的題目和同一組比，其他和全部的二攻比；每筆留差別最大的 4 條；符合或不符合不到 50 筆的不放。"""
    P = held(set(batch))
    F = {k: Q.feats(v) for k, v in P.items()}
    al, up = scores(P, F, list(P)), scores(P, F, [k for k, v in P.items() if v["up"] and v["pos"] == 2 and not v["b"]["over"]])
    hit = {}
    for k in sorted(batch):
        if k in D and Y.add(D[k]):
            c = up if batch[k] == 4 else al
            f, r, n = Q.feats(D[k]), c["rules"], c["all"]["n"]
            hit[k] = sorted((i for i, (_, fn) in enumerate(RULES) if 50 <= r[i]["n"] <= n - 50 and fn(D[k], f)), key=lambda i: -abs(r[i]["m"] - r[i]["o"]))[:4]
    return {**al, "best": up, "hit": hit, "room": T.table(P, set())}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--draw", action="store_true")
    ap.add_argument("--coach", action="store_true")
    ap.add_argument("--seed", type=int, default=20261228)
    ap.add_argument("--n", type=int, default=60)
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    with open(Q.CACHE, "rb") as f:
        D = pickle.load(f)
    with open(S.OUT, encoding="utf-8") as f:
        rows = json.load(f)
    if a.draw:
        rows = [r for r in rows if r["b"] != 4]
        with open(S.OUT, "w", encoding="utf-8", newline="\n") as f:              # 先拿掉舊的第四批，avoid() 才不會擋到自己
            f.write(dump(rows))
        ks = pool(D, avoid())
        ids = draw(D, ks, a.n, a.seed)
        with open(f"{B.ROOT}/data/raw/strong_rows.pkl", "rb") as f:
            pop = {S.sid(r["day"], r["sym"]): r for r in S.population(pickle.load(f))}
        new = [finish(r, D[r["id"]]) for r in S.build([pop[k] for k in ids], 4)]
        rows += new
        with open(S.OUT, "w", encoding="utf-8", newline="\n") as f:
            f.write(dump(rows))
        print(f"可抽 {len(ks)} 筆，抽了 {len(new)} 題、{len({r['code'] for r in new})} 檔；samples.json {os.path.getsize(S.OUT) / 1e6:.2f} MB")
    if a.draw or a.coach:
        c = coach(D, {r["id"]: r["b"] for r in rows})
        with open(COACH, "w", encoding="utf-8", newline="\n") as f:
            json.dump(c, f, ensure_ascii=False, separators=(",", ":"))
        print("全部的二攻", c["all"], "\n這一組", c["best"]["all"])
        for x, y in zip(c["rules"], c["best"]["rules"]):
            print(f"{x['t']}｜{x['n']} 筆 {x['m']:+.2%}，其他 {x['o']:+.2%}｜這一組 {y['n']} 筆 {y['m']:+.2%}，其他 {y['o']:+.2%}")


def dump(rows: list) -> str:
    return "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]\n"


if __name__ == "__main__":
    main()

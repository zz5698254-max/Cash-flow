"""樣本排查第三批（使用者 12/24）：主題題組「進場後還剩多少空間」。

前兩批的理由裡，跟位置有關的互相矛盾：「離日高殺很多了／在跌停板附近／早盤跌太快」是跌太多不做，「四均下／四均空頭發散」卻是跌了才做。
量法（在兩批都沒抽到的 2,081 筆裡比過十幾種）：出訊號時離 5 分 K 40 均多遠，除以這檔平常一天的振幅（前 20 天平均）。越低，後面越跌不動。
「今天振幅用掉幾成」「離日高多遠」都沒有關係，不拿來分組。關係不強（排名相關約 0.1），所以才要看使用者的眼睛能不能補上。

出題：三種位置各 20 題，每種位置裡昨漲 3～5%／5～9.5%／漲停的比例相同（7／8／5），不看輸贏隨機抽，順序打散；抽過的不重複，同一檔最多 2 題。
每題多問一個「你覺得還會跌多少」：小＝不到 1%、普通＝1～2.5%、大＝2.5% 以上（從進場價到出場前的最低點）。頁面存在 reviews/<id> 的 room：1／2／3。

寫完怎麼看（使用者開始寫以前寫死，不要改）：
① 頁面會告訴使用者位置和歷史成績，所以主要看「同一種位置裡面」猜的空間（1～3）和實際最多跌多少的排名相關，t ≥2 才算眼睛看得出位置以外的東西；
   不分位置的相關只當參考，和「只看位置」的相關並列。
② 三種位置裡，會進減不進的平均。
③ 新理由照舊：先對標籤定條件，再拿沒抽到的訊號驗證。
2020-04～2024-12 的舊資料抓完後另外驗一條（12/24 看到舊資料以前寫死）：還在 40 均上面的比掉到下面一段的好，2 折成本，t ≥2.4；最多跌多少一併列出。
  python tools/review_batch3.py --table                # 三種位置的歷史成績
  python tools/review_batch3.py --draw --seed 20261225  # 抽題，寫進 samples.json（batch 3）並更新 coach.json
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import list_age_study as A  # noqa: E402
import ma_study as MA  # noqa: E402
import review_batch2_study as Q  # noqa: E402
import review_rules_study as R  # noqa: E402
import sample_review as S  # noqa: E402
import sj_backtest as B  # noqa: E402

CUT = (-.30, .10)                                                                # 幾個日振幅；約略把沒抽到的分成三等份
NAMES = ("已經掉到 40 均下面一段", "在 40 均附近", "還在 40 均上面")
ROOM = (.01, .025)
CHG = ((.03, .05, 7), (.05, .095, 8), (.095, 1, 5))


def dist(v: dict) -> float:
    """出訊號那根收盤離 40 均幾個日振幅。"""
    c = [b[4] for b in v["d"][:v["i"] + 1]]
    k = v["k"][-20:]
    return (c[-1] / MA.mas(v["pre"], c)[40][-1] - 1) / (sum((x[1] - x[2]) / x[3] for x in k) / len(k))


def place(v: dict) -> int:
    d = dist(v)
    return 0 if d <= CUT[0] else 1 if d <= CUT[1] else 2


def drop(v: dict) -> float:
    """進場價到出場前的最低點；停損那根先高還是先低看不出來，不算。"""
    bs = v["d"][v["e"]:v["x"] + (v["why"] != "stop")]
    return max(0., 1 - min((b[3] for b in bs), default=v["px"]) / v["px"])


def draw(D: dict, seed: int, used: set, per_sym: int = 2) -> list:
    ks = sorted(k for k in D if k not in used)
    rng = random.Random(seed)
    rng.shuffle(ks)
    cnt, out = {}, []
    for g in range(3):
        for a, b, n in CHG:
            for k in ks:
                s = D[k]["sym"]
                if n and a <= D[k]["chg"] < b and cnt.get(s, 0) < per_sym and place(D[k]) == g:
                    out.append(k)
                    cnt[s], n = cnt.get(s, 0) + 1, n - 1
            assert not n
    rng.shuffle(out)
    return out


def table(D: dict, seen: set) -> list:
    out = []
    for g in range(3):
        ks = [k for k in D if k not in seen and place(D[k]) == g]
        n, m, t, w = R.stat([(D[k]["day"], A.cheap(D[k]["ret"])) for k in ks])
        f = [drop(D[k]) for k in ks]
        out.append({"t": NAMES[g], "n": n, "m": round(m, 5), "w": round(w, 3), "f": round(sum(f) / n, 4), "big": round(sum(x >= ROOM[1] for x in f) / n, 3),
                    "small": round(sum(x < ROOM[0] for x in f) / n, 3), "stop": round(sum(D[k]["why"] == "stop" for k in ks) / n, 3), "tt": round(t, 1)})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--table", action="store_true")
    ap.add_argument("--draw", action="store_true")
    ap.add_argument("--seed", type=int, default=20261225)
    a = ap.parse_args(argv)
    with open(Q.CACHE, "rb") as f:
        D = pickle.load(f)
    with open(S.OUT, encoding="utf-8") as f:
        old = [r for r in json.load(f) if r["b"] != 3]
    seen = {r["id"] for r in old}
    if a.draw:
        ids = draw(D, a.seed, seen)
        with open(f"{B.ROOT}/data/raw/strong_rows.pkl", "rb") as f:
            rows = {S.sid(r["day"], r["sym"]): r for r in S.population(pickle.load(f))}
        new = S.build([rows[k] for k in ids], 3)
        seen |= set(ids)
        with open(S.OUT, "w", encoding="utf-8", newline="\n") as f:
            f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in old + new) + "\n]\n")
        with open(f"{B.ROOT}/validation/review/coach.json", "w", encoding="utf-8", newline="\n") as f:
            json.dump({**Q.coach(D, seen), "room": table(D, seen)}, f, ensure_ascii=False, separators=(",", ":"))
        return print(f"抽了 {len(new)} 題，{len({r['code'] for r in new})} 檔；samples.json {os.path.getsize(S.OUT) / 1e6:.2f} MB")
    if a.table:
        for r in table(D, seen):
            print(r)


if __name__ == "__main__":
    main()

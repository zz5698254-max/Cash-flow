"""選股條件「收盤附近要有區間」該只看上方，還是上下都看（使用者 12/28 問 5388 引出來的，事前沒有寫死門檻，只算線索）。

資料：old_check.py 的快取（2020-04～2024-12 用 20 天區間；最近兩年扣掉排查過的、用 20 天＋長期區間），昨漲 ≥3% 的二攻。
分組：離昨收 3 個寬度（1.7%×3＝5.1%）以內——收盤所在或上方有區／上方沒有、下方有／上下都沒有。成本 2 折，沒算滑價。
  python tools/zone_near_study.py          # 快取不在就先跑 old_check.py 和 old_check.py --recent
"""
from __future__ import annotations

import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import history_ext as H  # noqa: E402
import review_rules_study as R  # noqa: E402
import zone_tool as ZT  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CUT_COST = .00435 - .00207                                                       # 快取扣的是不打折的成本


def side(pc: float, zones: list) -> str:
    return {"上": "上方或收盤所在", "下": "只有下方", "": "上下都沒有"}[ZT.near_zone(pc, zones)[0]]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sets = {}
    for lab, n in (("2020-04～2024-12", "old"), ("最近兩年", "recent")):
        with open(os.path.join(ROOT, "data", "raw", "nightly", "hist", f"detail_{n}.pkl"), "rb") as f:
            sets[lab] = [v for v in pickle.load(f).values() if v["chg"] >= .03 and v["day"] >= H.START]
    sets["合計"] = [v for x in sets.values() for v in x]
    print("| 期間 | 離昨收 5.1% 內的區間 | 筆數 | 每筆（2 折） | t | 勝率 | 停損率 | 和「上方或收盤所在」的差（t） |\n" + "|---" * 8 + "|")
    for lab, vs in sets.items():
        g = {k: [v for v in vs if side(v["pc"], v["z"]) == k] for k in ("上方或收盤所在", "只有下方", "上下都沒有")}
        p = {k: [(v["day"], v["ret"] + CUT_COST) for v in x] for k, x in g.items()}
        for k, x in g.items():
            s = R.stat(p[k])
            d = R.diff_t(p[k], p["上方或收盤所在"]) if k != "上方或收盤所在" and x else None
            print(f"| {lab} | {k} | {s[0]} | {s[1]:+.2%} | {s[2]:.1f} | {s[3]:.0%} | {sum(v['why'] == 'stop' for v in x) / max(1, len(x)):.0%} | {f'{d[0]:+.2%}（{d[1]:.1f}）' if d else '—'} |")


if __name__ == "__main__":
    main()

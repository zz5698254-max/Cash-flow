"""選股條件「收盤附近要有區間」該只看上方，還是上下都看（使用者 12/28 問 5388 引出來的，事前沒有寫死門檻，只算線索）。

資料：old_check.py 的快取（2020-04～2024-12 用 20 天區間；兩段都只有 20 天區間，最近兩年扣掉排查過的；12/28 補上長期區間的訊號重算，結論和平均幾乎不變），昨漲 ≥3% 的二攻。
分組：離昨收 3 個寬度（1.7%×3＝5.1%）以內——收盤所在或上方有區／上方沒有、下方有／上下都沒有。成本 2 折，沒算滑價。
第二張表：訊號做在昨收上方（含收盤所在）還是下方的區間 × 當時離 40 均多遠（使用者 12/28 問兩個說法矛盾）；live_server.MA_AVG 用這裡的數字。
  python tools/zone_near_study.py          # 快取不在就先跑 old_check.py 和 old_check.py --recent
"""
from __future__ import annotations

import datetime as dt
import os
import pickle
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import history_ext as H  # noqa: E402
import review_batch3 as T3  # noqa: E402
import review_rules_study as R  # noqa: E402
import zone_tool as ZT  # noqa: E402
import zone_tool_mobile as M  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CUT_COST = .00435 - .00207                                                       # 快取扣的是不打折的成本


def side(pc: float, zones: list) -> str:
    return {"上": "上方或收盤所在", "下": "只有下方", "": "上下都沒有"}[ZT.near_zone(pc, zones)[0]]


def sig_zone(v: dict) -> tuple | None:
    """重跑二攻，找出訊號用的是哪一區；和快取的停損對不起來（快取的區間取過整）就回 None。"""
    t0 = int(dt.datetime.combine(v["day"], dt.time(9), dt.timezone(dt.timedelta(hours=8))).timestamp())
    hit, _ = M.second_signal([M.Bar(t0 + b[0] * 300, *b[1:6]) for b in v["d"][:v["i"] + 1]], v["pc"],
                             [tuple(z[:3]) for z in v["z"]], M.SECOND_LAST)
    return hit[2] if hit and hit[0] == v["i"] and abs(hit[1] - v["st"]) < 1e-6 else None


def cross(sets: dict) -> None:
    n = 0
    for v in sets["合計"]:
        z = sig_zone(v)
        n += z is None
        v["low"], v["pos"], v["lim"] = None if z is None else z[1] < v["pc"], T3.place(v), v["chg"] >= .095
    print(f"\n對不出是哪一區的 {n} 筆不算。\n\n| 期間 | 訊號做在 | 全部 | 40 均上面 | 40 均附近 | 40 均下面一段 | 下面一段・昨漲停 | 下面一段・其他 | 上面－下面一段（t） |\n" + "|---" * 9 + "|")

    def cell(g: list) -> str:
        s = R.stat([(v["day"], v["ret"] + CUT_COST) for v in g])
        return f"{s[0]} 筆 {s[1]:+.2%}（t {s[2]:.1f}）" if s[0] > 1 else f"{s[0]} 筆"
    for lab, vs in sets.items():
        for low in (False, True):
            g = [v for v in vs if v["low"] is low]
            p = [[v for v in g if v["pos"] == k] for k in range(3)]
            d = R.diff_t(*([(v["day"], v["ret"]) for v in p[k]] for k in (2, 0)))
            print(f"| {lab} | {'昨收下方' if low else '收盤所在或上方'} | " + " | ".join(map(cell, (g, p[2], p[1], p[0], [v for v in p[0] if v["lim"]], [v for v in p[0] if not v["lim"]])))
                  + f" | {d[0]:+.2%}（{d[1]:.1f}） |")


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

    cross(sets)


if __name__ == "__main__":
    main()

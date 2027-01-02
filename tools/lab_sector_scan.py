"""「今天第二強的族群」掃描（族群排名在 lab_sector.py）。**只看 A 樣本**；盤中的 A 只有 2024-12～2025-06，昨天排名的 2020 起。

看成績以前寫死的（只先數過筆數）：
  進出、能做的價格範圍、對照的挑法都和 lab_group2_scan 一樣：停損半個日振幅、抱到 13:20，空只做平盤～+6%、多只做 +8% 以下；對照＝同一天、同一根、同方向、昨漲 ≥3% 與否一樣的其他股票
  盤中：09:15、10:00 各看一次，做那個族群裡所有上名單的股票
    官方產業（14 類左右）：最強、第二強做空；最強、第二強、第二弱、最弱做多
    自動分群（31～43 群，一名的筆數太少）：第 1 強、第 2～4 強，做空、做多
  昨天的產業排名，09:05 空（昨漲 ≥3%）：最強、第二強、第三強、最弱三名
  共 24 種，A 要：≥200 筆、平均 >0、t ≥2.87（0.05÷24）、贏對照 t ≥2
  另外一個從上一批名次表（lab_group2_scan rank）挑出來的：產業裡最強那檔 09:15 空。A 的成績是挑出來的不算數，只看有沒有贏對照 t ≥2，有才正式看 B
  弱族群放空（產業最弱、第二弱合起來）筆數不到 200，只描述

  python tools/lab_sector_scan.py
"""
from __future__ import annotations

import os
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lab as L  # noqa: E402
import lab_group as G  # noqa: E402
import lab_group2 as E  # noqa: E402
import lab_group2_scan as C  # noqa: E402
import lab_sector as S  # noqa: E402

NEED = 2.87
TIME = {2: "09:15", 11: "10:00"}


def strong(kind: str, a: int, b: int):
    return lambda c: (v := S.rank(c, kind)) is not None and a <= v[0] <= b


def weak(a: int, b: int):
    return lambda c: (v := S.rank(c, "i")) is not None and a <= v[1] <= b


def ytd(k: int, a: int, b: int):
    return lambda c: (v := S.yrank(c)) is not None and a <= v[k] <= b


def leader(c) -> bool:
    f = G.at(c, "i")
    return bool(f and f["n"] >= E.MINN and f["above"] == 0)


EVENTS: dict = {}                                                               # 名字: (方向, 第幾根, 條件, 昨天的？)
for _i, _t in TIME.items():
    EVENTS[f"{_t} 空 最強產業"] = (-1, _i, strong("i", 1, 1), False)
    EVENTS[f"{_t} 空 第二強產業"] = (-1, _i, strong("i", 2, 2), False)
    EVENTS[f"{_t} 空 第 1 強分群"] = (-1, _i, strong("k", 1, 1), False)
    EVENTS[f"{_t} 空 第 2～4 強分群"] = (-1, _i, strong("k", 2, 4), False)
    EVENTS[f"{_t} 多 最強產業"] = (1, _i, strong("i", 1, 1), False)
    EVENTS[f"{_t} 多 第二強產業"] = (1, _i, strong("i", 2, 2), False)
    EVENTS[f"{_t} 多 第二弱產業"] = (1, _i, weak(2, 2), False)
    EVENTS[f"{_t} 多 最弱產業"] = (1, _i, weak(1, 1), False)
    EVENTS[f"{_t} 多 第 1 強分群"] = (1, _i, strong("k", 1, 1), False)
    EVENTS[f"{_t} 多 第 2～4 強分群"] = (1, _i, strong("k", 2, 4), False)
EVENTS["09:05 空 昨天最強產業"] = (-1, 0, ytd(0, 1, 1), True)
EVENTS["09:05 空 昨天第二強產業"] = (-1, 0, ytd(0, 2, 2), True)
EVENTS["09:05 空 昨天第三強產業"] = (-1, 0, ytd(0, 3, 3), True)
EVENTS["09:05 空 昨天最弱三名產業"] = (-1, 0, ytd(1, 1, 3), True)
COUNT = len(EVENTS)
EVENTS["（另外）產業裡最強那檔 09:15 空"] = (-1, 2, leader, False)
for _i, _t in TIME.items():
    EVENTS[f"（只描述）{_t} 空 最弱兩名產業"] = (-1, _i, weak(1, 2), False)


class Idea:
    def __init__(self, nm: str):
        self.side, self.i, self.f, _ = EVENTS[nm]

    def entry(self, c):
        return E.order(c, self.side) if c.i == self.i and E.room(c, self.side) and self.f(c) else None


def part(k: int) -> list:
    out = []
    for r in C.shard(k):
        for nm, (side, i, _, y) in EVENTS.items():
            if y and r["chg"] < .03 or not y and r["day"] < G.SINCE:
                continue
            if (t := L.play(r, Idea(nm))):
                out.append({"nm": nm, "day": r["day"], "sym": r["sym"], "hot": r["chg"] >= .03, "i": i, "side": side, "r": t["r"], "g": t["g"], "why": t["why"], "lock": r["bars"][-1][4] >= L.M.below_tick(r["pc"] * 1.1 + 1e-6) - 1e-9})
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    with Pool(L.JOBS) as p:
        X = [v for x in p.map(part, range(L.JOBS)) for v in x]
        want: dict = {}
        for v in X:
            want.setdefault(v["day"], set()).add((v["i"], v["side"], False))
        K = [v for x in p.map(C.control, [(k, want) for k in range(L.JOBS)]) for v in x]
    for nm in EVENTS:
        x = [v for v in X if v["nm"] == nm]
        if len(x) < 30:
            print(f"{nm}：{len(x)} 筆，太少")
            continue
        m, t = L.tstat([(v["day"], v["r"]) for v in x])
        z = C.match(x, K)
        d, dt = L.tstat(z) if len(z) > 1 else (0., 0.)
        ok = "贏對照" * (dt >= 2) or "沒贏對照" if nm[0] == "（" else "過" if len(x) >= 200 and m > 0 and t >= NEED and dt >= 2 else "沒過"
        print(f"{nm}：{len(x)} 筆 {m:+.2%} t {t:.1f}（不算成本 {sum(v['g'] for v in x) / len(x):+.2%}）｜贏對照 {d:+.2%} t {dt:.1f}（{len(z)} 筆）｜停損 {sum(v['why'] in ('stop', 'stuck') for v in x) / len(x):.0%} 收漲停 {sum(v['lock'] for v in x) / len(x):.0%} {ok}")


if __name__ == "__main__":
    main()

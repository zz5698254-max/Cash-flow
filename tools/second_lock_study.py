"""二攻的訊號出來以前，股價已經衝到多高、多早衝到，能不能拿來避開鎖漲停（使用者 2027-01-02 同意）。**只看 A 那段**（2020-04～2023-06＋2024-12～2025-06）。

由來：第 20 輪看到昨漲 ≥3% 的股票，早上越早收上 +5%／+7%，收漲停的機率越高（09:05 就到 +7% 的 64%，10:30 以後才到的 22%）。
看成績以前寫死的：
  資料＝全部二攻（review_batch4.held）裡進場價在平盤以上、空得到的；另外分開看主打那組（上方區間＋還在 40 均上面、停損沒超過漲停）
  危險＝訊號那根收完以前（含），有任何一根在 09:30 以前收上 +5%（相對昨收）；其他＝不危險
  看三件事：收漲停比例、停損比例、扣 2 折手續費＋稅＋進出滑半檔的平均
  值得往下驗（要再問使用者同意看 2023-07 以後）要三條都過：① 危險的收漲停比例 ≥ 其他的 2 倍 ② 危險的平均 ≤0 ③ 全部二攻的差 t ≥2，而且主打那組同方向
  另外列出：衝到過的最高收盤（<3、3～5、5～7、≥7%）×（09:30 以前／以後），只描述、不拿來挑

  python tools/second_lock_study.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import flat_exit_study as F  # noqa: E402
import heat_second_check as H  # noqa: E402
import lab as L  # noqa: E402

EARLY, LEVEL = 6, .05                                                           # 09:30 那根＝6


def reach(bars: list, e: int, pc: float, lv: float) -> int | None:
    """進場那根（第 e 個）以前，第一次收上 lv 的是第幾根（09:00＝0）。"""
    return next((b[0] for b in bars[:e] if b[4] / pc - 1 >= lv), None)


def rows() -> list:
    ok = {(p["day"], p["sym"]): p["slip"] for p in F.G.load()[0] if F.G.nox(p)}
    out = []
    for v in F.T.F.held(set()).values():
        k = (v["day"], v["sym"])
        if L.gate_of(v["day"]) != "A" or k not in ok or v["px"] < v["pc"] - 1e-9:
            continue
        d, e, pc = v["d"], v["e"], v["pc"]
        t = reach(d, e, pc, LEVEL)
        up = L.M.below_tick(pc * 1.1 + 1e-6)
        out.append({"day": v["day"], "sym": v["sym"], "main": bool(v["up"] and v["pos"] == 2 and not v["b"]["over"]), "risk": t is not None and t < EARLY, "max": max(b[4] for b in d[:e]) / pc - 1 if e else 0.,
                    "when": reach(d, e, pc, max(b[4] for b in d[:e]) / pc - 1) if e else 0, "x": v["px"] / pc - 1, "lock": d[-1][4] >= up - 1e-9, "stop": v["why"] == "stop", "r": v["r2"] - ok[k]})
    return out


def line(x: list) -> str:
    if len(x) < 15:
        return f"{len(x):4} 筆 —"
    m, t = L.tstat([(v["day"], v["r"]) for v in x])
    return f"{len(x):4} 筆 {m:+.2%}（t {t:.1f}） 收漲停 {sum(v['lock'] for v in x) / len(x):.0%} 停損 {sum(v['stop'] for v in x) / len(x):.0%} 賠 5% 以上 {sum(v['r'] <= -.05 for v in x) / len(x):.1%}"


def judge(x: list, main: list) -> dict:
    a, b = ([v for v in x if v["risk"] == w] for w in (True, False))
    c, d = ([v for v in main if v["risk"] == w] for w in (True, False))
    lk = lambda q: sum(v["lock"] for v in q) / max(1, len(q))                    # noqa: E731
    f = lambda p, q: H.diff([(v["day"], v["r"]) for v in p], [(v["day"], v["r"]) for v in q])  # noqa: E731
    r = {"收漲停 ≥2 倍": lk(a) >= 2 * lk(b) and lk(a) > 0, "危險的平均 ≤0": L.tstat([(v["day"], v["r"]) for v in a])[0] <= 0, "差 t ≤ −2": f(a, b)[1] <= -2, "主打同方向": f(c, d)[0] < 0}
    return {**r, "值得往下驗": all(r.values())}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    X = rows()
    M = [v for v in X if v["main"]]
    for nm, x in (("全部二攻（平盤以上）", X), ("主打那組", M)):
        print(f"== {nm} {line(x)}")
        a, b = ([v for v in x if v["risk"] == w] for w in (True, False))
        d, t = H.diff([(v["day"], v["r"]) for v in a], [(v["day"], v["r"]) for v in b])
        print(f"  危險（09:30 前收上 +5%） {line(a)}\n  其他                     {line(b)}\n  差 {d:+.2%}（t {t:.1f}）")
        for lo, hi, n in ((-1, .03, "最高 <3%"), (.03, .05, "3～5%"), (.05, .07, "5～7%"), (.07, 1, "≥7%")):
            g = [v for v in x if lo <= v["max"] < hi]
            print(f"    {n:7} 09:30 前到 {line([v for v in g if v['when'] < EARLY])}\n            之後才到   {line([v for v in g if v['when'] >= EARLY])}")
    print(judge(X, M))


if __name__ == "__main__":
    main()

"""現行二攻配族群強弱：做跟漲股、第二強，會不會比做龍頭好（使用者 2027-01-02 同意）。**先只看 A**（2020-04～2023-06＋2024-12～2025-06）。

看成績以前寫死的：
  資料＝全部二攻（review_batch4.held）裡進場價在平盤以上、空得到的，扣 2 折手續費＋稅＋進出滑半檔；另外看主打那組（上方區間＋還在 40 均上面、停損沒超過漲停）
  族群＝lab_group 的連動群（昨天以前 60 天漲跌最像的 8 檔），用昨天收盤的強弱，2020 起都有
  四種分法（左邊是我猜比較好空的）：
    ① 跟漲＝昨天族群裡有比自己強的；比 龍頭＝自己最強
    ② 龍頭漲停、自己沒有＝族群昨天有漲停、自己漲不到 9.5%；比 其他
    ③ 第二強＝昨天剛好一檔比自己強；比 其他
    ④ 族群一起漲＝昨天族群有一半以上漲 ≥3%；比 其他
  值得往下驗（B）要全過：兩邊都 ≥100 筆、差 t ≥2.50（0.05÷4，雙邊）、左邊平均 >0 而且 t ≥2、主打那組同方向
  B 過＝同方向、差 t ≥2；B 過才看 C，C 要同方向。一種都沒過就不換切點
  訊號當下的盤中族群（2024-12 起才有，A 只有 135 筆左右）：自己是最強／第二強／其他，只描述、不拿來定規則
結果（2027-01-02）：四種都沒過 A，B、C 沒看（knowledge/lab/notes.md 第 24 輪）

  python tools/second_group_study.py        # 只印 A
  python tools/second_group_study.py B      # A 有過的才印
"""
from __future__ import annotations

import os
import sys
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import flat_exit_study as F  # noqa: E402
import heat_second_check as H  # noqa: E402
import lab as L  # noqa: E402
import lab_group as G  # noqa: E402

NEED, MINN = 2.50, 100
SPLITS = (("跟漲｜龍頭", lambda v: v["y"]["above"] >= 1), ("龍頭漲停自己沒有｜其他", lambda v: v["y"]["lock"] >= 1 and v["chg"] < .095),
          ("第二強｜其他", lambda v: v["y"]["above"] == 1), ("族群一起漲｜其他", lambda v: v["y"]["up3"] * 2 >= v["y"]["n"]))


def rows(gates: str = "A") -> dict:
    ok = {(p["day"], p["sym"]): p["slip"] for p in F.G.load()[0] if F.G.nox(p)}
    out: dict = {g: [] for g in gates}
    for v in F.T.F.held(set()).values():
        k, g = (v["day"], v["sym"]), L.gate_of(v["day"])
        if g not in out or k not in ok or v["px"] < v["pc"] - 1e-9:
            continue
        d, e, pc = v["d"], v["e"], v["pc"]
        y = G.yday(NS(day=v["day"], sym=v["sym"]))
        if not y or not e:
            continue
        up = L.M.below_tick(pc * 1.1 + 1e-6)
        out[g].append({"day": v["day"], "sym": v["sym"], "main": bool(v["up"] and v["pos"] == 2 and not v["b"]["over"]), "chg": v["chg"], "y": y,
                       "c": G.at(NS(day=v["day"], sym=v["sym"], pc=pc, i=d[e - 1][0], bars=d[:e])) if v["day"] >= G.SINCE else None,
                       "lock": d[-1][4] >= up - 1e-9, "stop": v["why"] == "stop", "r": v["r2"] - ok[k]})
    return out


def pairs(x: list) -> list:
    return [(v["day"], v["r"]) for v in x]


def line(x: list) -> str:
    if len(x) < 10:
        return f"{len(x):4} 筆 —"
    m, t = L.tstat(pairs(x))
    return f"{len(x):4} 筆 {m:+.2%}（t {t:.1f}） 收漲停 {sum(v['lock'] for v in x) / len(x):.0%} 停損 {sum(v['stop'] for v in x) / len(x):.0%}"


def cut(x: list, f) -> tuple:
    return [v for v in x if f(v)], [v for v in x if not f(v)]


def judge(x: list, f) -> dict:
    (a, b), (c, d) = cut(x, f), cut([v for v in x if v["main"]], f)
    if min(map(len, (a, b, c, d))) < 2:
        return {"過": False}
    m, t = L.tstat(pairs(a))
    r = {f"兩邊 ≥{MINN} 筆": min(len(a), len(b)) >= MINN, f"差 t ≥{NEED}": H.diff(pairs(a), pairs(b))[1] >= NEED, "左邊賺、t ≥2": m > 0 and t >= 2, "主打同方向": H.diff(pairs(c), pairs(d))[0] > 0}
    return {**r, "過": all(r.values())}


def show(x: list) -> None:
    for nm, f in SPLITS:
        print(f"\n== {nm}")
        for who, z in (("全部二攻", x), ("主打那組", [v for v in x if v["main"]])):
            a, b = cut(z, f)
            d, t = H.diff(pairs(a), pairs(b)) if min(len(a), len(b)) > 1 else (0., 0.)
            print(f"  {who} 左 {line(a)}\n           右 {line(b)}\n           差 {d:+.2%}（t {t:.1f}）")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    B = sys.argv[1:] == ["B"]
    R = rows("AB" if B else "A")
    A = R["A"]
    print(f"A 全部二攻 {line(A)}\n  主打那組 {line([v for v in A if v['main']])}")
    show(A)
    J = [(nm, f, judge(A, f)) for nm, f in SPLITS]
    print()
    for nm, _, j in J:
        print(nm, j)
    z = [v for v in A if v["c"]]
    print(f"\n訊號當下的盤中族群（只描述） {line(z)}")
    for nm, f in (("最強", lambda c: c["above"] == 0), ("第二強", lambda c: c["above"] == 1), ("第三強以後", lambda c: c["above"] >= 2), ("族群有漲停", lambda c: c["lock"] >= 1), ("族群平均是跌的", lambda c: c["mean"] < 0)):
        print(f"  {nm:8} {line([v for v in z if f(v['c'])])}")
    if B:
        for nm, f, j in J:
            if j["過"]:
                a, b = cut(R["B"], f)
                d, t = H.diff(pairs(a), pairs(b))
                print(f"\nB {nm}\n  左 {line(a)}\n  右 {line(b)}\n  差 {d:+.2%}（t {t:.1f}） {'過' if d > 0 and t >= 2 else '沒過'}")


if __name__ == "__main__":
    main()

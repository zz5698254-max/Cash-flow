"""過關想法的壓力測試：只算帳上「已經看過」的那幾關，不會偷看還沒看的（使用者 2027-01-02：注意避開鎖漲停的風險）。

  python tools/lab_stress.py <代號> [<代號>…]
欄位：淨＝實驗室的成績；滑2倍＝進出各滑一檔；停損差＝被停損的改用那根 K 收盤價和停損價較差的成交、再加滑 2 倍；關＝收漲停買不回來的筆數；碰漲停＝還抱著的時候碰到漲停；
  最差＝單筆最慘；回落＝每筆同金額、依日期累加的最大回落（單筆金額的倍數）；同日最多＝同一天最多幾筆（要多少資金）
"""
from __future__ import annotations

import pickle
import sys
from multiprocessing import Pool

import lab as L


def part(job: tuple) -> list:
    name, g, k = job
    idea = L.load_idea(f"{L.IDEAS}/{name}.py")
    with open(f"{L.CACHE}/{g}{k}.pkl", "rb") as f:
        D = pickle.load(f)
    with open(f"{L.CACHE}/base.pkl", "rb") as f:
        B = pickle.load(f)
    out = []
    for r in D:
        got: list = []

        class Spy:                                                              # 記下進場那根和停損
            @staticmethod
            def entry(c):
                s = idea.entry(c)
                if s and not got:
                    got.append((len(c.bars), s[1]))
                return s
        if hasattr(idea, "manage"):
            Spy.manage = staticmethod(idea.manage)
        t = L.play(r, Spy, B.get((r["day"], r["sym"])))
        if not t:
            continue
        m, st = got[0]
        b, side, up = r["bars"][m:], t["side"], L.M.below_tick(r["pc"] * 1.1 + 1e-6)
        px = b[0][1]
        ex = px * (1 + side * t["g"])
        tk = (L.M.tick(px) + L.M.tick(ex)) / 2 / px
        bad = 0.
        held = b
        if t["why"] == "stop":
            j = next(i for i, q in enumerate(b) if (q[2] >= st - 1e-9 if side < 0 else q[3] <= st + 1e-9))
            held = b[:j + 1]
            bad = max(0., side * (ex - b[j][4]) / px)
        out.append({**t, "r2": t["r"] - tk, "r3": t["r"] - tk - bad, "touch": side < 0 and any(q[2] >= up - 1e-9 for q in held)})
    return out


def line(T: list, g: str) -> str:
    day: dict = {}
    cnt: dict = {}
    for t in T:
        day[t["day"]] = day.get(t["day"], 0) + t["r"]
        cnt[t["day"]] = cnt.get(t["day"], 0) + 1
    top = s = dd = 0.
    for d in sorted(day):
        s += day[d]
        top = max(top, s)
        dd = min(dd, s - top)
    st = [L.tstat([(t["day"], t[k]) for t in T]) for k in ("r", "r2", "r3")]
    return (f"  {g} {len(T)} 筆 淨 {st[0][0]:+.2%}(t {st[0][1]:.1f}) 滑2倍 {st[1][0]:+.2%}(t {st[1][1]:.1f}) 停損差 {st[2][0]:+.2%}(t {st[2][1]:.1f}) 勝率 {sum(t['r'] > 0 for t in T) / len(T):.0%} "
            f"關 {sum(t['why'] == 'stuck' for t in T)} 碰漲停 {sum(t['touch'] for t in T)} 最差 {min(t['r'] for t in T):+.1%} 回落 {dd:.2f} 合計 {s:+.2f} 同日最多 {max(cnt.values())}")


def trades(name: str, g: str) -> list:
    with Pool(L.JOBS) as p:
        return [t for x in p.map(part, [(name, g, k) for k in range(L.JOBS)]) for t in x]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    seen = {(r["id"], r["gate"]) for r in L.ledger()}
    for n in sys.argv[1:]:
        print(n, L.load_idea(f"{L.IDEAS}/{n}.py").META["name"])
        for g in "ABC":
            if (n, g) in seen:
                print(line(trades(n, g), g), flush=True)


if __name__ == "__main__":
    main()

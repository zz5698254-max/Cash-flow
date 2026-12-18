"""§7.17：出場也用同一套「拉回／反彈 N 檔」邏輯（使用者 12/18 說明）。

進場：§7.16 的 1 分 K 二攻不過（攻擊結束＝拉回 ≥ N 檔，N＝8 或 10），確認後下一根開盤空。
第一出場點（停損，盤中碰到就出）：
  上緣  max(區間上緣, 碰進來以來最高)＋1 檔（§7.16 用的）
  前高  一攻高 H1＋1 檔（H1 在上緣以下時比較緊）
第二出場點（止穩回補）：下攻兩次失敗＝把進場的二攻不過倒過來看
  1. 往下碰到「另一個區間」（進場區間下面的區間：上緣 < 進場區間下緣；從上面碰進來）。
  2. 一次下攻結束：從這段最低點反彈 ≥ M 檔 → 低點 L1。
  3. 反彈結束：從反彈高點拉回 ≥ M 檔。
  4. 二次下攻結束：再反彈 ≥ M 檔，而且這段最低 L2 ≥ L1（沒破前低）→ 止穩，下一根開盤回補。
     L2 跌破 L1 → 當成新的一次下攻；收在下面區間的下緣以下 → 這個區間作廢（等更下面的區間）。
  變化：
    區間止穩      一定要在下面的區間裡（上面的規則）
    任何地方止穩  不管區間，進場後就開始數（看區間有沒有用）
    半倉          一半在區間止穩回補、一半抱到收盤
  都沒有出場就抱到最後一根收盤。M 試 4、6、8、10、12、16。
對照：同一批進場抱到收盤；09:05 開盤盲空（不停損）＋區間止穩回補。
成本 0.435%（來回）。選股同 §7.16。

  python3 tools/tick_exit_study.py              # 週轉＋張數＋昨漲 ≥1%
  python3 tools/tick_exit_study.py --all-days   # 只看週轉＋張數
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tick_attack_study as TA  # noqa: E402
from intraday import minute_of, tick  # noqa: E402
from zone_playbook import net_ret  # noqa: E402

ENTRY_NS = (8, 10)
EXIT_MS = (4, 6, 8, 10, 12, 16)
STOPS = ("上緣", "前高")


def support_confirm(bars: list, start: int, n: int, zone: tuple | None = None) -> int | None:
    """從 start 開始找「下攻兩次失敗」：回傳確認那根的 index（下一根開盤回補），沒有就 None。
    zone＝(lo2, hi2)：要從上面碰進這個區間才開始數，收在 lo2 以下就作廢重來；None＝進場後就開始數。"""
    st = None
    for i in range(start, len(bars)):
        b = bars[i]
        if st is None:
            if zone is not None:
                ref = bars[i - 1].close if i > start else None
                if not (b.low <= zone[1] and (ref is None or ref > zone[1])):
                    continue
            st = {"mode": "down", "cur": b.low, "L1": None, "rallied": False}
        if zone is not None and b.close < zone[0]:
            st = None
            continue
        if st["mode"] == "down":
            st["cur"] = min(st["cur"], b.low)
            c = st["cur"]
            if b.high >= c + n * tick(c):                 # 下攻結束（反彈 ≥ M 檔）
                if st["L1"] is None or c < st["L1"]:
                    st.update(L1=c, rallied=False)        # 第一次下攻，或破了前低 → 新的一次
                elif st["rallied"]:
                    return i                              # 二次下攻沒破 L1 → 止穩
                st.update(mode="up", cur=b.high)
        else:
            st["cur"] = max(st["cur"], b.high)
            c = st["cur"]
            if b.low <= c - n * tick(c):                  # 反彈結束（拉回 ≥ M 檔）
                if st["L1"] is not None:
                    st["rallied"] = True
                st.update(mode="down", cur=b.low)
    return None


def zone_confirm(bars: list, start: int, n: int, lower: list) -> int | None:
    """下面每一個區間各自數，取最早的止穩。"""
    xs = [x for z in lower if (x := support_confirm(bars, start, n, z)) is not None]
    return min(xs) if xs else None


def manage(bars: list, j: int, px: float, stop: float | None, i_x: int | None) -> tuple[float, str]:
    """進場那根開始：止穩確認的下一根開盤回補；盤中碰到停損出；都沒有就最後一根收盤。回傳（出場價, 'target'/'stop'/'close'）。"""
    xb = i_x + 1 if i_x is not None and i_x + 1 < len(bars) else None
    for k in range(j, len(bars)):
        b = bars[k]
        if xb is not None and k == xb:
            return b.open, "target"
        if stop is not None and b.high >= stop:
            return max(stop, b.open), "stop"
    return bars[-1].close, "close"


def exit_variants(bars: list, j: int, px: float, stop: float | None, lower: list, any_place: bool = True) -> dict:
    """{出場名: (淨報酬, 出場方式, 出場分鐘)}"""
    out = {}
    ex, how = manage(bars, j, px, stop, None)
    hold = net_ret(px, ex, -1)
    out["hold"] = (hold, how, 270)
    for m in EXIT_MS:
        ix = zone_confirm(bars, j, m, lower)
        ex, how = manage(bars, j, px, stop, ix)
        r = net_ret(px, ex, -1)
        out[("zone", m)] = (r, how, minute_of(bars[ix + 1]) if how == "target" else None)
        out[("half", m)] = ((r + hold) / 2, how, None)
        if any_place:
            ix = support_confirm(bars, j, m)
            ex, how = manage(bars, j, px, stop, ix)
            out[("any", m)] = (net_ret(px, ex, -1), how, minute_of(bars[ix + 1]) if how == "target" else None)
    return out


def day_cells(bars: list, prev_close: float | None, zones: list) -> dict:
    """一個股票日：{(進場, 停損, 出場): (淨報酬, 出場方式, 出場分鐘)}"""
    out = {}
    for ne in ENTRY_NS:
        best = None
        for z in zones:
            for ev in TA.attack_events(bars, prev_close, z[0], z[1], ne):
                r = TA.enter(bars, ev, z[0], z[1], "now")
                if r and r[1] < r[2] and (best is None or r[0] < best[0][0]):
                    best = (r, ev, z)
        if not best:
            continue
        (j, px, stop_hi), ev, z0 = best
        lower = [(z[0], z[1]) for z in zones if z[1] < z0[0]]
        for sname, stop in (("上緣", stop_hi), ("前高", TA._stop(ev["H1"]))):
            if px >= stop:
                continue
            for k, v in exit_variants(bars, j, px, stop, lower).items():
                out[(f"N{ne}", sname, k)] = v
    px = bars[5].open                                        # 09:05 盲空，不停損
    lower = [(z[0], z[1]) for z in zones if z[1] < px]
    for k, v in exit_variants(bars, 5, px, None, lower, any_place=False).items():
        out[("blind", "無", k)] = v
    return out


def exit_name(k) -> str:
    if k == "hold":
        return "抱到收盤"
    return {"zone": "區間止穩", "any": "任何地方止穩", "half": "半倉（區間止穩＋抱）"}[k[0]] + f" M={k[1]}"


def report(rows: list, title: str) -> str:
    days = sorted({r[0] for r in rows})
    mid = days[len(days) // 2]
    cells: dict = {}
    for d, s, bl, r5, tr in rows:
        for k, v in tr.items():
            cells.setdefault(k, []).append((d,) + v)
    o = [f"#### {title}", "", f"股票日 {len(rows)}（{days[0]}～{days[-1]}，{len(days)} 天）；前半＝{days[0]}～{days[len(days) // 2 - 1]}、後半＝{mid}～{days[-1]}。", ""]
    exits = ["hold"] + [("zone", m) for m in EXIT_MS] + [("any", m) for m in EXIT_MS] + [("half", m) for m in (8, 10)]
    cols = [(f"N{ne}", s) for ne in ENTRY_NS for s in STOPS]
    o += ["**每筆淨報酬（分群 t）**：列＝出場，欄＝進場 N／停損", "",
          "| 出場 | " + " | ".join(f"進場 N={c[0][1:]}、停損{c[1]}" for c in cols) + " |", "|---|" + "---|" * len(cols)]
    for e in exits:
        cs = []
        for c in cols:
            v = cells.get((c[0], c[1], e), [])
            cs.append(f"{TA._stat(v)[1]:+.2%}（{TA._stat(v)[2]:.1f}）" if len(v) >= 10 else "—")
        o.append(f"| {exit_name(e)} | " + " | ".join(cs) + " |")
    o += ["", "**明細**：比抱到收盤＝同一批進場、同一個停損，換成這個出場的每筆差（配對 t）", "",
          "| 進場／停損 | 出場 | 筆數 | 每筆淨 | t | 勝率 | 被停損 | 止穩回補 | 回補時刻（中位） | 比抱到收盤（配對 t） | 前半 | 後半 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in cols + [("blind", "無")]:
        base = {(x[0], i): x[1] for i, x in enumerate(cells.get((c[0], c[1], "hold"), []))}
        for e in exits:
            if c[0] == "blind" and (e != "hold" and e[0] == "any"):
                continue
            v = cells.get((c[0], c[1], e), [])
            hv = cells.get((c[0], c[1], "hold"), [])
            if len(v) < 10:
                continue
            n, mu, t = TA._stat(v)
            diff = [(x[0], x[1] - h[1]) for x, h in zip(v, hv)]
            _, dm, dt = TA._stat(diff)
            tg = [x for x in v if x[2] == "target"]
            mins = sorted(x[3] for x in tg if x[3] is not None)
            med = f"{9 + mins[len(mins) // 2] // 60:02d}:{mins[len(mins) // 2] % 60:02d}" if mins else "—"
            a = TA._stat([x for x in v if x[0] < mid])[1]
            b = TA._stat([x for x in v if x[0] >= mid])[1]
            nm = "09:05 盲空（不停損）" if c[0] == "blind" else f"N={c[0][1:]}／{c[1]}"
            o.append(f"| {nm} | {exit_name(e)} | {n} | {mu:+.2%} | {t:.1f} | {sum(x[1] > 0 for x in v) / n:.0%} | "
                     f"{sum(x[2] == 'stop' for x in v) / n:.0%} | {len(tg) / n:.0%} | {med} | "
                     f"{'—' if e == 'hold' else f'{dm:+.2%}（{dt:.1f}）'} | {a:+.2%} | {b:+.2%} |")
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pool", default=f"{TA.ROOT}/data/raw/nightly")
    ap.add_argument("--long", default=f"{TA.ROOT}/data/raw/2026-12-17/long")
    ap.add_argument("--m1", default=f"{TA.ROOT}/data/raw/2026-12-17/m1")
    ap.add_argument("--all-days", action="store_true", help="不限昨漲（只看週轉＋張數）")
    a = ap.parse_args(argv)
    rows = TA.run(a.pool, a.long, a.m1, a.all_days, day_cells)
    print(report(rows, "只看週轉＋張數" if a.all_days else "週轉＋張數＋昨漲 ≥1%"))


if __name__ == "__main__":
    main()

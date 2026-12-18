"""§7.16：1 分 K 用「拉回幾檔（tick）」判斷一次攻擊結束，找二攻不過，再比較什麼時候進場（使用者的實戰定義）。

攻擊結束：從這一段的最高點往下拉回 ≥ N 檔（N＝tick 數，用當時價位的檔距算；使用者假設 8，回測找最優）。
反彈成立：從低點往上 ≥ N 檔（同一個 N）。
流程（每個區間各自算，一次只看一段攻擊）：
  1. 攻：從下面碰進區間（前一根收在下緣以下、這根最高碰到下緣）。
  2. 一攻結束：拉回 ≥ N 檔 → 一攻高 H1（≥ 下緣）。
  3. 反彈：從拉回的低點反彈 ≥ N 檔 → 低點 L1。
  4. 二攻結束：再拉回 ≥ N 檔，而且這段最高 H2 ≤ H1 → 「二攻不過」確認（那根收盤時知道）。
     二攻過了 H1 → 當成新的一攻重來；收在上緣以上 → 整個重來（要重新從下面碰進來）。
  同一根 K 棒裡高低點的先後看不到：拉回用「這根的最高之後再到這根的最低」算（假設先高後低）。
進場（二攻不過之後，09:00～11:00 確認、11:30 前要進場；等的時候盤中過 H1 或收上上緣就取消）：
  now     下一根開盤空
  c<lo    1 分 K 收在下緣以下（確認那根也算）→ 下一根開盤
  m2/m3/m5  連 2／3／5 根 1 分 K 收在下緣以下（離開區間 2／3／5 分鐘）→ 下一根開盤
  t0/t2/t4/t8  盤中跌到「下緣−0／2／4／8 檔」→ 用觸價單在那個價成交（開盤就在下面用開盤價）
  L1      盤中跌破 L1 一檔（破二攻前的低點）→ 觸價成交
停損：碰進來以來最高（至少上緣）＋1 檔，盤中碰到就出（觸價進場那根也算，保守）；沒碰到抱到 13:25 前最後一根收盤。
選股：每天照前一天的兩個標籤（量 ≥5,000 張、週轉率前 100）；預設再加昨漲 ≥1%，--all-days 不限昨漲。

  python3 tools/tick_attack_study.py              # 週轉＋張數＋昨漲 ≥1%
  python3 tools/tick_attack_study.py --all-days   # 只看週轉＋張數
  加 --extra：(a) 確認那一刻價格在哪裡（離下緣幾檔、幾點、從 09:05 開盤已跌多少、這些日子盲做多少）
             (b) 一攻用 N、二攻只要拉回 2／3／4 檔就確認（提早確認）
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import case_book as CB  # noqa: E402
import intraday as I  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402
import zone_playbook as Z  # noqa: E402
from intraday import ceil_tick, minute_of, tick  # noqa: E402
from market_data import load  # noqa: E402
from tick_entry import day_m1  # noqa: E402
from zone_playbook import net_ret  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NS = (4, 6, 8, 10, 12, 16, 20)
MODES = ("now", "c<lo", "m2", "m3", "m5", "t0", "t2", "t4", "t8", "L1")
MODE_NAME = {"now": "確認後下一根開盤", "c<lo": "收在下緣以下", "m2": "連 2 根收在下緣下", "m3": "連 3 根收在下緣下",
             "m5": "連 5 根收在下緣下", "t0": "跌到下緣（觸價）", "t2": "跌破下緣 2 檔", "t4": "跌破下緣 4 檔",
             "t8": "跌破下緣 8 檔", "L1": "跌破二攻前低點 L1"}
SIG_LAST, ENTRY_LAST = 120, 150


def attack_events(bars: list, prev_close: float | None, lo: float, hi: float, n: int, last_min: int = SIG_LAST,
                  n2: int | None = None) -> list[dict]:
    """一個區間當天所有的「二攻不過」：[{i_c（確認那根）, i_arr, H1, L1, H2}]。規則見檔頭。
    n2＝二攻結束要拉回幾檔（預設跟 n 一樣；給小一點＝一攻用 n 確認、二攻提早確認）。"""
    n2 = n if n2 is None else n2
    out, st = [], None
    for i, b in enumerate(bars):
        if minute_of(b) >= last_min:
            break
        ref = bars[i - 1].close if i else (prev_close if prev_close is not None else b.open)
        if st is None:
            if not (ref < lo <= b.high):
                continue
            st = {"arr": i, "mode": "up", "cur": b.high, "H1": None, "L1": None, "done": False}
        if b.close > hi:
            st = None
            continue
        if st["mode"] == "up":
            st["cur"] = max(st["cur"], b.high)
            c = st["cur"]
            second = st["H1"] is not None and st["L1"] is not None and not st["done"] and c <= st["H1"]
            if b.low <= c - (n2 if second else n) * tick(c):   # 攻擊結束（拉回 ≥ N 檔；二攻用 n2）
                if st["H1"] is None or c > st["H1"]:
                    st.update(H1=c, L1=None, done=False)  # 第一段攻擊，或二攻過了 H1 → 新的一攻
                elif st["L1"] is not None and not st["done"]:
                    out.append({"i_c": i, "i_arr": st["arr"], "H1": st["H1"], "L1": st["L1"], "H2": c})
                    st["done"] = True
                st.update(mode="down", cur=b.low)
        else:
            st["cur"] = min(st["cur"], b.low)
            c = st["cur"]
            if b.high >= c + n * tick(c):                # 反彈成立（≥ N 檔）
                if st["H1"] is not None and not st["done"]:
                    st["L1"] = c
                st.update(mode="up", cur=b.high)
    return out


def _stop(x: float) -> float:
    return ceil_tick(x + tick(x) * 0.5)


def enter(bars: list, ev: dict, lo: float, hi: float, mode: str, entry_last: int = ENTRY_LAST):
    """二攻不過之後照 mode 進場：回傳（進場那根, 價格, 停損）或 None（取消／時間到）。"""
    ext = max(b.high for b in bars[ev["i_arr"]:ev["i_c"] + 1])
    i_c = ev["i_c"]
    if mode in ("c<lo", "m2", "m3", "m5"):
        need = 1 if mode == "c<lo" else int(mode[1])
        run = 0
        for j in range(i_c - need + 1, i_c):            # 確認之前已經收在下面的也算
            run = run + 1 if j >= 0 and bars[j].close < lo else 0
    for j in range(i_c + (0 if mode in ("c<lo", "m2", "m3", "m5") else 1), len(bars)):
        b = bars[j]
        if minute_of(b) >= entry_last:
            return None
        if mode == "now":                                  # 開盤就進，不能先看這根的高低
            return j, b.open, _stop(max(ext, hi))
        if mode in ("c<lo", "m2", "m3", "m5"):            # 收盤才決定，這根的高低收都已知
            if j > i_c and (b.high > ev["H1"] or b.close > hi):
                return None
            run = run + 1 if b.close < lo else 0
            ext = max(ext, b.high)
            if run >= need and j + 1 < len(bars):
                return j + 1, bars[j + 1].open, _stop(max(ext, hi))
            continue
        trig = ev["L1"] - tick(ev["L1"]) if mode == "L1" else lo - int(mode[1:]) * tick(lo)
        if b.low <= trig:                                  # 觸價先算成交（同一根碰到停損在 hold 裡算出場，保守）
            return j, min(b.open, trig), _stop(max(ext, hi))
        if b.high > ev["H1"] or b.close > hi:
            return None
        ext = max(ext, b.high)
    return None


def hold(bars: list, j: int, px: float, stop: float) -> tuple[float, bool]:
    """從進場那根開始：盤中碰到停損就出（開盤就跳過停損用開盤價），不然最後一根收盤。回傳（出場價, 被停損）。"""
    for b in bars[j:]:
        if b.high >= stop:
            return max(stop, b.open), True
    return bars[-1].close, False


def day_trades(bars: list, prev_close: float | None, zones: list) -> dict:
    """一個股票日：{(N, mode): (淨報酬, 被停損, 進場分鐘, H2≥下緣)}，每個 (N, mode) 取最早的一筆。"""
    out = {}
    for n in NS:
        evs = [(ev, z[0], z[1]) for z in zones for ev in attack_events(bars, prev_close, z[0], z[1], n)]
        for mode in MODES:
            best = None
            for ev, lo, hi in evs:
                r = enter(bars, ev, lo, hi, mode)
                if r is None:
                    continue
                j, px, stop = r
                if px >= stop:
                    continue
                if best is None or j < best[0]:
                    best = (j, px, stop, ev["H2"] >= lo)
            if best:
                j, px, stop, h2in = best
                ex, stopped = hold(bars, j, px, stop)
                out[(n, mode)] = (net_ret(px, ex, -1), stopped, minute_of(bars[j]), h2in)
    return out


ASYM = [(n, k) for n in (6, 8, 10, 12, 16, 20) for k in (2, 3, 4)]
ASYM_MODES = ("now", "c<lo", "t0")


def extra_day(bars: list, prev_close: float | None, zones: list) -> dict:
    """--extra 用：{("diag", N): {...}, (("asym", N, k), mode): (淨報酬, …)}"""
    out = {}
    o5 = bars[5].open
    for n in NS:
        best = None
        for z in zones:
            for ev in attack_events(bars, prev_close, z[0], z[1], n):
                if best is None or ev["i_c"] < best[0]["i_c"]:
                    best = (ev, z[0])
        if best:
            ev, lo = best
            b = bars[ev["i_c"]]
            out[("diag", n)] = {"below": (lo - b.close) / tick(lo), "mins": minute_of(b) - minute_of(bars[ev["i_arr"]]),
                                "mc": minute_of(b), "drop": (o5 - b.close) / o5}
    for n, k in ASYM:
        evs = [(ev, z[0], z[1]) for z in zones for ev in attack_events(bars, prev_close, z[0], z[1], n, n2=k)]
        for mode in ASYM_MODES:
            best = None
            for ev, lo, hi in evs:
                r = enter(bars, ev, lo, hi, mode)
                if r and r[1] < r[2] and (best is None or r[0] < best[0]):
                    best = r
            if best:
                j, px, stop = best
                ex, stopped = hold(bars, j, px, stop)
                out[(("asym", n, k), mode)] = (net_ret(px, ex, -1), stopped, minute_of(bars[j]), None)
    return out


def report_extra(rows: list) -> str:
    import statistics as S
    days = sorted({r[0] for r in rows})
    mid = days[len(days) // 2]
    o = ["**(a) 二攻不過確認的那一刻**（每個股票日取最早的一個）", "",
         "| N | 有訊號的股票日 | 確認那根收盤在下緣下幾檔（中位） | 已收在下緣下 | 已低於下緣 8 檔以上 | 碰進→確認（分，中位） | 確認時刻（中位） | 09:05 開盤到確認已跌 | 這些日子 09:05 盲做 |",
         "|---|---|---|---|---|---|---|---|---|"]
    for n in NS:
        r = [(x[0], x[2], x[4][("diag", n)]) for x in rows if ("diag", n) in x[4]]
        if not r:
            continue
        bl = [d["below"] for _, _, d in r]
        mc = S.median(d["mc"] for _, _, d in r)
        o.append(f"| {n} | {len(r)} | {S.median(bl):.1f} | {sum(x > 0 for x in bl) / len(r):.0%} | {sum(x >= 8 for x in bl) / len(r):.0%} | "
                 f"{S.median(d['mins'] for _, _, d in r):g} | {9 + int(mc) // 60:02d}:{int(mc) % 60:02d} | "
                 f"{S.mean(d['drop'] for _, _, d in r) * 100:.2f}% | {S.mean(b for _, b, _ in r) * 100:+.2f}% |")
    o += ["", "**(b) 一攻用 N 檔、二攻只要拉回 k 檔就確認**：每筆淨（t）／比盲做（配對 t）／前半／後半", "",
          "| N | k | " + " | ".join(MODE_NAME[m] for m in ASYM_MODES) + " |", "|---|---|" + "---|" * len(ASYM_MODES)]
    for n, k in ASYM:
        cells = []
        for m in ASYM_MODES:
            key = (("asym", n, k), m)
            xs = [(r[0], r[4][key][0], r[2]) for r in rows if key in r[4]]
            if not xs:
                cells.append("—")
                continue
            cnt, mu, t = _stat(xs)
            _, md, td = _stat([(x[0], x[1] - x[2]) for x in xs])
            a = _stat([x for x in xs if x[0] < mid])[1]
            b = _stat([x for x in xs if x[0] >= mid])[1]
            cells.append(f"{cnt} 筆 {mu * 100:+.2f}%（{t:.1f}）／{md * 100:+.2f}%（{td:.1f}）／{a * 100:+.2f}%／{b * 100:+.2f}%")
        o.append(f"| {n} | {k} | " + " | ".join(cells) + " |")
    return "\n".join(o)


def run(pool_dir: str, long_dir: str, m1_dir: str, all_days: bool, per_day=None):
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    ds = {f[:-11]: load(os.path.join(pool_dir, f)) for f in os.listdir(pool_dir) if f.endswith("_1d_1y.json")}
    tags = CB.tag_table(ds, {k: v.get("shares") for k, v in names.items()})
    rows = []          # (day, sym, blind, 5 分 K 二攻, {cell: ...})
    for sym, (ctxs, _) in sorted(Z.load_pool(pool_dir).items()):
        paths = sorted(glob.glob(os.path.join(m1_dir, f"{sym}_1m_*.json")))
        if not paths:
            continue
        m1d = day_m1(paths)
        p60 = os.path.join(long_dir, f"{sym}_60m_2y.json")
        b60 = load(p60) if os.path.exists(p60) else []
        zm = I.daily_zones(ctxs)
        daily = ds[sym]
        for c in ctxs:
            m1 = m1d.get(c.day)
            if c.day not in zm or not m1 or len(m1) < 200:
                continue
            if not CB.tagged(tags, sym, daily, c.day) or (not all_days and (Z.prev_ret(c) or 0) < 0.01):
                continue
            h = [b for b in daily if b.time(8).date() < c.day][-120:]
            before = [b for b in b60 if b.time(8).date() < c.day]
            zs = ZT.merge_zones(zm[c.day]["密集"], ZT.long_zones(before, h[-1].close) if before else [])
            blind = net_ret(m1[5].open, m1[-1].close, -1)
            e5 = [e for e in (T.setup_second(c, zs, "RH", SIG_LAST), T.setup_second(c, zs, "RN", SIG_LAST)) if e]
            t5 = T.trade(c, min(e5, key=lambda e: e.i_sig)) if e5 else None
            rows.append((c.day, sym, blind, t5["ret"] if t5 else None, (per_day or day_trades)(m1, c.prev_close, zs)))
    return rows


def _stat(xs: list[tuple]) -> tuple:
    """xs＝[(day, ret, ...)] → (筆數, 平均, 分群 t)"""
    by: dict = {}
    for x in xs:
        by.setdefault(x[0], []).append(x[1])
    mu, t, n, _ = I.cluster_mean_t(by)
    return n, mu, t


def report(rows: list, title: str) -> str:
    days = sorted({r[0] for r in rows})
    mid = days[len(days) // 2]
    nsd = len(rows)
    cells: dict = {}
    for d, s, bl, r5, tr in rows:
        for k, v in tr.items():
            cells.setdefault(k, []).append((d, v[0], v[1], v[2], v[3], v[0] - bl))
    o = [f"#### {title}", "",
         f"股票日 {nsd}（{days[0]}～{days[-1]}，{len(days)} 天）；前半＝{days[0]}～{days[len(days) // 2 - 1]}、後半＝{mid}～{days[-1]}。", ""]
    n, mu, t = _stat([(r[0], r[2]) for r in rows])
    n5, mu5, t5 = _stat([(r[0], r[3]) for r in rows if r[3] is not None])
    o.append(f"對照：09:05 開盤直接空（不看訊號、不停損）{n} 筆 {mu:+.2%}（t {t:.1f}）；5 分 K 二攻 RH＋RN {n5} 筆 {mu5:+.2%}（t {t5:.1f}）。")
    o += ["", "**每筆淨報酬（分群 t）**：列＝進場方式，欄＝攻擊結束要拉回幾檔（N）", "",
          "| 進場 | " + " | ".join(f"N={x}" for x in NS) + " |", "|---|" + "---|" * len(NS)]
    for m in MODES:
        cs = []
        for x in NS:
            v = cells.get((x, m), [])
            if len(v) < 10:
                cs.append("—")
                continue
            nn, mu, t = _stat(v)
            cs.append(f"{mu:+.2%}（{t:.1f}）")
        o.append(f"| {MODE_NAME[m]} | " + " | ".join(cs) + " |")
    o += ["", "**筆數**", "", "| 進場 | " + " | ".join(f"N={x}" for x in NS) + " |", "|---|" + "---|" * len(NS)]
    for m in MODES:
        o.append(f"| {MODE_NAME[m]} | " + " | ".join(str(len(cells.get((x, m), []))) for x in NS) + " |")
    # 最好的幾格
    ranked = sorted((k for k, v in cells.items() if len(v) >= 30), key=lambda k: -_stat(cells[k])[2])[:8]
    o += ["", "**t 最高的 8 格**（至少 30 筆）", "",
          "| N | 進場 | 筆數 | 每筆淨 | t | 勝率 | 被停損 | 每股票日 | 比盲做（配對 t） | 前半 | 後半 | 二攻碰到區間的 | 二攻沒碰到的 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k in ranked:
        v = cells[k]
        nn, mu, t = _stat(v)
        dn, dm, dt_ = _stat([(x[0], x[5]) for x in v])
        a = [x for x in v if x[0] < mid]
        b = [x for x in v if x[0] >= mid]
        hin = [x for x in v if x[4]]
        hout = [x for x in v if not x[4]]
        f = lambda xs: f"{sum(x[1] for x in xs) / len(xs):+.2%}（{len(xs)}）" if xs else "—"
        o.append(f"| {k[0]} | {MODE_NAME[k[1]]} | {nn} | {mu:+.2%} | {t:.1f} | {sum(x[1] > 0 for x in v) / nn:.0%} | "
                 f"{sum(x[2] for x in v) / nn:.0%} | {sum(x[1] for x in v) / nsd:+.2%} | {dm:+.2%}（{dt_:.1f}） | {f(a)} | {f(b)} | {f(hin)} | {f(hout)} |")
    # 前半挑、後半驗
    for nm, tr_d, te_d in (("前半挑 → 後半驗", lambda d: d < mid, lambda d: d >= mid), ("後半挑 → 前半驗", lambda d: d >= mid, lambda d: d < mid)):
        best, bv = None, -9
        for k, v in cells.items():
            a = [x for x in v if tr_d(x[0])]
            if len(a) >= 20 and _stat(a)[2] > bv:
                best, bv = k, _stat(a)[2]
        if best:
            a = [x for x in cells[best] if tr_d(x[0])]
            b = [x for x in cells[best] if te_d(x[0])]
            na, ma, ta = _stat(a)
            nb, mb, tb = _stat(b) if b else (0, 0, 0)
            o.append(f"- {nm}：挑到 N={best[0]}、{MODE_NAME[best[1]]}（挑選段 {na} 筆 {ma:+.2%}、t {ta:.1f}）→ 驗證段 {nb} 筆 {mb:+.2%}、t {tb:.1f}")
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pool", default=f"{ROOT}/data/raw/nightly")
    ap.add_argument("--long", default=f"{ROOT}/data/raw/2026-12-17/long")
    ap.add_argument("--m1", default=f"{ROOT}/data/raw/2026-12-17/m1")
    ap.add_argument("--all-days", action="store_true", help="不限昨漲（只看週轉＋張數）")
    ap.add_argument("--extra", action="store_true", help="確認時刻的位置＋二攻提早確認（見檔頭）")
    a = ap.parse_args(argv)
    title = "只看週轉＋張數" if a.all_days else "週轉＋張數＋昨漲 ≥1%"
    if a.extra:
        rows = run(a.pool, a.long, a.m1, a.all_days, extra_day)
        print(f"#### {title}（--extra）\n\n股票日 {len(rows)}\n\n" + report_extra(rows))
        return
    rows = run(a.pool, a.long, a.m1, a.all_days)
    print(report(rows, title))


if __name__ == "__main__":
    main()

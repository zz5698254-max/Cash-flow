"""密集區的轉折門檻：只把轉折 ≥ K 的區當密集區（K＝9／12／15／18／21），二攻和 M 頭各自表現（使用者 12/21）。

現行：20 天區間 ≥4 個 15 分 K 轉折、長期區間 ≥8 個 60 分 K 轉折（頁面上「轉折」那一欄）。
這裡先照現行畫好區間，再只留下轉折 ≥ K 的區（20 天、長期同一個門檻），其他規則不變：
二攻＝RH、RN 先成立的（11:00 前）、M 頭＝區間內二攻；停損、抱到收盤照 zone_tactics.trade。
「每個股票日」＝有訊號算那筆、沒訊號算 0（門檻越高訊號越少，用這個才公平）；「和現行比」＝同一股票日配對相減、依日期算 t。
選股＝當時的全市場名單（pit_lists.csv）＋≥50 元＋非套牢。

用法：python tools/zone_count_study.py --out <報告>
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import intraday as I  # noqa: E402
import sj_backtest as B  # noqa: E402
import vwap_study as V  # noqa: E402
import zone_tactics as T  # noqa: E402
from daily_zone_study import _half  # noqa: E402

KS = (0, 9, 12, 15, 18, 21)


def _lab(k: int) -> str:
    return "現行（20 天 ≥4、長期 ≥8）" if k == 0 else f"轉折 ≥{k}"


def day_counts(c, zs) -> dict:
    out = {}
    for k in KS:
        z = [x for x in zs if x[2] >= k]
        out[f"n{k}"] = len(z)
        for s, e in (("S", B._first(T.setup_second(c, z, "RH", 120), T.setup_second(c, z, "RN", 120))),
                     ("M", T.setup_second(c, z, "M", 120))):
            t = T.trade(c, e) if e else None
            if t:
                out[f"{s}{k}"] = t["ret"]
    return out


def _per_day(rs: list, key: str, base: str | None = None) -> str:
    by: dict = {}
    for r in rs:
        x = r["r"].get(key, 0.0)
        if base is not None:
            x -= r["r"].get(base, 0.0)
        by.setdefault(r["day"], []).append(x)
    if not by:
        return "—"
    mu, t, _, _ = I.cluster_mean_t(by)
    return f"{mu:+.3%}（{t:.1f}）"


def report(rows: list, uni: str) -> str:
    days = sorted({r["day"] for r in rows})
    sel = [("全部（名單＋≥50 元＋非套牢）", rows), ("昨漲 ≥3%", [r for r in rows if r["prev"] >= 0.03]),
           ("昨漲 ≥3%＋昨天收最高", [r for r in rows if r["prev"] >= 0.03 and r["clv"] >= 0.95]),
           ("昨漲 ≥9.5%（漲停）", [r for r in rows if r["prev"] >= 0.095])]
    o = ["#### 密集區的轉折門檻：9／12／15／18／21 次以上才算（使用者 12/21）", "",
         f"期間 {days[0]}～{days[-1]}（{len(days)} 天），{len({r['sym'] for r in rows})} 檔；選股＝當時的全市場名單 A（{uni}）＋≥50 元＋非套牢。"
         "成本 0.435%；規則見 tools/zone_count_study.py 開頭。", ""]
    for nm, rs in sel:
        o += [f"**{nm}**（{len(rs)} 個股票日）", "",
              "| 門檻 | 平均幾個區 | 打法 | 筆數 | 每筆淨（t） | 樣本外 | 勝率 | 最差一筆 | 累積 | 最大回落 | 每個股票日（t） | 和現行比（配對 t） |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for k in KS:
            nz = sum(r["r"][f"n{k}"] for r in rs) / max(1, len(rs))
            for s, slab in (("S", "二攻"), ("M", "M 頭")):
                key = f"{s}{k}"
                st = V._stats(rs, key)
                o.append(f"| {_lab(k)} | {nz:.1f} | {slab} | " + " | ".join(st[:7]) + f" | {_per_day(rs, key)} | "
                         + ("－" if k == 0 else _per_day(rs, key, f"{s}0")) + " |")
        o.append("")
    for nm, rs in (sel[3], sel[2]):
        halves = sorted({_half(r["day"]) for r in rs}, key=lambda x: (x[:4], x[4] != "上"))
        o += [f"**{nm}：二攻每半年（每筆淨（t），筆數）**", "", "| 門檻 | " + " | ".join(halves) + " |", "|---|" + "---|" * len(halves)]
        for k in KS:
            cells = []
            for h in halves:
                s = V._stats([r for r in rs if _half(r["day"]) == h], f"S{k}")
                cells.append(f"{s[1]}，{s[0]}" if s[1] != "—" else s[0])
            o.append(f"| {_lab(k)} | " + " | ".join(cells) + " |")
        o.append("")
    return "\n".join(o)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sj", default=f"{B.ROOT}/data/raw/sj5m")
    ap.add_argument("--daily", default=f"{B.ROOT}/data/raw/daily5y")
    ap.add_argument("--universe", default=f"{B.ROOT}/data/universe/pit_lists.csv")
    ap.add_argument("--universe-key", default="A", choices=["A", "B"])
    ap.add_argument("--end", default=dt.date.today().isoformat())
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    rows = V.collect(a.sj, a.daily, dt.date.fromisoformat(a.end), B.load_universe(a.universe, a.universe_key), day_counts)
    txt = report(rows, a.universe)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(txt + "\n")
        print(f"寫好了：{a.out}", file=sys.stderr)
    else:
        print(txt)


if __name__ == "__main__":
    main()

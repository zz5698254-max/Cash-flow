"""長期區間的轉折改用 15 分 K（使用者 12/21：直觀上 15 分 K 的轉折比 60 分 K 準）。

現行：20 天 15 分 K（≥4 轉折）＋長期 250 天 60 分 K（≥8 轉折）。
變體：長期改成 250 天 15 分 K，轉折門檻 12／16／24／32／48（15 分 K 的轉折比 60 分 K 多，門檻要放大，所以多試幾個）。
20 天的區間不動；長期的只加跟 20 天不重疊的（和現行同一個合併規則）。
同一個股票日、同一個二攻規則（RH＋RN、11:00 前、停損照舊、13:20 出場），只換區間；報告格式同 sj_backtest 的「區間畫法變體」。
用法：python tools/tf15_study.py --out 報告.md（全市場名單 A，永豐 5 分 K）"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intraday as I  # noqa: E402
import sj_backtest as SB  # noqa: E402
import zone_tool as ZT  # noqa: E402

KS = (12, 16, 24, 32, 48)


class Day60(list):
    """60 分 K 的一天，順便記住原本的 5 分 K，要用時再合成 15 分 K。"""
    src: list = []
    m15: list | None = None


_orig_resample = I.resample_day


def _resample(d, m):
    out = _orig_resample(d, m)
    if m == 60:
        out = Day60(out)
        out.src, out.m15 = d, None
    return out


def _m15(day60) -> list:
    if getattr(day60, "m15", None) is None:
        day60.m15 = _orig_resample(day60.src, 15)
    return day60.m15


def zone_sets(zs: list, z20f: list, days60: list, j: int, pc: float) -> dict:
    out = {"cur": zs}
    z20 = [z[:3] for z in zs if z[3] == "20天"]
    win = days60[max(0, j - ZT.LONG_DAYS):j]
    p15 = [b for d in win for b in _m15(d)]
    for k in KS:
        out[f"m15_{k}"] = ZT.merge_zones(z20, SB.long_zones_v(p15, pc, ZT.LONG_DAYS, min_count=k) if p15 else [])
    near = lambda v: sum(1 for z in v if z[3] == "長期" and pc * 0.9 <= (z[0] + z[1]) / 2 <= pc * 1.1)  # noqa: E731
    out["_near"] = {k: near(v) for k, v in out.items()}
    return out


def zone_variants(c, sets: dict) -> dict:
    near = sets.pop("_near")
    out = _zone_variants(c, sets)
    out["_near"] = near
    return out


_zone_variants = SB.zone_variants


def near_table(sel) -> str:
    o = ["**收盤 ±10% 內平均有幾個長期區（只算跟 20 天不重疊、真的加進去的）**", "", "| 選股 | " + " | ".join(lab for _, lab in SB.ZV) + " |",
         "|---|" + "---|" * len(SB.ZV)]
    for nm, rs in (sel[6], sel[5], sel[2]):
        xs = [r for r in rs if r.get("zv")]
        if xs:
            o.append(f"| {nm} | " + " | ".join(f"{sum(r['zv']['_near'][k] for r in xs) / len(xs):.2f}" for k, _ in SB.ZV) + " |")
    return "\n".join(o)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", default="2026-12-18")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sj", default=os.path.join(SB.ROOT, "data", "raw", "sj5m"))
    a = ap.parse_args(argv)
    I.resample_day = _resample
    SB.zone_sets, SB.zone_variants = zone_sets, zone_variants
    SB.ZV = (("cur", "現行（長期＝60 分 K ≥8）"),) + tuple((f"m15_{k}", f"長期改 15 分 K ≥{k}") for k in KS)
    uni = SB.load_universe(os.path.join(SB.ROOT, "data", "universe", "pit_lists.csv"), "A")
    rows = SB.collect(a.sj, os.path.join(SB.ROOT, "data", "raw", "daily5y"),
                      dt.date.fromisoformat(a.end), uni)
    AQ = [r for r in rows if r["q"]]
    sel = [None, None, ("昨漲 ≥3%", [r for r in AQ if r["prev"] >= 0.03]), None, None,
           ("昨漲 ≥3%＋昨天收最高", [r for r in AQ if r["prev"] >= 0.03 and r["clv"] >= 0.95]),
           ("昨漲 ≥9.5%（漲停）", [r for r in AQ if r["prev"] >= 0.095])]
    txt = (f"# 長期區間：60 分 K vs 15 分 K 轉折（全市場名單 A，永豐 {len({r['sym'] for r in rows})} 檔）\n\n"
           f"期間 {min(r['day'] for r in rows)}～{max(r['day'] for r in rows)}。{__doc__.splitlines()[2]}\n\n"
           + SB.zv_report(sel).replace("#### 區間畫法變體（使用者 12/20：8234 上面的區間太少；長期 250 天 vs 兩年、鎖漲停只算一次）",
                                        "#### 長期區間 60 分 K vs 15 分 K")
           .replace("長期兩年／遠期只在今天以前已有 250 天以上資料的日子才可能不一樣（大多是 2026 年），所以另外列只看那些日子的配對差。", "")
           .replace("只算一次＝連續一字 K 棒（最高＝最低、前一根已經碰到同一個價）只留第一根再找轉折，20 天、長期都套用。", "") + "\n\n" + near_table(sel) + "\n")
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(txt)
    return 0


if __name__ == "__main__":
    sys.exit(main())

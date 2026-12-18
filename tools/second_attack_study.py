"""§7.13：高週轉股的「二攻不過」進場（停損不變：碰進來以來最高或上緣＋1 檔，盤中碰到就出；抱到收盤）。
比較 Z（現行：第一次收回下緣就空）和 zone_tactics.setup_second 的 M／RH／RZ／RN。
條件和名單一樣：前一天兩個標籤（量 ≥5,000 張、週轉率前 100）、昨漲 ≥1%、昨收 ≥50 元、非套牢；區間＝20 天＋長期。
  python3 tools/second_attack_study.py                         # 每天照標籤挑（data/raw/2026-12-17/pit）
  python3 tools/second_attack_study.py --pool data/raw/nightly --no-tags   # 227 檔全部（不看標籤，穩健性）
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import case_book as CB  # noqa: E402
import intraday as I  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_tool as ZT  # noqa: E402
import zone_playbook as Z  # noqa: E402
from market_data import load  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def _first(*es):
    es = [e for e in es if e is not None]
    return min(es, key=lambda e: e.i_sig) if es else None


VARIANTS: dict = {
    "Z 第一次收回就空（現行）": lambda c, zs, lm: Z.setup_zone(c, zs, -1, last_min=lm),
    "M 區間內二攻（M頭）": lambda c, zs, lm: T.setup_second(c, zs, "M", lm),
    "RH 脫離後二攻、沒過一攻高": lambda c, zs, lm: T.setup_second(c, zs, "RH", lm),
    "RZ 脫離後二攻、沒收過上緣": lambda c, zs, lm: T.setup_second(c, zs, "RZ", lm),
    "RN 下緣下二攻、沒碰回區間": lambda c, zs, lm: T.setup_second(c, zs, "RN", lm),
    "RH＋RN 哪個先到做哪個": lambda c, zs, lm: _first(T.setup_second(c, zs, "RH", lm), T.setup_second(c, zs, "RN", lm)),
}



def run(pool_dir: str, long_dir: str, use_tags: bool, windows=(60, 90, 120)) -> tuple[dict, int]:
    names = json.load(open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8"))
    ds = {f[:-11]: load(os.path.join(pool_dir, f)) for f in os.listdir(pool_dir) if f.endswith("_1d_1y.json")}
    tags = CB.tag_table(ds, {k: v.get("shares") for k, v in names.items()}) if use_tags else None
    pool = Z.load_pool(pool_dir)
    res: dict = {}
    n_sd = 0
    for sym, (ctxs, _) in pool.items():
        p60 = os.path.join(long_dir, f"{sym}_60m_2y.json")
        b60 = load(p60) if os.path.exists(p60) else []
        zm = I.daily_zones(ctxs)
        daily = ds[sym]
        for c in ctxs:
            if c.day not in zm or (Z.prev_ret(c) or 0) < 0.01 or not T.quality_ok(daily, c.day):
                continue
            if tags is not None and not CB.tagged(tags, sym, daily, c.day):
                continue
            n_sd += 1
            h = [b for b in daily if b.time(8).date() < c.day][-120:]
            before = [b for b in b60 if b.time(8).date() < c.day]
            zs = ZT.merge_zones(zm[c.day]["密集"], ZT.long_zones(before, h[-1].close) if before else [])
            for lm in windows:
                for name, fn in VARIANTS.items():
                    e = fn(c, zs, lm)
                    t = T.trade(c, e) if e is not None else None
                    if t is not None:
                        res.setdefault((lm, name), {}).setdefault(c.day, []).append((t["ret"], t["why"] == "stop"))
    return res, n_sd


def report(res: dict, n_sd: int) -> str:
    out = [f"符合條件的股票日：{n_sd}", "| 訊號時間 | 進場 | 筆數 | 天數 | 每筆淨 | t | 勝率 | 被停損 | 最差 | 每個股票日平均 |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for (lm, name) in sorted(res, key=lambda k: (k[0], list(VARIANTS).index(k[1]))):
        by = res[(lm, name)]
        fl = [x for v in by.values() for x in v]
        mu, t, n, g = I.cluster_mean_t({a: [x[0] for x in v] for a, v in by.items()})
        tot = sum(x[0] for x in fl) / n_sd
        out.append(f"| {9 + lm // 60}:{lm % 60:02d} 前 | {name} | {n} | {g} | {mu:+.2%} | {t:+.1f} | {sum(x[0] > 0 for x in fl) / n:.0%} | "
                   f"{sum(x[1] for x in fl) / n:.0%} | {min(x[0] for x in fl):+.1%} | {tot:+.2%} |"
                   )
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="二攻不過進場回測")
    ap.add_argument("--pool", default=f"{ROOT}/data/raw/2026-12-17/pit")
    ap.add_argument("--long", default=f"{ROOT}/data/raw/2026-12-17/long")
    ap.add_argument("--no-tags", action="store_true")
    a = ap.parse_args(argv)
    print(report(*run(a.pool, a.long, not a.no_tags)))


if __name__ == "__main__":
    main()

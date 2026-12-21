"""昨漲 ≥3%：依前一天上影線比例分組，看二攻、09:05 盲空（validation/2026-12-21_昨日上影線分組.md）。
用法：python tools/ush_study.py [快取.pkl]（快取不進 git）"""
import sys, os, datetime as dt
sys.path.insert(0, "tools")
import sj_backtest as SB, intraday as I
import pickle
P = sys.argv[1] if len(sys.argv) > 1 else "data/raw/ush_rows.pkl"
try:
    rows = pickle.load(open(P, "rb"))
except OSError:
    rows = SB.collect("data/raw/sj5m", "data/raw/daily5y", dt.date(2026, 12, 18), SB.load_universe("data/universe/pit_lists.csv", "A"))
    rows = [{k: r[k] for k in ("day","sym","prev","q","ush","clv","r")} for r in rows if r["q"] and r["prev"] >= 0.03]
    pickle.dump(rows, open(P, "wb"))
def cell(rs, s):
    by = {}
    for r in rs:
        if s in r["r"]:
            by.setdefault(r["day"], []).append(r["r"][s][0])
    n = sum(len(v) for v in by.values())
    if n < 10: return f"—（{n}）"
    mu, t, n, _ = I.cluster_mean_t(by)
    return f"{mu:+.2%}（{t:.1f}，{n}）"
groups = [("漲停", lambda r: r["prev"] >= 0.095), ("3～9.5%", lambda r: r["prev"] < 0.095), ("≥3% 全部", lambda r: True)]
cuts = [("上影線 / 當天振幅 ＝0（收最高或平）", lambda r: r["ush"] <= 1e-9), ("0～20%", lambda r: 0 < r["ush"] <= 0.2),
        ("20～33%", lambda r: 0.2 < r["ush"] <= 1/3), ("33～50%", lambda r: 1/3 < r["ush"] <= 0.5), ("> 50%", lambda r: r["ush"] > 0.5),
        ("≤ 33%（不長）", lambda r: r["ush"] <= 1/3), ("> 33%（長）", lambda r: r["ush"] > 1/3)]
print(f"樣本：≥3%＋50 元＋不套牢 {len(rows)} 個股票日\n")
for gn, gf in groups:
    print(f"**{gn}**\n\n| 上影線 | 股票日 | 二攻 RH＋RN | 09:05 盲空 |\n|---|---|---|---|")
    for cn, cf in cuts:
        rs = [r for r in rows if gf(r) and cf(r)]
        print(f"| {cn} | {len(rs)} | {cell(rs,'second')} | {cell(rs,'blind')} |")
    print()

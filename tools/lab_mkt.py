"""實驗室的大盤冷熱資料：昨天全市場有幾成股票上漲、幾檔漲停（證交所＋櫃買中心官方收盤，成交值 ≥2,000 萬的普通股）。前一天收盤就知道，想法檔可以用。

想法檔用法：import lab_mkt as K；K.need("<版本>")；K.yday(c) → {"up": 上漲比例, "lim": 漲停家數, "mean": 平均漲跌} 或 None（沒有資料）
  python tools/lab_mkt.py build     # → data/raw/nightly/lab_mkt.json（有新的 mkt_daily 才要）
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT, MINV = f"{ROOT}/data/raw/nightly/lab_mkt.json", 2e7
_D: dict = {}


def version() -> str:
    with open(__file__, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()[:8]


def need(v: str) -> None:
    if v != version():
        raise SystemExit(f"lab_mkt.py 改過了（現在 {version()}，想法檔要 {v}）")


def state(prev: dict, now: dict) -> dict | None:
    """兩天的 {代號: [成交股數, 收盤, …]} → 今天的冷熱；超過 ±10.5% 的（除權息、減資、剛上市）不算。"""
    r = [v[1] / prev[s][1] - 1 for s, v in now.items() if v[1] and s in prev and prev[s][1] and v[0] * v[1] >= MINV]
    r = [v for v in r if abs(v) <= .105]
    return {"up": sum(v > 0 for v in r) / len(r), "lim": sum(v >= .095 for v in r), "mean": sum(r) / len(r)} if len(r) >= 100 else None


def build() -> None:
    """存成「隔一個交易日 → 前一天的冷熱」，查的人拿不到當天的。"""
    X = []
    for p in sorted(glob.glob(f"{ROOT}/data/raw/mkt_daily/20*.json")):
        with open(p, encoding="utf-8") as f:
            x = json.load(f)
        if x:
            X.append((os.path.basename(p)[:10], x))
    S = [(b[0], state(a[1], b[1])) for a, b in zip(X, X[1:])]
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"v": version(), "x": {b[0]: a[1] for a, b in zip(S, S[1:]) if a[1]}}, f)
    print(len(S) - 1, "天", S[0][0], "～", S[-1][0])


def yday(c) -> dict | None:
    if not _D:
        with open(OUT, encoding="utf-8") as f:
            _D.update(json.load(f))
        if _D["v"] != version():
            raise SystemExit("大盤資料是舊版程式算的，先跑 python tools/lab_mkt.py build")
    return _D["x"].get(c.day.isoformat())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    build() if sys.argv[1:] == ["build"] else print(__doc__)

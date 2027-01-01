"""實驗室的指標庫：想法檔（lab_ideas/）共用的算法。只吃 c（lab.Ctx，只有當下以前的資料），不讀行情檔、不連網路。

想法檔開頭寫 `I.need("<版本>")`，這個檔改過就會對不上、跑不動，才不會「檔案沒變、算法卻變了」。要加新算法就另外開 lab_ind2.py，不要改這個。
避開鎖漲停（使用者 2027-01-02）：safe＝昨漲 ≥3%、價格在平盤～+6%；short 的停損最遠放平盤 +8.5%，鎖漲停以前就出場。
  依據（A 樣本 09:30）：已漲 5～6% 才空的 20% 收漲停、6% 以上超過三成，平盤～+2% 只有 1～3%。
"""
from __future__ import annotations

import hashlib
import math

NEAR, CAP = 1.06, 1.085


def version() -> str:
    with open(__file__, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()[:8]


def need(v: str) -> None:
    if v != version():
        raise SystemExit(f"lab_ind.py 改過了（現在 {version()}，想法檔要 {v}）")


# ---------- 進場 ----------

def px(c) -> float:
    return c.bars[-1][4]


def safe(c) -> bool:
    return c.chg >= .03 and c.pc <= c.bars[-1][4] <= c.pc * NEAR


def high(c) -> float:
    return max(q[2] for q in c.bars)


def low(c) -> float:
    return min(q[3] for q in c.bars)


def short(c, stop: float | None = None, target: float | None = None):
    """放空；沒給停損就用今天高點。停損不超過平盤 +8.5%，也至少離現價 0.5%。"""
    p = c.bars[-1][4]
    return -1, min(max(stop if stop is not None else high(c), p * 1.005), c.pc * CAP), target


def tickp(p: float) -> float:
    """一檔占股價。"""
    return (.01 if p < 10 else .05 if p < 50 else .1 if p < 100 else .5 if p < 500 else 1 if p < 1000 else 5) / p


# ---------- 算法 ----------

def mean(x) -> float:
    x = list(x)
    return sum(x) / len(x) if x else 0.


def sd(x) -> float:
    m = mean(x)
    return math.sqrt(mean((v - m) ** 2 for v in x))


def closes(c) -> list:
    return c.pre + [q[4] for q in c.bars]


def rsi(x: list, n: int = 14) -> float:
    d = [b - a for a, b in zip(x[-n - 1:], x[-n:])]
    u, v = sum(y for y in d if y > 0), -sum(y for y in d if y < 0)
    return 100 * u / (u + v) if u + v else 50.


def ema(x: list, n: int) -> list:
    k, out = 2 / (n + 1), [x[0]]
    for v in x[1:]:
        out.append(out[-1] + k * (v - out[-1]))
    return out


def macd(x: list) -> tuple:
    """(DIF, 柱體, 前一根柱體)，都除以股價"""
    d = [a - b for a, b in zip(ema(x, 12), ema(x, 26))]
    s = ema(d, 9)
    return d[-1] / x[-1], (d[-1] - s[-1]) / x[-1], (d[-2] - s[-2]) / x[-1]


def tail(c, n: int) -> list:
    """最近 n 根（不夠就接昨天的）[(i,開,高,低,收,量)]"""
    b = c.bars[-n:]
    return b if len(b) == n else c.y[len(b) - n:] + b


def kd(c, n: int = 9) -> tuple:
    """5 分 K 的 (K, D)"""
    b = tail(c, n + 12)
    k = d = 50.
    for i in range(n - 1, len(b)):
        w = b[i - n + 1:i + 1]
        h, lo = max(q[2] for q in w), min(q[3] for q in w)
        k = k * 2 / 3 + (100 * (b[i][4] - lo) / (h - lo) if h > lo else 50.) / 3
        d = d * 2 / 3 + k / 3
    return k, d


def boll(x: list, n: int = 20) -> tuple:
    """(離中線幾個標準差, 帶寬÷中線)"""
    w = x[-n:]
    m, s = mean(w), sd(w)
    return (x[-1] - m) / s if s else 0., 4 * s / m


def cci(c, n: int = 20) -> float:
    t = [(q[2] + q[3] + q[4]) / 3 for q in tail(c, n)]
    m = mean(t)
    d = mean(abs(v - m) for v in t)
    return (t[-1] - m) / (.015 * d) if d else 0.


def mfi(c, n: int = 14) -> float:
    b = tail(c, n + 1)
    t = [(q[2] + q[3] + q[4]) / 3 for q in b]
    u = sum(y * q[5] for x, y, q in zip(t, t[1:], b[1:]) if y > x)
    v = sum(y * q[5] for x, y, q in zip(t, t[1:], b[1:]) if y < x)
    return 100 * u / (u + v) if u + v else 50.


def adx(c, n: int = 14) -> tuple:
    """(ADX 的簡化版：n 根合計的 |+DM−−DM|÷(+DM＋−DM), +DI−−DI)"""
    b = tail(c, n + 1)
    p = m = tr = 0.
    for a, q in zip(b, b[1:]):
        u, d = q[2] - a[2], a[3] - q[3]
        p += u if u > d and u > 0 else 0
        m += d if d > u and d > 0 else 0
        tr += max(q[2], a[4]) - min(q[3], a[4])
    return 100 * abs(p - m) / (p + m) if p + m else 0., 100 * (p - m) / tr if tr else 0.


def vwap(b: list) -> float:
    v = sum(q[5] for q in b)
    return sum((q[2] + q[3] + q[4]) / 3 * q[5] for q in b) / v if v else b[-1][4]


def eff(x: list) -> float:
    """走得直不直：淨變動 ÷ 每步合計"""
    s = sum(abs(b - a) for a, b in zip(x, x[1:]))
    return (x[-1] - x[0]) / s if s else 0.


def adr(c) -> float:
    return mean((x[1] - x[2]) / x[3] for x in c.d)


def wick(q) -> float:
    """上影線占整根"""
    return (q[2] - max(q[1], q[4])) / (q[2] - q[3]) if q[2] > q[3] else 0.


def feats(c) -> dict:
    """掃描用：現在這一刻的全部指標。"""
    b, y, d, pc = c.bars, c.y, c.d, c.pc
    p, o = b[-1][4], b[0][1]
    dc = [x[3] for x in d]
    hi, lo, A = high(c), low(c), adr(c) or .01
    yh, yl, yv = max(q[2] for q in y), min(q[3] for q in y), vwap(y)
    x = closes(c)
    vw, V, Y = vwap(b), sum(q[5] for q in b), sum(q[5] for q in y)
    ysame = sum(q[5] for q in y if q[0] <= b[-1][0]) or 1
    k, dd = kd(c)
    dif, hist, hist0 = macd(x)
    bz, bw = boll(x)
    ad, di = adx(c)
    ih = max(range(len(b)), key=lambda i: b[i][2])
    f = {
        # 日 K
        "昨漲跌": c.chg, "日振幅ADR": A, "一檔占比": tickp(p), "股價": p, "週轉排名": c.rank, "週轉率": c.turn,
        "日RSI10": rsi(dc, 10), "日布林z": boll(dc, 15)[0], "日布林寬": boll(dc, 15)[1], "離15日高": pc / max(z[1] for z in d) - 1, "離15日低": pc / min(z[2] for z in d) - 1,
        "5日漲幅": pc / dc[-6] - 1, "15日漲幅": pc / dc[0] - 1, "前天漲跌": dc[-2] / dc[-3] - 1, "離5日均": pc / mean(dc[-5:]) - 1,
        "連漲天數": next((i for i in range(len(dc) - 1) if dc[-1 - i] <= dc[-2 - i]), len(dc)), "昨量比": d[-1][4] / (mean(z[4] for z in d[:-1]) or 1),
        "昨收位置": (pc - yl) / (yh - yl) if yh > yl else 1., "昨上影": (yh - max(pc, y[0][1])) / pc, "昨振幅比": (yh - yl) / pc / A, "昨收離均價": pc / yv - 1,
        "昨尾盤30分": pc / ([q[4] for q in y if q[0] < 48] or [pc])[-1] - 1, "昨早盤1時": ([q[4] for q in y if q[0] < 12] or [pc])[-1] / y[0][1] - 1, "昨跳空": y[0][1] / dc[-2] - 1,
        "隔夜合計": sum(q[0] / a[3] - 1 for a, q in zip(d, d[1:])), "盤中合計": sum(z[3] / z[0] - 1 for z in d), "日走直度": eff(dc),
        # 開盤
        "跳空": o / pc - 1, "大盤跳空": c.m0 or 0., "跳空扣大盤": o / pc - 1 - (c.m0 or 0.), "跳空÷ADR": (o / pc - 1) / A,
        # 盤中
        "離開盤": p / o - 1, "離平盤": p / pc - 1, "離均價": p / vw - 1, "在今天位置": (p - lo) / (hi - lo) if hi > lo else .5, "今振幅÷ADR": (hi - lo) / pc / A, "今高離平盤": hi / pc - 1,
        "離今高": p / hi - 1, "離今高÷ADR": (p / hi - 1) / A, "離今低": p / lo - 1, "離昨高": p / yh - 1, "離昨均價": p / yv - 1, "高點過幾根": len(b) - 1 - ih,
        "RSI14": rsi(x), "RSI5": rsi(x, 5), "K9": k, "K減D": k - dd, "MACD": dif, "MACD柱": hist, "柱變化": hist - hist0, "布林z": bz, "布林寬": bw, "CCI20": cci(c), "MFI14": mfi(c), "ADX": ad, "DI差": di,
        "離10均": p / mean(x[-10:]) - 1, "離20均": p / mean(x[-20:]) - 1, "離40均": p / mean(x[-40:]) - 1, "40均斜率": mean(x[-40:]) / mean(x[-45:-5]) - 1, "5均減20均": mean(x[-5:]) / mean(x[-20:]) - 1,
        "量比昨同時": V / ysame, "量占昨天": V / (Y or 1), "近3根量比": mean(q[5] for q in b[-3:]) / (V / len(b) or 1), "買量占比": sum(q[5] for q in b if q[4] > q[1]) / (V or 1),
        "量價差": sum(q[5] * (1 if q[4] > q[1] else -1 if q[4] < q[1] else 0) for q in b) / (V or 1), "平均上影": mean(wick(q) for q in b), "紅K比": mean(q[4] > q[1] for q in b),
        "末根漲跌": p / b[-1][1] - 1, "近3根漲跌": p / b[-3 if len(b) > 2 else 0][1] - 1, "走直度": eff([o] + [q[4] for q in b]), "每量推升": (p / o - 1) / (V / ysame or 1),
    }
    return f

"""族群打法第二批：當日第二強、龍頭帶動、補漲補跌（使用者 2027-01-02：「你自己多延伸族群打法，比如說當日第二強」）。訊號寫在這裡，掃描和想法檔共用同一份。

第二強＝連動群（lab_group 的 c：昨天以前 60 天漲跌最像的 8 檔）裡剛好一檔今天比自己強。族群至少 4 檔才算。只用當根收完為止的資料，下一根開盤進場。
為什麼可能有用（看成績以前寫）
  空：龍頭容易鎖漲停、不能空；真正弱的在平盤下、禁空；第二強在平盤上又沒有龍頭的買盤，龍頭一轉弱、或鎖住之後自己還上不去，跟風的先跑
  多：龍頭鎖漲停買不到，錢會去找第二檔；族群一起動時，還沒動的那檔會補漲
進出：停損＝現價 ± 半個平常日振幅（空單最遠平盤 +8.5%，多單最遠平盤 −8.5%），抱到 13:20；名字有「30分」的改成 30 分鐘後出。一檔一天只做第一次
  空只做平盤～+6%（lab_ind.NEAR）；多只做 +8% 以下（離漲停還有空間）

想法檔用法：import lab_group2 as E；E.need("<版本>")；entry＝E.idea("名字").entry（30 分的還要 manage）
"""
from __future__ import annotations

import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import lab_group as G  # noqa: E402
import lab_ind as I  # noqa: E402

ROOM, MINN, WAIT = 1.08, 4, 5


def version() -> str:
    with open(__file__, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()[:8]


def need(v: str) -> None:
    if v != version():
        raise SystemExit(f"lab_group2.py 改過了（現在 {version()}，想法檔要 {v}）")


def own(c) -> float:
    return I.px(c) / c.pc - 1


def off(c) -> float:
    """離自己今天高點"""
    return I.px(c) / I.high(c) - 1


def last6(c) -> float:
    """自己最近 30 分；不到 30 分就從開盤算（和族群的 last6 一樣）"""
    b = c.bars
    return b[-1][4] / (b[-7][4] if len(b) > 6 else b[0][1]) - 1


def before(c) -> float | None:
    """前一根收完時，族群裡有幾檔比自己強"""
    v = G._load(c.day)["x"].get((c.day, c.sym))
    return v[0][(c.i - 1) * len(G.F) + G.F.index("above")] if v and v[0] and c.i >= 1 else None


def second(f, top: float = .03) -> bool:
    return f["above"] == 1 and f["top"] >= top


def at_time(i: int):
    return lambda c, f, y: c.i == i and second(f)


def buy_time(i: int):
    return lambda c, f, y: c.i == i and second(f) and f["mean"] >= .01


def pullback(c, f, y) -> bool:
    if not (c.i >= 3 and f["above"] == 1 and f["mean"] >= .015 and f["breadth"] >= .7):
        return False
    w = I.vwap(c.bars)
    return c.bars[-1][3] <= w < I.px(c)


SINCE_MIN = 2                                                                   # 09:15 以後
DAILY = {"昨天第二強 09:05 空", "昨天龍頭漲停、自己第二強 09:05 空", "昨天第二強、今天族群開低 09:05 空"}
EVENTS = {
    # 名字: (方向, 條件(c, 盤中族群 f, 昨天族群 y))
    "空第二強 09:15": (-1, at_time(2)),
    "空第二強 09:30": (-1, at_time(5)),
    "空第二強 10:00": (-1, at_time(11)),
    "龍頭從高點掉 1.5%，空第二強": (-1, lambda c, f, y: c.i >= 2 and f["above"] == 1 and f["topoff"] <= -.015 and (1 + f["top"]) / (1 + f["topoff"]) >= 1.03 and I.px(c) < I.vwap(c.bars)),
    "龍頭鎖漲停，第二強從高點掉 1.5% 就空": (-1, lambda c, f, y: c.i >= 2 and f["lock"] >= 1 and f["above"] == f["lock"] and off(c) <= -.015),
    "龍頭還在高點、第二強掉 1.5% 就空": (-1, lambda c, f, y: c.i >= 5 and second(f) and f["topoff"] >= -.003 and off(c) <= -.015),
    "族群轉弱，空第二強": (-1, lambda c, f, y: c.i >= 5 and second(f) and f["last6"] < 0 and f["weak"] >= .5),
    "補跌：族群 30 分跌 1%、自己還沒跌": (-1, lambda c, f, y: c.i >= 5 and f["last6"] <= -.01 and last6(c) >= 0),
    "補跌 30分": (-1, lambda c, f, y: c.i >= 5 and f["last6"] <= -.01 and last6(c) >= 0),
    "龍頭鎖漲停，買第二強": (1, lambda c, f, y: c.i >= 1 and f["lock"] >= 1 and f["above"] == f["lock"] and own(c) >= .02),
    "買第二強 09:15": (1, buy_time(2)),
    "買第二強 09:30": (1, buy_time(5)),
    "買第二強 10:00": (1, buy_time(11)),
    "強族群，第二強拉回均價不破就買": (1, pullback),
    "補漲：族群 30 分漲 1%、自己還沒漲": (1, lambda c, f, y: c.i >= 5 and f["last6"] >= .01 and last6(c) <= 0),
    "補漲 30分": (1, lambda c, f, y: c.i >= 5 and f["last6"] >= .01 and last6(c) <= 0),
    "第二強超車變龍頭就買": (1, lambda c, f, y: c.i >= 3 and f["above"] == 0 and f["top"] >= .03 and before(c) == 1),
    "昨天第二強 09:05 空": (-1, lambda c, f, y: c.i == 0 and y["above"] == 1),
    "昨天龍頭漲停、自己第二強 09:05 空": (-1, lambda c, f, y: c.i == 0 and y["lock"] >= 1 and y["above"] == y["lock"] and c.chg < .095),
    "昨天第二強、今天族群開低 09:05 空": (-1, lambda c, f, y: c.i == 0 and y["above"] == 1 and f is not None and f["gap"] < 0),
}


def room(c, side: int) -> bool:
    return c.pc <= I.px(c) <= c.pc * I.NEAR if side < 0 else I.px(c) <= c.pc * ROOM


def order(c, side: int):
    p, a = I.px(c), I.adr(c) / 2
    if side < 0:
        s = I.short(c, p * (1 + a))
        return s if s[1] > p else None
    return 1, max(p * (1 - a), c.pc * .915), None


class Idea:
    def __init__(self, name: str):
        self.name, (self.side, self.f), self.i = name, EVENTS[name], None
        if "30分" in name:
            self.manage = lambda c, p: c.i >= p["i"] + WAIT

    def hit(self, c) -> bool:
        if not room(c, self.side):
            return False
        if self.name in DAILY:
            if c.i or c.chg < .03:
                return False
            y = G.yday(c)
            return bool(y and y["n"] >= MINN and self.f(c, G.at(c) if "今天" in self.name else None, y)) if "今天" not in self.name or c.day >= G.SINCE else False
        if c.day < G.SINCE:
            return False
        f = G.at(c)
        return bool(f and f["n"] >= MINN and self.f(c, f, None))

    def entry(self, c):
        if not self.hit(c):
            return None
        self.i = c.i
        return order(c, self.side)


def idea(name: str) -> Idea:
    return Idea(name)

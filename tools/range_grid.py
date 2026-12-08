"""區間格線（range grid）工具 —— 他的「區間」寫法的可計算版本。

從他的原文歸納出的結構（見 knowledge/methodology.md §2）：

    一個區間 = 7 個價位、6 個等距的 step：
        L, L+s, L+2s, C(=L+3s), L+4s, L+5s, U(=L+6s)
    相鄰區間首尾相接（上一區的 U = 下一區的 L）。

    金居  : 280 288 296 304c 312 320 328 | 328 ... 352c ... 376 | 376 ... 400c ... 424   (s=8)
    金融期: 3007 12 17 3022 27 32 3037                                              (s=5)
    小那  : 25270 ... 26170(c) ... 27070                                            (s=300，假設 H-NQ-1)

只用標準函式庫。用法：
    python3 tools/range_grid.py table --anchor 280 --step 8 --count 3 --labels 防防 防盤 防攻
    python3 tools/range_grid.py locate --anchor 25270 --step 300 --price 26100
    python3 tools/range_grid.py parse "3007 12 17 3022 27 32 3037"
    python3 tools/range_grid.py parse "上220 270轉290 340" --ref 26170
    python3 tools/range_grid.py fine --center 26770
"""

from __future__ import annotations

import argparse
import math
import re
from dataclasses import dataclass
from fractions import Fraction
from functools import reduce

LEVELS_PER_RANGE = 7  # L, +1, +2, C, +4, +5, U
STEPS_PER_RANGE = LEVELS_PER_RANGE - 1  # 6


def _clean(x: float) -> float | int:
    """Return an int when the value is integral (prints 3007, not 3007.0)."""
    r = round(x, 6)
    return int(r) if float(r).is_integer() else r


@dataclass(frozen=True)
class Range:
    """一個區間：7 個等距價位，中間那個是中心 c。"""

    lower: float
    step: float
    label: str = ""

    @property
    def width(self) -> float:
        return self.step * STEPS_PER_RANGE

    @property
    def upper(self) -> float:
        return self.lower + self.width

    @property
    def center(self) -> float:
        return self.lower + self.step * 3

    @property
    def levels(self) -> list[float | int]:
        return [_clean(self.lower + i * self.step) for i in range(LEVELS_PER_RANGE)]

    def contains(self, price: float) -> bool:
        return self.lower <= price <= self.upper

    def render(self, style: str = "c") -> str:
        """照他的寫法輸出。style='c' → 304c；style='中心' → 304中心；style='short' → 3007 12 17 3022 27 32 3037。"""
        lv = self.levels
        if style == "short":
            return compress(lv, full_idx={0, 3, 6})
        mark = "c" if style == "c" else "中心"
        parts = [f"{v}{mark}" if i == 3 else f"{v}" for i, v in enumerate(lv)]
        return " ".join(parts) + (self.label if self.label else "")


def range_index(price: float, anchor: float, step: float) -> int:
    """price 落在第幾個區間（anchor 所在的區間 = 0，往上 +1，往下 -1）。剛好在邊界時算上面那一區。"""
    width = step * STEPS_PER_RANGE
    return math.floor((price - anchor) / width + 1e-12)


def range_at(index: int, anchor: float, step: float, label: str = "") -> Range:
    return Range(lower=anchor + index * step * STEPS_PER_RANGE, step=step, label=label)


def build_ranges(anchor: float, step: float, start: int = 0, count: int = 3,
                 labels: list[str] | None = None) -> list[Range]:
    """從第 start 個區間開始，往上建 count 個相鄰區間。"""
    labels = labels or []
    out = []
    for k in range(count):
        lab = labels[k] if k < len(labels) else ""
        out.append(range_at(start + k, anchor, step, lab))
    return out


@dataclass(frozen=True)
class Location:
    price: float
    range: Range
    position: float          # 在區間內的位置，0 = L，3 = C，6 = U（可帶小數）
    nearest_level: float
    nearest_role: str        # L / C / U / +1 / +2 / +4 / +5
    distance_to_nearest: float
    distance_to_center: float
    level_below: float
    level_above: float

    def describe(self) -> str:
        r = self.range
        side = "中心之上" if self.price > r.center else ("中心之下" if self.price < r.center else "正在中心")
        if math.isclose(self.level_below, self.level_above):
            around = f"正好在價位 {_clean(self.level_below)}（{self.nearest_role}）上"
        else:
            around = f"下方價位 {_clean(self.level_below)}、上方價位 {_clean(self.level_above)}"
        return (
            f"價格 {_clean(self.price)} 在區間 [{_clean(r.lower)}, {_clean(r.upper)}]（c={_clean(r.center)}），"
            f"{side}；位置 {self.position:.2f}/6；{around}；"
            f"最近的是 {_clean(self.nearest_level)}（{self.nearest_role}，差 {_clean(self.distance_to_nearest)}）"
        )


_ROLE = {0: "L", 1: "+1", 2: "+2", 3: "C", 4: "+4", 5: "+5", 6: "U"}


def locate(price: float, anchor: float, step: float) -> Location:
    idx = range_index(price, anchor, step)
    rng = range_at(idx, anchor, step)
    pos = (price - rng.lower) / step
    k_near = min(max(round(pos), 0), STEPS_PER_RANGE)
    nearest = rng.lower + k_near * step
    below = rng.lower + math.floor(pos + 1e-12) * step
    above = below if math.isclose(below, price) else below + step
    return Location(
        price=price,
        range=rng,
        position=pos,
        nearest_level=nearest,
        nearest_role=_ROLE[k_near],
        distance_to_nearest=price - nearest,
        distance_to_center=price - rng.center,
        level_below=below,
        level_above=above,
    )


# ---------------------------------------------------------------------------
# 他的數字簡寫：「3007 12 17 3022 27 32 3037」「上220 270轉290 340」
# ---------------------------------------------------------------------------

_TOKEN = re.compile(r"\d+(?:\.\d+)?")


def _candidates(tok: str, ref: float) -> list[float]:
    """尾數 tok 在 ref 附近可能代表的完整價位，依距離 ref 由近到遠排序。"""
    n = len(tok)
    base = 10 ** n
    head = int(round(ref)) // base
    cands = [float((head + d) * base + int(tok)) for d in (-1, 0, 1)]
    return sorted(cands, key=lambda c: abs(c - ref))


def expand_token(tok: str, ref: float) -> float:
    """把簡寫尾數補回完整價位：用 ref 的前綴補齊，取最接近 ref 的候選。"""
    if "." in tok or len(tok) >= len(str(abs(int(round(ref))))):
        return float(tok)
    return _candidates(tok, ref)[0]


def _expands_uniquely(tok: str, ref: float, target: float) -> bool:
    c = _candidates(tok, ref)
    return c[0] == target and abs(c[0] - ref) < abs(c[1] - ref)


def compress(values: list[float | int], full_idx: set[int] | None = None,
             ref: float | None = None, uniform: bool = True, min_digits: int = 2) -> str:
    """把一串價位壓成他的簡寫，而且保證 parse_shorthand 能還原。

    - full_idx：哪些位置寫完整數字（金融期的寫法是 L、C、U 寫全：{0, 3, 6}）。
    - ref：參考價（例如小那 26170）。給了 ref 時，第一個數字也可以寫簡寫：「上220 270轉290 340」。
    - uniform：簡寫的位數一致（他寫小那時都用 3 位：220 270 290 340）。
    """
    if full_idx is None:
        full_idx = set() if ref is not None else {0}
    prev = ref
    needed: dict[int, int] = {}
    for i, v in enumerate(values):
        s = str(_clean(v))
        if i in full_idx or prev is None or "." in s:
            prev = v
            continue
        k = min_digits
        while k < len(s) and not _expands_uniquely(s[-k:], prev, float(v)):
            k += 1
        needed[i] = k
        prev = v
    width = max(needed.values(), default=min_digits)
    out = []
    for i, v in enumerate(values):
        s = str(_clean(v))
        if i not in needed:
            out.append(s)
        else:
            k = width if uniform else needed[i]
            out.append(s[-k:] if k < len(s) else s)
    return " ".join(out)


def parse_shorthand(text: str, ref: float | None = None) -> list[float | int]:
    """解析他的簡寫。第一個數字若是簡寫，需要 ref（例如 26170）。

    >>> parse_shorthand("3007 12 17 3022 27 32 3037")
    [3007, 3012, 3017, 3022, 3027, 3032, 3037]
    >>> parse_shorthand("上220 270轉290 340", ref=26170)
    [26220, 26270, 26290, 26340]
    """
    toks = _TOKEN.findall(text)
    out: list[float | int] = []
    prev = ref
    for t in toks:
        if prev is None:
            val = float(t)
        else:
            val = expand_token(t, prev)
        out.append(_clean(val))
        prev = val
    return out


# ---------------------------------------------------------------------------
# 小區間的細部價位模板（methodology H-05）
#   A001：26170中心 → 上220 270轉290 340／下120 090轉070 020
#   A003：26770中心 → 上820 870轉890 940／下720 690轉670 620
#   兩次的間距完全相同，所以是固定模板，不是看當天開高低收。
# ---------------------------------------------------------------------------

NQ_FINE_UP = (50, 100, 120, 170)    # 上：第一組 +50 +100，轉第二組 +120 +170
NQ_FINE_DOWN = (50, 80, 100, 150)   # 下：第一組 −50 −80，轉第二組 −100 −150


@dataclass(frozen=True)
class FineLevels:
    center: float
    up: tuple[float, ...]
    down: tuple[float, ...]

    def render(self) -> list[str]:
        """照他的寫法：['26770中心', '上820 870轉890 940', '下720 690轉670 620']。"""
        def line(prefix: str, vals: tuple[float, ...]) -> str:
            toks = compress(list(vals), ref=self.center).split()
            return f"{prefix}{' '.join(toks[:2])}轉{' '.join(toks[2:])}"
        return [f"{_clean(self.center)}中心", line("上", self.up), line("下", self.down)]


def fine_levels(center: float, up: tuple[float, ...] = NQ_FINE_UP,
                down: tuple[float, ...] = NQ_FINE_DOWN) -> FineLevels:
    """以小區間中心產生細部價位：上方兩組、下方兩組，每組兩個價位。"""
    return FineLevels(
        center=center,
        up=tuple(_clean(center + d) for d in up),
        down=tuple(_clean(center - d) for d in down),
    )


# ---------------------------------------------------------------------------
# 從他給的幾個價位反推格線
# ---------------------------------------------------------------------------

def _gcd_fraction(values: list[Fraction]) -> Fraction:
    def g(a: Fraction, b: Fraction) -> Fraction:
        num = math.gcd(a.numerator * b.denominator, b.numerator * a.denominator)
        return Fraction(num, a.denominator * b.denominator)
    return reduce(g, values)


def infer_step_candidates(levels: list[float], min_step: float = 0) -> list[float | int]:
    """給一組應該在同一格線上的價位，回傳可能的 step（差值的公因數，大到小）。"""
    lv = sorted(set(Fraction(str(x)) for x in levels))
    diffs = [b - a for a, b in zip(lv, lv[1:]) if b != a]
    if not diffs:
        return []
    g = _gcd_fraction(diffs)
    cands = []
    for k in range(1, 61):
        s = g / k
        if s < Fraction(str(min_step)) or s <= 0:
            break
        cands.append(_clean(float(s)))
    return cands


def _table(args: argparse.Namespace) -> None:
    rngs = build_ranges(args.anchor, args.step, start=args.start, count=args.count, labels=args.labels)
    for r in reversed(rngs) if args.desc else rngs:
        print(r.render(style=args.style))


def _locate(args: argparse.Namespace) -> None:
    print(locate(args.price, args.anchor, args.step).describe())


def _parse(args: argparse.Namespace) -> None:
    print(parse_shorthand(args.text, ref=args.ref))


def _infer(args: argparse.Namespace) -> None:
    print(infer_step_candidates(args.levels, min_step=args.min_step))


def _fine(args: argparse.Namespace) -> None:
    fl = fine_levels(args.center, tuple(args.up), tuple(args.down))
    print("\n".join(fl.render()))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="區間格線工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("table", help="印出區間表（照他的格式）")
    t.add_argument("--anchor", type=float, required=True, help="任一區間的下緣 L")
    t.add_argument("--step", type=float, required=True)
    t.add_argument("--start", type=int, default=0, help="從第幾個區間開始（anchor 那區 = 0）")
    t.add_argument("--count", type=int, default=3)
    t.add_argument("--labels", nargs="*", default=None)
    t.add_argument("--style", choices=["c", "中心", "short"], default="c")
    t.add_argument("--desc", action="store_true", help="由上往下印")
    t.set_defaults(func=_table)

    lo = sub.add_parser("locate", help="價格在格線中的位置")
    lo.add_argument("--anchor", type=float, required=True)
    lo.add_argument("--step", type=float, required=True)
    lo.add_argument("--price", type=float, required=True)
    lo.set_defaults(func=_locate)

    p = sub.add_parser("parse", help="解析簡寫，例如 '上220 270轉290 340'")
    p.add_argument("text")
    p.add_argument("--ref", type=float, default=None)
    p.set_defaults(func=_parse)

    i = sub.add_parser("infer", help="從價位反推可能的 step")
    i.add_argument("levels", nargs="+", type=float)
    i.add_argument("--min-step", type=float, default=0)
    i.set_defaults(func=_infer)

    fn = sub.add_parser("fine", help="小區間細部價位（預設用小那模板）")
    fn.add_argument("--center", type=float, required=True)
    fn.add_argument("--up", type=float, nargs=4, default=list(NQ_FINE_UP))
    fn.add_argument("--down", type=float, nargs=4, default=list(NQ_FINE_DOWN))
    fn.set_defaults(func=_fine)

    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

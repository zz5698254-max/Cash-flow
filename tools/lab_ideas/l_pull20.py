"""做多：四均多頭回測 20 均收紅。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "做多：四均多頭回測 20 均收紅", "why": "順勢拉回", "from": "趨勢"}


def entry(c):
    if not 6 <= c.i <= 24 or len(c.bars) < 3 or I.px(c) > c.pc * 1.06 or I.px(c) < c.pc * .94:
        return None
    p, b, x = I.px(c), c.bars, I.closes(c)
    return (1, I.low(c) * .997, None) if I.mean(x[-10:]) > I.mean(x[-20:]) > I.mean(x[-40:]) and b[-1][3] <= I.mean(x[-20:]) < p and p > b[-1][1] else None

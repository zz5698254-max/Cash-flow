"""做多：跌破昨低後站回來。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "做多：跌破昨低後站回來", "why": "假跌破", "from": "假跌破（Turtle Soup）"}


def entry(c):
    if not 2 <= c.i <= 24 or len(c.bars) < 3 or I.px(c) > c.pc * 1.06 or I.px(c) < c.pc * .94:
        return None
    p, b, x = I.px(c), c.bars, I.closes(c)
    return (1, I.low(c) * .997, None) if (lambda l: I.low(c) < l < p and b[-2][4] < l)(min(q[3] for q in c.y)) else None

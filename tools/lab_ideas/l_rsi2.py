"""做多：RSI5 <10 之後第一根紅 K 收過前高。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "做多：RSI5 <10 之後第一根紅 K 收過前高", "why": "超賣反彈", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 24 or len(c.bars) < 3 or I.px(c) > c.pc * 1.06 or I.px(c) < c.pc * .94:
        return None
    p, b, x = I.px(c), c.bars, I.closes(c)
    return (1, I.low(c) * .997, None) if min(I.rsi(x[:-1], 5), I.rsi(x[:-2], 5)) < 10 and p > b[-2][2] and p > b[-1][1] else None

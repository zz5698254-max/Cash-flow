"""振幅 ≥6% 開盤空，賺到一個平常振幅就出。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "振幅 ≥6% 開盤空，賺到一個平常振幅就出", "why": "賺到一天份的波動就落袋", "from": "出場方式"}


def entry(c):
    if c.i != 0 or not I.safe(c) or I.adr(c) < .06:
        return None
    return I.short(c, 9e9)


def manage(c, p):
    return c.bars[-1][4] <= p['px'] * (1 - I.adr(c))

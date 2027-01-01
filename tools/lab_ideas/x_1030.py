"""振幅 ≥6% 開盤空，10:30 出場。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "振幅 ≥6% 開盤空，10:30 出場", "why": "早盤的賣壓集中在第一個小時多", "from": "出場方式"}


def entry(c):
    if c.i != 0 or not I.safe(c) or I.adr(c) < .06:
        return None
    return I.short(c, 9e9)


def manage(c, p):
    return c.i >= 17

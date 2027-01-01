"""振幅 ≥6% 開盤空，漲到平盤 +6.5% 就出。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "振幅 ≥6% 開盤空，漲到平盤 +6.5% 就出", "why": "避開鎖漲停：接近 7% 有三到四成會鎖，提早走", "from": "避開鎖漲停"}


def entry(c):
    if c.i != 0 or not I.safe(c) or I.adr(c) < .06:
        return None
    return I.short(c, 9e9)


def manage(c, p):
    return c.bars[-1][4] >= c.pc * 1.065

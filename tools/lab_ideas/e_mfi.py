"""今天創高但 MFI 低於 60、黑 K，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "今天創高但 MFI 低於 60、黑 K，放空", "why": "價漲但錢沒跟上", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if b[-2][2] >= I.high(c) - 1e-9 and I.mfi(c) < 60 and p < b[-1][1] else None

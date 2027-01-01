"""碰昨高收不過、黑 K，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "碰昨高收不過、黑 K，放空", "why": "昨天高點是套牢區上緣", "from": "昨高反壓"}


def entry(c):
    if not 1 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if (lambda h: b[0][1] < h and b[-1][2] >= h * .998 and p < h and p < b[-1][1])(max(q[2] for q in c.y)) else None

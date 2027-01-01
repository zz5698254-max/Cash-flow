"""爆量（前 6 根平均的 2.5 倍）的那根收黑，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "爆量（前 6 根平均的 2.5 倍）的那根收黑，放空", "why": "大量換手後價不漲", "from": "量價"}


def entry(c):
    if not 7 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if b[-1][5] >= 2.5 * I.mean(q[5] for q in b[-7:-1]) and p < b[-1][1] else None

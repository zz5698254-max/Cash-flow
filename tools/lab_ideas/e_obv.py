"""價格在開盤上、但黑 K 的量比紅 K 多，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "價格在開盤上、但黑 K 的量比紅 K 多，放空", "why": "價撐著、量在出貨", "from": "量價"}


def entry(c):
    if not 5 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if p > b[0][1] and sum(q[5] * ((q[4] > q[1]) - (q[4] < q[1])) for q in b) < -.15 * sum(q[5] for q in b) else None

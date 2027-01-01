"""雙頂：兩個高點差 0.4% 以內、跌破中間低點，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "雙頂：兩個高點差 0.4% 以內、跌破中間低點，放空", "why": "第二次攻不過，和現行二攻同理但不用區間", "from": "型態"}


def entry(c):
    if not 6 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if len(b) > 6 and (lambda m: 0 < m < len(b) - 5 and (lambda r: max(q[2] for q in r) >= b[m][2] * .996 and p < min(q[3] for q in r[:max(1, r.index(max(r, key=lambda q: q[2])))]))(b[m + 2:-1]))(max(range(len(b)), key=lambda j: b[j][2])) else None

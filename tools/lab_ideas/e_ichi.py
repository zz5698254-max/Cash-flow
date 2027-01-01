"""轉換線跌破基準線（9、26 根），放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "轉換線跌破基準線（9、26 根），放空", "why": "一目均衡表轉空", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if (lambda m, t: m(t[-9:]) < m(t[-26:]) and m(t[-10:-1]) >= m(t[-27:-1]))(lambda w: (max(q[2] for q in w) + min(q[3] for q in w)) / 2, I.tail(c, 27)) else None

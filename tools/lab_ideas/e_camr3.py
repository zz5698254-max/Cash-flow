"""碰 Camarilla R3 收回下面，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "碰 Camarilla R3 收回下面，放空", "why": "歐美當沖客常用的反轉價位：昨收 + 振幅 × 0.275", "from": "網路上的公開指標"}


def entry(c):
    if not 1 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if (lambda r: max(q[2] for q in b[-3:]) >= r > p and p < b[-1][1])(c.pc + (max(q[2] for q in c.y) - min(q[3] for q in c.y)) * .275) else None

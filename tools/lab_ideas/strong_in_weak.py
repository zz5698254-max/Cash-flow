"""大盤跳空開低，個股 09:30 還在平盤上、又創今天新高就做多。"""
META = {"name": "大盤開低、個股逆勢強做多", "why": "大盤開低時還站在平盤上，代表有人主動買；大盤回穩時最先被追，和現行的空單方向相反，可以互補", "from": "相對強弱"}


def entry(c):
    if c.m0 is None or c.m0 > -.004 or not 6 <= c.i <= 24:
        return None
    b, old = c.bars[-1], c.bars[:-1]
    if min(q[4] for q in c.bars) < c.pc or b[4] <= max(q[2] for q in old):
        return None
    return 1, min(q[3] for q in c.bars[-6:]), None

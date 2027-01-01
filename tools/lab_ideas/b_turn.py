"""現行策略，只做週轉率 ≥15%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "現行策略，只做週轉率 ≥15%", "why": "熱門股退潮快", "from": "現行策略的改良"}


def entry(c):
    if not c.base or c.i != c.base[0]:
        return None
    p = I.px(c)
    return (-1, c.base[1], None) if c.turn >= .15 else None

"""現行策略，已漲 6% 以上不做、停損最遠 +8.5%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "現行策略，已漲 6% 以上不做、停損最遠 +8.5%", "why": "避開鎖漲停", "from": "現行策略的改良"}


def entry(c):
    if not c.base or c.i != c.base[0]:
        return None
    p = I.px(c)
    return (-1, min(c.base[1], c.pc * I.CAP), None) if p <= c.pc * I.NEAR and min(c.base[1], c.pc * I.CAP) > p else None

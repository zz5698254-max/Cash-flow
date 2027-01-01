"""現行策略，停損放寬到現價 + 半個平常振幅。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "現行策略，停損放寬到現價 + 半個平常振幅", "why": "同上，照波動放", "from": "現行策略的改良"}


def entry(c):
    if not c.base or c.i != c.base[0]:
        return None
    p = I.px(c)
    return I.short(c, max(c.base[1], p * (1 + I.adr(c) / 2))) if p <= c.pc * I.NEAR else None

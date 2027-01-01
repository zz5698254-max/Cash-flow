"""09:30 放空：振幅 ≥6%、停損放寬。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:30 放空：振幅 ≥6%、停損放寬", "why": "big_range 的停損放今天高點，停損率 55%；改半個平常振幅", "from": "big_range 的修改"}


def entry(c):
    if c.i != 5 or not I.safe(c):
        return None
    p, b, A = I.px(c), c.bars, I.adr(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if A >= .06 else None

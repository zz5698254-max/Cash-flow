"""09:05 放空：大盤開高 ≥0.5%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：大盤開高 ≥0.5%", "why": "大盤帶動的開高，個股不一定有自己的買盤", "from": "大盤"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if (c.m0 or 0) >= .005 else None

"""09:05 放空：大盤開低，個股在平盤上。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：大盤開低，個股在平盤上", "why": "逆勢硬撐，大盤弱撐不久", "from": "大盤"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if (c.m0 or 0) < 0 else None

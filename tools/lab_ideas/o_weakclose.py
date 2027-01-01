"""09:05 放空：昨天大漲卻收在當天下半部。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天大漲卻收在當天下半部", "why": "昨天追高的人套著，今天開在平盤上就想解套", "from": "套牢量"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if (lambda h, l: h > l and (c.pc - l) / (h - l) < .5)(max(q[2] for q in c.y), min(q[3] for q in c.y)) else None

"""09:05 放空：第一根留長上影（≥50%）、整根 ≥1%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：第一根留長上影（≥50%）、整根 ≥1%", "why": "開盤衝高馬上被賣下來，賣壓現形", "from": "K 線型態"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if I.wick(c.bars[0]) >= .5 and (c.bars[0][2] - c.bars[0][3]) / c.pc >= .01 else None

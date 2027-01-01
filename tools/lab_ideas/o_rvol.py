"""09:05 放空：第一根量是昨天第一根的 1.5 倍以上、收紅。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：第一根量是昨天第一根的 1.5 倍以上、收紅", "why": "開盤爆量追價，買盤一次用完", "from": "量價"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if c.bars[0][4] > c.bars[0][1] and c.bars[0][5] >= 1.5 * next((q[5] for q in c.y if q[0] == 0), 9e18) else None

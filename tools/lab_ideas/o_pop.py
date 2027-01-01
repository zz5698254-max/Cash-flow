"""09:05 放空：第一根 5 分 K 漲 ≥1.5%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：第一根 5 分 K 漲 ≥1.5%", "why": "開盤搶進推太快，第一波追價完就回", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if c.bars[0][4] / c.bars[0][1] - 1 >= .015 else None

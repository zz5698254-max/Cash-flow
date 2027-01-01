"""09:05 放空：昨天週轉率 ≥20%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天週轉率 ≥20%", "why": "換手越兇短線客越多，隔天早盤要出的人多", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if c.turn >= .20 else None

"""開在平盤下 1% 以上，拉過平盤後第一根收黑、收盤還在平盤上，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "開低拉過平盤後第一根黑 K，放空",
        "why": "昨天追高的人一開盤就賠錢，拉回平盤是他們能平手出場的第一個機會，所以平盤本身應該有賣壓；開低也表示隔夜沒有人想追。對照是隨便空（A +0.35%），要明顯比它好",
        "from": "處分效果（賠錢的等平手才賣），新的資訊：平盤當壓力"}


def entry(c):
    if not 1 <= c.i <= 35 or c.bars[0][1] > c.pc * .99 or not I.safe(c):
        return None
    _, o, _, _, p, _ = c.bars[-1]
    return I.short(c, p * (1 + I.adr(c) / 2)) if p < o else None

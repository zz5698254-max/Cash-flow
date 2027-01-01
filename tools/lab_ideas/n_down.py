"""昨漲不到 3% 的熱門股，昨天跌 ≥4%、今天反彈在平盤上就空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "昨漲不到 3% 的熱門股，昨天跌 ≥4%、今天反彈在平盤上就空", "why": "跌勢中的反彈有解套賣壓", "from": "換一群股票（現行不做的）"}


def entry(c):
    if not 0 <= c.i <= 0 or c.chg >= .03 or not c.pc <= I.px(c) <= c.pc * I.NEAR:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, 9e9) if c.chg <= -.04 else None

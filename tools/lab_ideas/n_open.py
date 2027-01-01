"""昨漲不到 3% 的熱門股，09:05 在平盤上就空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "昨漲不到 3% 的熱門股，09:05 在平盤上就空", "why": "掃描只看昨漲 ≥3%；昨天沒漲的熱門股盤中平均也是往下，和現行完全不重疊", "from": "換一群股票（現行不做的）"}


def entry(c):
    if not 0 <= c.i <= 0 or c.chg >= .03 or not c.pc <= I.px(c) <= c.pc * I.NEAR:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, 9e9) if True else None

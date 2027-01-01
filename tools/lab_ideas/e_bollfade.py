"""收在布林上軌外（2 倍標準差以上）後第一根黑 K，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "收在布林上軌外（2 倍標準差以上）後第一根黑 K，放空", "why": "離平均太遠、第一根轉弱就空", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.boll(x[:-1])[0] >= 2 and b[-1][4] < b[-1][1] else None

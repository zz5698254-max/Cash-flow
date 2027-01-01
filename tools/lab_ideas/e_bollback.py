"""碰布林上軌後收回中線下，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "碰布林上軌後收回中線下，放空", "why": "衝高失敗回到平均以下", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if max(I.boll(x[:-k])[0] for k in range(1, 9)) >= 1.8 and I.boll(x)[0] < 0 else None

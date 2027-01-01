"""KD 在 70 以上死亡交叉，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "KD 在 70 以上死亡交叉，放空", "why": "最多人看的短線轉弱訊號", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    k, d = I.kd(c)
    z = c.bars
    c.bars = z[:-1]
    k0, d0 = I.kd(c)
    c.bars = z
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if k0 >= d0 and k < d and k0 >= 70 else None

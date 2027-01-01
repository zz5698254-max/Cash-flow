"""放量但走不動：3 根量大於再前 6 根的 1.3 倍、價格變動 <0.5%、在今高 1% 內，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "放量但走不動：3 根量大於再前 6 根的 1.3 倍、價格變動 <0.5%、在今高 1% 內，放空", "why": "有人在上面倒貨", "from": "量價"}


def entry(c):
    if not 9 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.mean(q[5] for q in b[-3:]) >= 1.3 * I.mean(q[5] for q in b[-9:-3]) and abs(p / b[-3][1] - 1) < .005 and p >= I.high(c) * .99 else None

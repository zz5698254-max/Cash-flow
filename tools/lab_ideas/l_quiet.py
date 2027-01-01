"""做多：平常振幅 <4% 的，過前 30 分高而且在均價上。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "做多：平常振幅 <4% 的，過前 30 分高而且在均價上", "why": "波動小的股票比較會走趨勢，之前的追突破都是大波動的", "from": "趨勢"}


def entry(c):
    if not 6 <= c.i <= 18 or len(c.bars) < 3 or I.px(c) > c.pc * 1.06 or I.px(c) < c.pc * .94:
        return None
    p, b, x = I.px(c), c.bars, I.closes(c)
    return (1, p * .97, None) if I.adr(c) < .04 and p > max(q[2] for q in b if q[0] < 6) and p > I.vwap(b) else None

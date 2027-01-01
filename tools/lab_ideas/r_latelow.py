"""11:00～12:00 才跌破撐了一小時以上的今天低點，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "11 點後跌破撐了一小時以上的今低，放空",
        "why": "早上進場做當沖多的人停損多半放今低；撐很久才破，套住的人最多，而且離收盤近、當天一定要賣。只做平常振幅 ≥5% 的，剩下的時間才跌得出成本",
        "from": "當沖平倉壓力、和現行互補（11 點以後）"}


def entry(c):
    if not 24 <= c.i <= 35 or not I.safe(c) or I.adr(c) < .05:
        return None
    b = c.bars[:-1]
    lo = min(q[3] for q in b)
    k = max(q[0] for q in b if q[3] <= lo + 1e-9)
    p = I.px(c)
    return I.short(c, p * (1 + I.adr(c) / 2)) if p < lo - 1e-9 and c.i - k >= 12 else None

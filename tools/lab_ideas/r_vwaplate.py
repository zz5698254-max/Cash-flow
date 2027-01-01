"""10 點以後一直在均價下面至少一小時，11:00～12:30 第一次反彈碰均價收不過，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "11 點後第一次反彈到均價收不過，放空",
        "why": "被壓在均價下面一小時以上，今天買的人大多賠錢；收盤前一定要出的當沖多單會等反彈到平手就賣。e_vwaprej 沒限時間、多半在早盤，這個專看午盤。對照是 e_vwaprej（A +0.33%），要明顯比它好",
        "from": "當沖平倉壓力、和現行互補（11 點以後）"}


def entry(c):
    if not 24 <= c.i <= 41 or not I.safe(c):
        return None
    b, v, s, W = c.bars, 0., 0., []
    for q in b:
        v += q[5]
        s += (q[2] + q[3] + q[4]) / 3 * q[5]
        W.append(s / v if v else q[4])
    if len(b) < 13 or not all(q[2] < w for q, w in zip(b[-13:-1], W[-13:-1])):
        return None
    p = b[-1][4]
    return I.short(c, p * (1 + I.adr(c) / 2)) if b[-1][2] >= W[-1] * .999 and p < W[-1] else None

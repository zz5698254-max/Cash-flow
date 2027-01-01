"""整個早上都站在均價線上，11 點以後第一次收破均價線放空。"""
META = {"name": "11 點後第一次跌破均價線放空", "why": "早上一直在均價之上，當沖多單都有賺；11 點後第一次收破均價，平均的買方由賺轉賠，又必須在收盤前沖掉，賣壓集中在尾盤。現行策略 11 點以後沒有優勢，這是補那段。停損放最近 1 小時高點", "from": "當日均價線（VWAP）、和現行互補"}


def entry(c):
    if c.chg < .03 or not 6 <= c.i <= 41:
        return None
    pv = v = 0.
    below = None
    for q in c.bars:
        pv += (q[2] + q[3] + q[4]) / 3 * q[5]
        v += q[5]
        if q[0] >= 6 and v and q[4] < pv / v:
            below = q[0]
            break
    return (-1, max(q[2] for q in c.bars[-12:]), None) if below == c.i and c.i >= 24 else None

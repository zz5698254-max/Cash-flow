"""開盤先跌 1.5% 以上，反彈到開盤價附近站不上去，跌破前一根低點放空。"""
META = {"name": "反彈到開盤價不過放空", "why": "開盤是全天成交最大的時候，跌下去後買在開盤的人套著，反彈回開盤價就解套賣出；站不上去代表賣壓還在。停損就在開盤價上面一點，很近，賺賠比比停損放今天高點的好", "from": "套牢成本、上一輪停損太遠的檢討"}


def entry(c):
    if c.chg < .03 or not 5 <= c.i <= 30:
        return None
    o = c.bars[0][1]
    lo = min(c.bars[:-2], key=lambda q: q[3]) if len(c.bars) > 3 else None
    if lo is None or lo[3] > o * .985 or max(q[2] for q in c.bars) > o * 1.01:
        return None
    near = [q for q in c.bars[-3:] if q[0] > lo[0] and q[2] >= o * .997]
    b = c.bars[-1]
    return (-1, max(o * 1.005, max(q[2] for q in near)), None) if near and b[4] < o and b[4] < c.bars[-2][3] else None

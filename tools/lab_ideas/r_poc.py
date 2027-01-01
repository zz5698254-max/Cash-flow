"""跌到今天成交最密集的價位下面，反彈碰到它收不過的黑 K 放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "反彈到今天最大量價位收不過，放空",
        "why": "今天量最多的價位是最多當沖多單的成本，跌下去再彈回來時，套牢的人想平手出場。均價只是平均、不一定有人在那裡成交，最大量價位才有。對照是反彈均價不過的 e_vwaprej（A +0.33%）和隨便空（+0.35%），要明顯比它們好",
        "from": "價量分布（volume profile）的公開打法"}


def entry(c):
    if not 6 <= c.i <= 35 or not I.safe(c):
        return None
    w = c.pc * .005                                                            # 半個百分點一格
    v = {}
    for q in c.bars[:-1]:
        a, b = int(q[3] / w), int(q[2] / w)
        for k in range(a, b + 1):
            v[k] = v.get(k, 0) + q[5] / (b - a + 1)
    L = (max(v, key=v.get) + .5) * w
    _, o, h, _, p, _ = c.bars[-1]
    was = min(q[3] for q in c.bars[-7:-1]) <= L * .99                          # 之前半小時內離開過 1%
    return I.short(c, p * (1 + I.adr(c) / 2)) if was and h >= L * .998 and p < L and p < o else None

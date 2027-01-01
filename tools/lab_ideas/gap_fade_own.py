"""gap_fade 的跳空改成扣掉大盤跳空之後還有 2%。"""
META = {"name": "個股自己跳空開高走低放空", "why": "跟著大盤一起跳空的有消息面支撐，不容易回補；扣掉大盤之後還多跳 2% 的，才是隔夜追這一檔的人，開盤收黑就是他們在跑。其餘規則和 gap_fade 相同", "from": "gap_fade 第 2 次修改（最後一次）"}


def entry(c):
    if c.m0 is None or c.chg < .03 or not 3 <= c.i <= 12 or c.bars[0][1] / c.pc - 1 - c.m0 < .02:
        return None
    f = [q for q in c.bars if q[0] < 3]
    if len(f) < 3 or f[-1][4] >= f[0][1]:
        return None
    return (-1, max(q[2] for q in c.bars), None) if c.bars[-1][4] < min(q[3] for q in f) else None

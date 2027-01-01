"""昨天最後 30 分鐘拉 1.5% 以上、沒鎖漲停，今天第一根 5 分 K 收完放空，停損開盤價 +3%。"""
META = {"name": "昨天尾盤急拉的，隔天開盤就空", "why": "美股研究有收盤前 30 分鐘由散戶注意力和空單回補推動、之後反轉的現象；尾盤急拉常是當沖空單回補或作價，不是真的有人要留，隔天沒有後續買盤就會吐回去", "from": "網路搜尋到的論文（End-of-Day Reversal）"}


def entry(c):
    if c.i != 0 or c.chg < .03 or c.chg > .093:
        return None
    a = [q for q in c.y if q[0] < 48]
    return (-1, c.bars[0][1] * 1.03, None) if a and c.pc / a[-1][4] - 1 >= .015 else None

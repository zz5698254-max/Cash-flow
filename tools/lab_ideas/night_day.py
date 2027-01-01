"""前 15～20 天漲在隔夜、跌在盤中的股票，09:30 放空。進場、停損和 blind_short 一樣，只多日 K 條件，好直接比。"""
META = {"name": "平常漲在隔夜、跌在盤中的，09:30 放空", "why": "論文 A Tug of War（Lou、Polk、Skouras）：隔夜和盤中的報酬各自會延續，隔夜買的人和盤中賣的人是不同一群。前 15～20 天隔夜合計是漲、盤中合計是跌的，盤中賣壓應該會繼續；和 blind_short 比毛利", "from": "論文、日 K 狀態"}


def entry(c):
    if c.chg < .03 or c.i != 5:
        return None
    day = sum(x[3] / x[0] - 1 for x in c.d)
    night = sum(b[0] / a[3] - 1 for a, b in zip(c.d, c.d[1:]))
    return (-1, max(q[2] for q in c.bars), None) if night > 0 > day else None

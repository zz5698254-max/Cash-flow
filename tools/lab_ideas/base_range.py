"""現行策略主打那組，只做前 15～20 天平均日振幅 7% 以上的。"""
META = {"name": "現行策略只做平常振幅大的", "why": "成本占股價的比例差不多固定，振幅大的股票碰到反壓後往下掉的百分比比較大，扣成本剩比較多；big_range 在三段樣本毛利都比隨便空高。看現行策略加這個濾網會不會變好", "from": "現行策略的濾網、big_range"}


def entry(c):
    if not c.base or c.i != c.base[0]:
        return None
    return (-1, c.base[1], None) if sum((x[1] - x[2]) / x[0] for x in c.d) / len(c.d) >= .07 else None

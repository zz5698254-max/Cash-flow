"""前 15～20 天平均日振幅 7% 以上的，09:30 放空。進場、停損和 blind_short 一樣。"""
META = {"name": "平常振幅 7% 以上的才空，09:30 放空", "why": "成本占股價的比例差不多固定，振幅大的股票同樣往下掉一段、賺的百分比比較大，成本吃掉的比例就小。和 blind_cheap 同一個道理、換一個做法；和 blind_short 比毛利", "from": "blind_cheap 學到的（成本相對波動）"}


def entry(c):
    if c.chg < .03 or c.i != 5:
        return None
    r = sum((x[1] - x[2]) / x[0] for x in c.d) / len(c.d)
    return (-1, max(q[2] for q in c.bars), None) if r >= .07 else None

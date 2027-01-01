"""blind_cheap 加一個條件：09:30 時低於開盤價、也低於今天均價。"""
META = {"name": "一檔占比小，09:30 已經轉弱才空", "why": "blind_cheap 停損率 50%，因為連還在往上攻的也空。Market Intraday Momentum（Gao、Han、Li、Zhou）：前半小時的方向會延續；09:30 低於開盤價又低於均價，代表早上買的人平均已經套著，停損應該變少、毛利變大。第 1 次修改；母版已經看過 C，這版就算過關也要打折看", "from": "blind_cheap 修改、論文"}


def entry(c):
    if c.chg < .03 or c.i != 5:
        return None
    px = c.bars[-1][4]
    t = .1 if px < 100 else .5 if px < 500 else 1 if px < 1000 else 5
    v = sum(q[5] for q in c.bars)
    if t / px > .0015 or not v:
        return None
    avg = sum((q[2] + q[3] + q[4]) / 3 * q[5] for q in c.bars) / v
    return (-1, max(q[2] for q in c.bars), None) if px < c.bars[0][1] and px < avg else None

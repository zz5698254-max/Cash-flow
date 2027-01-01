"""昨天漲 3% 以上但量比前 15～20 天平均少，09:30 放空。進場、停損和 blind_short 一樣。"""
META = {"name": "昨天量縮上漲的隔天，09:30 放空", "why": "blowoff_day 爆量的毛利只有 +0.25%，比隨便空的 +0.42% 差，代表爆量的買盤隔天還在。反過來，量縮上漲是賣的人暫時不賣、不是有人追，隔天盤中賣壓回來就沒人接。和 blind_short 比毛利", "from": "上一輪學到的（blowoff_day 的反面）"}


def entry(c):
    if c.chg < .03 or c.i != 5:
        return None
    p = c.d[:-1]
    return (-1, max(q[2] for q in c.bars), None) if c.d[-1][4] < sum(x[4] for x in p) / len(p) else None

"""離前 15～20 天均價很遠、昨天量是平常 3 倍以上，09:30 放空。進場、停損和 blind_short 一樣。"""
META = {"name": "漲離均價太遠又爆量的隔天，09:30 放空", "why": "爆量大漲會引來追價的散戶，買盤集中在那一兩天；收盤高出前 15～20 天均價 15% 以上、量又是平常 3 倍以上，短線獲利的人多、接手的人用完了，隔天盤中應該比一般的大漲股更容易往下。和 blind_short 比毛利", "from": "上一輪的下一步（日 K 狀態）、注意力買盤反轉"}


def entry(c):
    if c.chg < .03 or c.i != 5:
        return None
    p = c.d[:-1]
    far = c.pc / (sum(x[3] for x in p) / len(p)) - 1
    vol = c.d[-1][4] / max(1, sum(x[4] for x in p) / len(p))
    return (-1, max(q[2] for q in c.bars), None) if far >= .15 and vol >= 3 else None

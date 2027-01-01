"""盤中穿過昨天高點、30 分鐘內收回昨高以下並跌破前一根低點，放空。"""
META = {"name": "過昨高失敗放空", "why": "昨高是大家都看得到的價位，穿過去會引出追價和空單停損；收不住就代表那一波買盤用完、追的人被套。和 fail_break 的差別是價位不是今天早上自己走出來的，而是所有人都看得到的昨高", "from": "海龜湯（Turtle Soup，假突破反做）"}


def entry(c):
    if c.chg < .03 or not 2 <= c.i <= 24 or c.bars[0][1] >= (yh := max(q[2] for q in c.y)):
        return None
    x = next((q for q in c.bars if q[2] > yh), None)
    if x is None or c.i - x[0] > 6 or c.i == x[0]:
        return None
    b = c.bars[-1]
    return (-1, max(q[2] for q in c.bars), None) if b[4] < yh and b[4] < c.bars[-2][3] else None

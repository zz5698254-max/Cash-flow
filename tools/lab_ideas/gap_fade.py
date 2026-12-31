"""跳空開高、第一個 15 分鐘收黑，跌破這 15 分鐘低點放空。"""
META = {"name": "跳空開高走低，破 15 分低放空", "why": "昨天大漲又跳空，隔夜買的人在開盤獲利了結；第一個 15 分鐘就收黑代表追價接不住，不用等碰到區間，可以補現行沒訊號的日子", "from": "開盤跳空回補"}


def entry(c):
    if c.chg < .03 or not 3 <= c.i <= 12 or c.bars[0][1] < c.pc * 1.02:
        return None
    f = [q for q in c.bars if q[0] < 3]
    if len(f) < 3 or f[-1][4] >= f[0][1]:
        return None
    return (-1, max(q[2] for q in c.bars), None) if c.bars[-1][4] < min(q[3] for q in f) else None

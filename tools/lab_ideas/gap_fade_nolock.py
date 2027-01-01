"""gap_fade 只做昨天沒收漲停的。"""
META = {"name": "跳空開高走低放空，只做昨天沒鎖漲停的", "why": "昨天鎖漲停的還有沒買到的排隊買盤，今天回檔有人接；沒鎖住的，想買的昨天都買到了，跳空後只剩獲利了結。其餘規則和 gap_fade 相同", "from": "gap_fade 第 1 次修改"}


def entry(c):
    if not .03 <= c.chg < .095 or not 3 <= c.i <= 12 or c.bars[0][1] < c.pc * 1.02:
        return None
    f = [q for q in c.bars if q[0] < 3]
    if len(f) < 3 or f[-1][4] >= f[0][1]:
        return None
    return (-1, max(q[2] for q in c.bars), None) if c.bars[-1][4] < min(q[3] for q in f) else None

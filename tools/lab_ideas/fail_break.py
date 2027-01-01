"""突破前 30 分高點後 30 分鐘內收回區間、又跌破突破那根的低點放空。"""
META = {"name": "早盤突破失敗放空", "why": "orb_long 顯示早盤突破追多平均賠 1%；突破後收回高點以下、連突破那根的低點也跌破，追價的人全套住，停損賣壓會往下推。停損放今天高點", "from": "上一輪 orb_long 的反向"}


def entry(c):
    if c.chg < .03 or not 7 <= c.i <= 24:
        return None
    f = [q for q in c.bars if q[0] < 6]
    if len(f) < 5:
        return None
    hi = max(q[2] for q in f)
    br = next((q for q in c.bars if q[0] >= 6 and q[4] > hi), None)
    if br is None or not 0 < c.i - br[0] <= 6:
        return None
    b = c.bars[-1]
    return (-1, max(q[2] for q in c.bars), None) if b[4] < hi and b[4] < br[3] else None

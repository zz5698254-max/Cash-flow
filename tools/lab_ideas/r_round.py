"""碰整數關卡（100 以下每 10 元、500 以下每 50 元、1000 以下每 100 元、以上每 500 元）收不過的黑 K 放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "碰整數關卡收不過、黑 K，放空",
        "why": "很多人把停利單掛在整數價，第一次碰到時賣單特別厚；散戶多的股票應該更明顯。對照是一般碰昨高收不過的 e_yhrej 和隨便空（A +0.35%）",
        "from": "整數關卡掛單集中的文獻（Osler 等），新的資訊：價位本身"}


def entry(c):
    if not 1 <= c.i <= 35 or not I.safe(c):
        return None
    _, o, h, _, p, _ = c.bars[-1]
    s = 10 if h < 99 else 50 if h < 495 else 100 if h < 990 else 500
    L = round(h / s) * s
    if not L * .997 <= h <= L * 1.003 or p >= o or p >= L or c.bars[0][1] >= L * .99:
        return None
    return I.short(c, p * (1 + I.adr(c) / 2))

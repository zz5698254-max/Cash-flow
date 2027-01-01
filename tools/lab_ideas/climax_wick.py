"""創今天新高的爆量長上影，下一根收在它的低點以下放空。"""
META = {"name": "創高爆量長上影，破低放空", "why": "漲了一段後出現今天最大量、又留長上影，代表大量追價買在高點卻被賣下來；下一根破低，這批人全部套住。停損就在影線頂，賺賠比好。現行二攻要等第二次攻，這是第一次就出大量的情況", "from": "量價高潮（climax）、和現行互補"}


def entry(c):
    if c.chg < .03 or not 4 <= c.i <= 30 or len(c.bars) < 5:
        return None
    b, k = c.bars[-1], c.bars[-2]
    old = c.bars[:-2]
    rng = k[2] - k[3]
    if rng <= 0 or k[2] <= max(q[2] for q in old) or k[2] < c.pc * 1.03:
        return None
    if k[5] < max(q[5] for q in old[1:]) or (k[2] - max(k[1], k[4])) < .5 * rng:
        return None
    return (-1, max(k[2], b[2]), None) if b[4] < k[3] else None

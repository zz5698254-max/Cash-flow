"""09:05 放空：昨天 12 點以後的量占全天三成以上，而且 12 點以後是漲的。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天午後才爆量拉上去（隔日沖）",
        "why": "隔日沖的人多半在昨天中午以後買、今天早上賣。午後的量占比大又把價格推高，表示今天早盤等著賣的人多。對照是隨便空 o_blind（A +0.35%），要明顯比它好",
        "from": "台股隔日沖的公開說法，新的資訊：昨天的量集中在什麼時候"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    V = sum(q[5] for q in c.y)
    L = [q for q in c.y if q[0] >= 36]
    return I.short(c, c.pc * I.CAP) if L and sum(q[5] for q in L) >= .3 * V > 0 and c.pc > L[0][1] * 1.01 else None

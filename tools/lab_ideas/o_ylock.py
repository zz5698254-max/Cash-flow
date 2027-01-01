"""09:05 放空：昨天收漲停。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天收漲停", "why": "隔日沖大戶開盤出貨", "from": "隔日沖"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if c.chg >= .095 else None

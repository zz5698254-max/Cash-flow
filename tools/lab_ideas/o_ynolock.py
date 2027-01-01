"""09:05 放空：昨天沒收漲停。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天沒收漲停", "why": "沒鎖漲停代表上面有賣壓，隔天再攻鎖住的機會也小", "from": "避開鎖漲停"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if c.chg < .093 else None

"""09:05 放空：連漲 4 天以上。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：連漲 4 天以上", "why": "連漲後短線過熱", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if all(x[3] > y[3] for x, y in zip(c.d[-4:], c.d[-5:-1])) else None

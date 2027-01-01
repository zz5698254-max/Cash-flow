"""09:05 放空：連三天漲，而且一天比一天漲得多（加速）。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：連三天漲、越漲越快",
        "why": "漲勢加速表示是靠新追進來的人撐，不是消息慢慢反映；追的人變少就撐不住。只看漲多少（o_run15）或連漲幾天（o_streak）分不出有沒有加速。對照是 o_streak（A +0.60%）和隨便空（+0.35%），要比 +0.60% 好",
        "from": "泡沫加速的公開研究（超指數成長），新的資訊：漲幅的變化"}


def entry(c):
    if c.i != 0 or not I.safe(c) or len(c.d) < 5:
        return None
    x = [z[3] for z in c.d[-4:]]
    a, b, e = (v / u - 1 for u, v in zip(x, x[1:]))
    return I.short(c, c.pc * I.CAP) if 0 < a < b < e else None

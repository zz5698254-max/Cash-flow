"""09:05 放空：昨天盤中碰過漲停，收盤離漲停 1.5% 以上。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天碰過漲停但沒守住",
        "why": "漲停價排隊買到的人當天就套牢，那個價位量又大，隔天早上一反彈就有人出。對照是昨天沒收漲停的 o_ynolock（A +0.33%）和收在下半部的 o_weakclose（+0.24%），要明顯比它們好",
        "from": "漲停板的公開說法（炸板）"}


def entry(c):
    if c.i != 0 or not I.safe(c) or len(c.d) < 2:
        return None
    up = c.d[-2][3] * 1.095
    return I.short(c, c.pc * I.CAP) if max(q[2] for q in c.y) >= up and c.pc < up * .985 else None

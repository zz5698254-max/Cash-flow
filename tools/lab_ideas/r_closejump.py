"""09:05 放空：昨天最後一盤（13:25～13:30）把收盤價拉高 0.7% 以上、沒收漲停。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天最後一盤拉高 ≥0.7%",
        "why": "r_closevol 想驗的事，但資料沒有最後一盤的量，改看它的漲幅（第 1 次修改）。最後一盤是被迫補空單或作價的買進，不是有人想抱，隔天應該吐回來。對照是昨天沒收漲停的 o_ynolock（A +0.33%），要明顯比它好",
        "from": "收盤集合競價買賣壓力隔天反轉的公開研究"}


def entry(c):
    if c.i != 0 or not I.safe(c) or c.chg >= .095:
        return None
    return I.short(c, c.pc * I.CAP) if c.pc / c.y[-1][4] - 1 >= .007 else None

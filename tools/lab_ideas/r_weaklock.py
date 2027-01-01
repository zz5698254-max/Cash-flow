"""09:05 放空：昨天收漲停，但整天鎖住的時間不到兩成（很晚才鎖、或一直打開）。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天漲停但鎖不牢（鎖住的 5 分 K 不到兩成）",
        "why": "鎖得久的漲停，排隊買不到的人隔天還會追；很晚才鎖或一直打開的，想買的昨天都買到了，隔天只剩要賣的。對照是不分鎖得牢不牢的 o_ylock（A +0.37%），要明顯比它好才算這個理由有用",
        "from": "漲停板的公開說法（爛板、尾盤板），和現行互補（開盤就做）"}


def entry(c):
    if c.i != 0 or not I.safe(c) or c.chg < .095:
        return None
    lock = sum(q[3] >= c.pc * .9995 for q in c.y) / len(c.y)
    return I.short(c, c.pc * I.CAP) if c.y[-1][4] >= c.pc * .9995 and lock < .2 else None

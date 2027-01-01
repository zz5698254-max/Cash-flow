"""09:05 放空：振幅≥6%、週轉≥20%、15 天漲≥35%、隔夜合計≥20%，中兩個以上。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：振幅≥6%、週轉≥20%、15 天漲≥35%、隔夜合計≥20%，中兩個以上", "why": "四個過熱指標互相印證，比單一個穩", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if sum((I.adr(c) >= .06, c.turn >= .20, c.pc / c.d[0][3] >= 1.35, sum(q[0] / z[3] - 1 for z, q in zip(c.d, c.d[1:])) >= .20)) >= 2 else None

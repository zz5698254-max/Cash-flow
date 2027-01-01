"""09:05 放空：昨天週轉率排名前 10。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天週轉率排名前 10", "why": "當天最熱門的股票注意力買盤最滿，接著退", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if c.rank <= 10 else None

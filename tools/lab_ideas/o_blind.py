"""09:05 放空：什麼都不看，停損放寬到平盤 +8.5%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：什麼都不看，停損放寬到平盤 +8.5%", "why": "這群股票開盤後平均往下；停損放今天高點七成被洗掉，放寬到鎖漲停以前就好", "from": "上一批學到的（停損太近）"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if True else None

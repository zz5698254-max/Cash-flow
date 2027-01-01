"""09:05 放空：昨天尾盤 30 分拉 ≥1.5%、一檔占比 ≤0.2%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天尾盤 30 分拉 ≥1.5%、一檔占比 ≤0.2%", "why": "尾盤急拉是回補不是真買盤；上次毛利 +0.62% 被成本吃掉，這次只做成本低的、停損放寬（第 1 次修改）", "from": "close_ramp 的修改"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if c.chg <= .093 and I.tickp(I.px(c)) <= .002 and c.pc / [q[4] for q in c.y if q[0] < 48][-1] - 1 >= .015 else None

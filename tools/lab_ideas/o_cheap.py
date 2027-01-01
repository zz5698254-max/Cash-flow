"""09:05 放空：一檔占比 ≤0.15%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：一檔占比 ≤0.15%", "why": "成本小；blind_cheap 在三段都正，換成早一點進、停損放寬", "from": "blind_cheap 學到的"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if I.tickp(I.px(c)) <= .0015 else None

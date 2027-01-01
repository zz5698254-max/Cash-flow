"""現行策略，停損放寬到平盤 +8.5%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "現行策略，停損放寬到平盤 +8.5%", "why": "掃描看到停損放近會被洗掉", "from": "現行策略的改良"}


def entry(c):
    if not c.base or c.i != c.base[0]:
        return None
    p = I.px(c)
    return (-1, c.pc * I.CAP, None) if p <= c.pc * I.NEAR else None

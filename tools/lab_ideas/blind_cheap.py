"""blind_short 只做一檔占股價 0.15% 以下的。"""
META = {"name": "一檔占股價 0.15% 以下的才空，09:30 放空", "why": "隨便空毛利 +0.42% 剛好被成本吃光，進出各滑半檔的成本就等於一檔；只做一檔占股價小的，成本直接少 0.1～0.3%。毛利如果不變，扣完就該是正的。idea_scan_study 對現行二攻已有同方向線索", "from": "上一輪的下一步（降低成本）"}


def entry(c):
    if c.chg < .03 or c.i != 5:
        return None
    px = c.bars[-1][4]
    t = .1 if px < 100 else .5 if px < 500 else 1 if px < 1000 else 5
    return (-1, max(q[2] for q in c.bars), None) if t / px <= .0015 else None

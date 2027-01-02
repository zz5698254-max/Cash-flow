"""做空：爆量衝過日 K 前高、30 分鐘內收回前高以下。"""
import lab_ind as I
import lab_sweep as W

I.need("d3a65e4e")
W.need("4878e3fa")
META = {"name": "做空：爆量衝過日 K 前高，30 分鐘內又掉回來", "why": "日 K 前高大家都看得到，空單停損和追價買單堆在上面；爆量衝過去代表那些單真的被吃掉，收不住就是買盤用完、追的人被套",
        "from": "第 21 輪看 A 時切出來的線索（爆量 555 筆 +0.42%，t 2.8）；使用者 2027-01-02 同意深入，只做這一個版本"}


def entry(c):
    if c.chg < .03 or I.px(c) < c.pc or not W.now(c, -1, "d", 1):
        return None
    w = c.bars[-7:]                                                             # 掃的那根＝最近 7 根裡最高的
    j = len(c.bars) - len(w) + max(range(len(w)), key=lambda k: w[k][2])
    a = (c.y + c.bars[:j])[-10:]
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if c.bars[j][5] >= 2 * I.mean(q[5] for q in a) else None

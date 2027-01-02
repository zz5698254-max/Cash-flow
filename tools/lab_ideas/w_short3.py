"""做空：掃停損三步上下顛倒（影片原版的鏡像）。"""
import lab_sweep as W

W.need("4878e3fa")
META = {"name": "做空：掃前高停損後三步確認（影片上下顛倒）", "why": "前高上面堆著空單停損和追價買單，衝過去掃完就沒人買；掉回前高下、實體跌破小低點、反彈不過，代表買盤用完、賣方接手", "from": "使用者傳來的抖音影片反過來做（使用者 2027-01-02「都測」）"}


def entry(c):
    p = c.bars[-1][4]
    if p < c.pc:
        return None
    e = W.now(c, -1, "s3", 3)
    if not e:
        return None
    t = e["target"]
    return -1, min(max(e["stop"], p * 1.005), c.pc * 1.085), t if t and t <= p * .995 else None

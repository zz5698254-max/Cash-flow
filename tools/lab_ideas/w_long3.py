"""做多：掃停損三步（影片原版）。"""
import lab_sweep as W

W.need("4878e3fa")
META = {"name": "做多：掃前低停損後三步確認（影片原版）", "why": "前低下面堆著停損賣單，大資金壓下去把它們掃出來承接；收回前低、實體突破小高點、回踩不破，代表賣壓用完、買方接手", "from": "使用者傳來的抖音影片：巴爷聊价值〈交易中的流动性策略〉2026-12-22"}


def entry(c):
    e = W.now(c, 1, "s3", 3)
    if not e:
        return None
    p = c.bars[-1][4]
    t = e["target"]
    return 1, max(min(e["stop"], p * .995), c.pc * .915), t if t and t >= p * 1.005 else None

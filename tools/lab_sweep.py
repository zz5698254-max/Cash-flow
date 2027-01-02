"""實驗室的「掃停損」三步（使用者 2027-01-02 傳來的影片：巴爷聊价值〈交易中的流动性策略〉）。想法檔共用，只吃 c，不讀檔。

做多照影片；做空＝價格上下顛倒（全部乘 −1）後跑同一套，所以兩邊規則一定一樣。以下用做多講：
  前低：kind "s3"／"s6"＝左右各 3／6 根都沒更低的 5 分 K 低點（昨天＋今天，還沒被跌破的）；"y"＝昨天最低；
    "d"＝日 K 的前低（前後一天都比它高、之後沒被跌破過，看前 15～20 天）；"q3"＝同 s3，但整套改用 15 分 K（從 09:00 起每三根合成一根，那根收完才算）
  掃：今天某根低點跌破前低。同一波又跌破更低的前低，就改看最低那個
  ① 收回：跌破後 6 根（30 分鐘）內收盤回到前低上面；超過就是真的跌破，不算
  ② 結構突破：收盤（實體）站上掃之前最近的小高點（左右各 2 根；沒有就用前 6 根最高）
  ③ 回踩：需求區＝突破前最後一根黑 K 的高低；價格拉回碰到需求區上緣，之後（含同一根）出現看漲吞沒，或紅 K 收過前一根高點
  掃損最低點再被跌破＝重新算一次掃（前低換成剛才那個低點）
  停損＝掃損最低點外一檔；目標＝上方最近、還沒被突破的前高（影片的「上方流動性」）

想法檔用法：import lab_sweep as W；W.need("<版本>")；W.now(c, side, kind, step) → 剛好在這根收完成立就回 {"ext","stop","target","level"}，不然 None
"""
from __future__ import annotations

import hashlib

RECLAIM, NEARH, LOOK = 6, 2, 6


def version() -> str:
    with open(__file__, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()[:8]


def need(v: str) -> None:
    if v != version():
        raise SystemExit(f"lab_sweep.py 改過了（現在 {version()}，想法檔要 {v}）")


def tick(p: float) -> float:
    return .01 if p < 10 else .05 if p < 50 else .1 if p < 100 else .5 if p < 500 else 1 if p < 1000 else 5


def flip(b: list, side: int) -> list:
    """[(開,高,低,收)]；做空時乘 −1，高低互換。"""
    return [(q[1], q[2], q[3], q[4]) if side > 0 else (-q[1], -q[3], -q[2], -q[4]) for q in b]


def pivot(B: list, j: int, k: int, hi: bool) -> bool:
    """第 j 根是不是左右各 k 根的高／低點（右邊 k 根都收完才叫得出來）。"""
    if j < k or j + k >= len(B):
        return False
    v = [B[m][1] if hi else -B[m][2] for m in range(j - k, j + k + 1)]
    return v[k] >= max(v) and v[k] > max(v[:k])


def events(B: list, n0: int, kind: str, lv: tuple = ((), ())) -> list:
    """B＝昨天＋今天的 (開,高,低,收)，n0＝今天第一根，lv＝開盤前就有的 (前低, 前高)，只有 "d" 用。回 [(第幾根, 步驟 1～3, {"ext","level","target"})]，每一步只用到那根為止。"""
    K = 6 if kind == "s6" else 3
    lows = [min(q[2] for q in B[:n0])] if kind == "y" else list(lv[0])         # 還沒被跌破的前低
    highs = list(lv[1])                                                          # 還沒被突破的前高（目標用）
    near: list = []                                                             # 小高點 (第幾根, 價)
    S, out = None, []
    for n in range(len(B)):
        o, h, lo, cl = B[n]
        if n >= n0:
            cut = [x for x in lows if lo < x]
            if cut or S and lo < S["ext"]:
                lv = min(cut) if cut else S["ext"] if S["step"] else S["level"]  # 收回之後又破底：前低換成剛才的低點
                near0 = [p for j, p in near if j < n]
                t0 = S["start"] if S and not S["step"] and not cut else n        # 同一個前低還沒收回又破底：30 分鐘照第一次跌破算
                S = {"level": lv, "ext": lo, "start": t0, "step": 0, "at": n, "touch": False, "zone": None, "H": near0[-1] if near0 else max(q[1] for q in B[max(0, n - LOOK):n])}
            if S and S["step"] == 0:
                if cl > S["level"]:
                    S["step"] = 1
                    out.append((n, 1, S))
                elif n - S["start"] >= RECLAIM:
                    S = None
            if S and S["step"] == 1 and cl > S["H"]:
                S["step"] = 2
                out.append((n, 2, S))
                j = next((j for j in range(n - 1, S["at"] - 1, -1) if B[j][3] < B[j][0]), S["at"])
                S["zone"], S["broke"] = (B[j][2], B[j][1]), n
            elif S and S["step"] == 2:
                S["touch"] = S["touch"] or lo <= S["zone"][1]
                p = B[n - 1]
                if S["touch"] and cl > o and (cl > p[1] or p[3] < p[0] and o <= p[3] and cl >= p[0]):
                    out.append((n, 3, S))
                    S = None
        if n >= n0 or kind not in "yd":                                         # 昨天的 K 棒不會「跌破」昨天才算出來的前低
            lows = [x for x in lows if lo >= x]
        highs = [x for x in highs if h <= x]
        if kind not in "yd" and pivot(B, n - K, K, False) and min(q[2] for q in B[n - K + 1:n + 1]) >= B[n - K][2]:
            lows.append(B[n - K][2])
        if pivot(B, n - K, K, True):
            highs.append(B[n - K][1])
        if pivot(B, n - NEARH, NEARH, True):
            near.append((n - NEARH, B[n - NEARH][1]))
        if out and out[-1][0] == n:                                             # 這根有成立的，把當下的目標和停損記下來（S 之後還會變）
            T = min((x for x in highs if x > cl), default=None)
            out = [(a, b, {"ext": e["ext"], "level": e["level"], "target": T} if a == n else e) for a, b, e in out]
    return out


def daily(d: list, side: int) -> tuple:
    """日 K（(開,高,低,收,量)，最後一根＝昨天）→ 還沒被破的 (前低, 前高)，已照方向顛倒。"""
    D = [(q[2], q[1]) if side > 0 else (-q[1], -q[2]) for q in d]                 # (低, 高)
    lo = [D[j][0] for j in range(1, len(D) - 1) if D[j][0] < D[j - 1][0] and D[j][0] < min(q[0] for q in D[j + 1:])]
    hi = [D[j][1] for j in range(1, len(D) - 1) if D[j][1] > D[j - 1][1] and D[j][1] > max(q[1] for q in D[j + 1:])]
    return lo, hi


def quarter(b: list) -> list:
    """5 分 K [(i,開,高,低,收,量)] → 15 分 K（i＝那一組最後一根 5 分 K 的編號）"""
    g: dict = {}
    for q in b:
        g.setdefault(q[0] // 3, []).append(q)
    return [(k * 3 + 2, x[0][1], max(q[2] for q in x), min(q[3] for q in x), x[-1][4], sum(q[5] for q in x)) for k, x in sorted(g.items())]


def day(y: list, bars: list, d: list, side: int, kind: str) -> list:
    """一個股票日 → [(5 分 K 編號, 步驟, {"ext","level","target","stop"})]，價格已換回來。"""
    if kind == "q3":
        last = bars[-1][0]
        y, bars = quarter(y), [q for q in quarter(bars) if q[0] <= last]           # 最後一組還沒收完不算
    have = [q[0] for q in bars]
    E = events(flip(y, side) + flip(bars, side), len(y), kind, daily(d, side) if kind == "d" else ((), ()))
    return [(have[n - len(y)], s, back(e, side)) for n, s, e in E]


def now(c, side: int, kind: str, step: int) -> dict | None:
    """這根收完剛好走完第 step 步 → {"ext","level","target","stop"}（換回原本的價格）；同一天可以有好幾次。"""
    q = c.bars[-1]
    if step == 3 and side * (q[4] - q[1]) <= 0:                                 # 第 3 步一定是順方向的 K，先擋掉省時間
        return None
    return next((e for i, s, e in day(c.y, c.bars, c.d, side, kind) if i == c.i and s == step), None)


def back(e: dict, side: int) -> dict:
    f = {k: None if v is None else v * side for k, v in e.items()}
    f["stop"] = f["ext"] - side * tick(f["ext"])
    return f

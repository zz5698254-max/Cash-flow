"""使用者畫的等差線：單一條線的互動當進出依據。盤中看盤（live_server.py）和回測（line_touch_study.py）共用同一套。

規則（寫死在 validation/2026-12-23_單線互動_進出場.md，觀察中，不是正式訊號）：只做空、11:00 前第一筆；
  互動  從下面碰到線開始，漲到上一條線或跌到下一條線結束；中間站上又收回算同一次。
  進場  二攻不過：收回線下 → 又碰到線、沒過前高 → 再收回線下，下一根開盤空。
  停損  互動高點＋3 檔。  停利  進場價下面第 1、2 條線各出一半，剩下的 13:20 那根收盤出。
線的檔案 data/user_lines.txt：一行「代號 低 高 切幾格 哪天畫的」，在每日畫線頁按「複製給看盤」、到看盤頁貼上。
"""
from __future__ import annotations

import datetime as dt
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import zone_tool_mobile as M  # noqa: E402

END, STOP_TICKS, EXIT_BAR = 120, 3, 260


def minute(b) -> float:
    return (b.ts + 8 * 3600) % 86400 / 60 - 540


def near(a: float, h: float, px: float, side: int) -> float:
    """空單：px 上方最近的線；多單：下方最近的線（剛好在線上算下一條）。"""
    n = (px - a) / h
    return a + h * (math.floor(n + 1e-9) + 1 if side < 0 else math.ceil(n - 1e-9) - 1)


def scan(bars: list, pc: float, a: float, h: float, side: int, second: bool, end: int = END) -> dict:
    """{sig: (線, 訊號那根 index, 互動過程最極端的價) 或 None, x: 正在互動的線, ext, first: 第一次收回那根}。"""
    s = -side                                                                    # 空單 s=1：往上是「攻」
    x = ext = first = None
    again = False
    for i, b in enumerate(bars):
        if minute(b) >= end:
            break
        ref = bars[i - 1].close if i else pc
        far, near_ = (b.high, b.low) if side < 0 else (b.low, b.high)
        if x is not None and ((far - (x + s * h)) * s >= 0 or (near_ - (x - s * h)) * s <= 0):
            x = None                                                             # 到了上一條或下一條線，這條結束
        if x is None:
            y = near(a, h, ref, side)
            if (far - y) * s < 0:
                continue
            while (far - (y + s * h)) * s >= 0:                                  # 一根穿過好幾條：看最後碰到的那條
                y += s * h
            x, ext, first, again = y, far, None, False
        else:
            if first is not None and (far - x) * s >= 0:
                again = (far - ext) * s <= 0                                     # 沒過前高才算二攻不過
            ext = max(ext, far) if side < 0 else min(ext, far)
        if (b.close - x) * s < 0:
            if not second or (first is not None and again):
                return {"sig": (x, i, ext), "x": x, "ext": ext, "first": first}
            first, again = i if first is None else first, False
    return {"sig": None, "x": x, "ext": ext, "first": first}


def run(bars: list, i0: int, side: int, stop: float, tgs: list) -> tuple[list, list, str, int]:
    """分批出場。tgs 每個一批（None＝抱到最後）→（已出的價, 還沒出的, stop／target／time, 哪一根）。同一根先算停損；跳空照開盤價。"""
    left, got = list(tgs), []
    for j in range(i0, len(bars)):
        b = bars[j]
        if j > i0 and (b.open - stop) * side <= 0:
            return got + [b.open] * len(left), [], "stop", j
        if ((b.low if side > 0 else b.high) - stop) * side <= 0:
            return got + [stop] * len(left), [], "stop", j
        fav = b.high if side > 0 else b.low
        for t in [t for t in left if t is not None and (fav - t) * side >= 0]:
            got.append(b.open if j > i0 and (b.open - t) * side > 0 else t)
            left.remove(t)
        if not left:
            return got, [], "target", j
    return got, left, "time", len(bars) - 1


def edge(x: float, side: int, n: int) -> float:
    """互動高點往外 n 檔（空單往上、多單往下）。"""
    if side < 0:
        x = M.ceil_tick(x)
        for _ in range(n):
            x = round(x + M.tick(x), 6)
        return x
    for _ in range(n):
        x = round(x - M.tick(x - 1e-6), 6)
    return x


def show(x: float) -> str:
    """線的價位取最近的合法檔位（級距除不盡時）。"""
    t = M.tick(x)
    return M.fp(round(round(x / t) * t, 4))


def evaluate(bars: list, closed: list, pc: float, a: float, h: float, now_min: int, net) -> dict:
    """今天的 5 分 K → 狀態（欄位同 live_server.evaluate）。bars 含還沒收完的最後一根，closed 只有收完的；net(進, 出)＝淨報酬。"""
    out = {"kind": "wait", "text": "", "lines": [], "marks": [], "entry": None, "stop": None, "exit": None, "pnl": None}
    ln = lambda y, t, k: out["lines"].append({"y": round(y, 4), "label": t, "kind": k})      # noqa: E731
    r = scan(closed, pc, a, h, -1, True)
    if not r["sig"]:
        if now_min >= END:
            out.update(kind="late", text="11:00 以後不再找新訊號")
        elif r["x"] is None:
            ref = closed[-1].close if closed else pc
            up = near(a, h, ref, -1)
            out["text"] = f"還沒碰線。上面 {show(up)}，下面 {show(near(a, h, ref, 1))}"
        elif r["first"] is None:
            out["text"] = f"正在和 {show(r['x'])} 互動（高點 {show(r['ext'])}），還沒收回線下"
        else:
            st = edge(r["ext"], -1, STOP_TICKS)
            out.update(kind="pend", x=r["x"], text=f"{closed[r['first']].time():%H:%M} 第一次收回 {show(r['x'])} 以下。等二攻：再碰到 {show(r['x'])}、不超過 {show(r['ext'])}，"
                       f"5 分 K 又收回線下 → 空。停損（目前）{show(st)}")
            out["marks"].append({"ts": closed[r["first"]].ts, "label": "預備"})
            ln(r["ext"], f"互動高點 {show(r['ext'])}", "pend")
        return out
    x, i, ext = r["sig"]
    st = edge(ext, -1, STOP_TICKS)
    out.update(stop=st, marks=[{"ts": closed[i].ts, "label": "訊號"}])
    head = f"{closed[i].time():%H:%M} 那根收 {show(closed[i].close)}，二攻不過 {show(x)}（互動高點 {show(ext)}）"
    ln(st, f"停損 {show(st)}", "stop")
    if i + 1 >= len(bars):
        out.update(kind="signal", text=f"★ {head} → 下一根開盤空，停損 {show(st)}，下面兩條線各出一半")
        return out
    eb = bars[i + 1]
    px = eb.open
    if px >= st:
        out.update(kind="skip", text=f"{head}；下一根開盤 {show(px)} 已經在停損 {show(st)} 以上，不進")
        return out
    t1 = near(a, h, px, 1)
    tg = [t1, t1 - h]
    day = [b for b in bars if minute(b) <= EXIT_BAR]
    got, left, why, j = run(day, i + 1, -1, st, tg)
    if left and any(minute(b) >= EXIT_BAR for b in closed):
        got, left = got + [day[-1].close] * len(left), []
    out.update(entry=px)
    out["marks"].append({"ts": eb.ts, "label": "空"})
    ln(px, f"進場 {show(px)}", "entry")
    for n, t in enumerate(tg):
        ln(t, f"第 {n + 1} 批停利 {show(t)}", "support")
    pnl = net(px, sum(got + [bars[-1].close] * len(left)) / 2)
    out["pnl"] = pnl
    if left:
        out.update(kind="hold", text=f"{head}；{eb.time():%H:%M} 開盤空 {show(px)}，" + (f"第 1 批已在 {show(got[0])} 出，剩一半，" if got else "")
                   + f"現在 {show(bars[-1].close)}，淨 {pnl:+.2%}。停損 {show(st)}，停利 {'、'.join(show(t) for t in left)}，沒到就 13:20 出")
    else:
        out.update(kind="stop" if why == "stop" else "done", exit=sum(got) / 2, text=f"{head}；{eb.time():%H:%M} 開盤空 {show(px)}，兩批出在 {show(got[0])}、{show(got[1])}"
                   + {"stop": "（碰停損）", "target": "（停利）", "time": "（13:20）"}[why] + f"，淨 {pnl:+.2%}（成本 0.435%）")
        out["marks"].append({"ts": day[j].ts, "label": "停" if why == "stop" else "出"})
    return out


# ---------- 線的檔案 ----------
ROW = re.compile(r"^([0-9]{4,6}[A-Z]?)\s+([\d.]+)\s+([\d.]+)\s+(\d{1,2})\s+(\d{4}-\d\d-\d\d)$")


def parse(text: str) -> tuple[dict, list]:
    """→（{代號: {a, b, k, day}}, 看不懂的行）；# 開頭是註解。"""
    out, bad = {}, []
    for s in text.splitlines():
        s = s.strip()
        if not s or s.startswith("#"):
            continue
        m = ROW.match(s.upper())
        try:
            a, b, k, day = float(m[2]), float(m[3]), int(m[4]), dt.date.fromisoformat(m[5]).isoformat()
            if not (0 < a < b < 1e5 and 1 <= k <= 12):
                raise ValueError
        except (TypeError, ValueError):
            bad.append(s)
            continue
        if m[1] not in out or out[m[1]]["day"] <= day:
            out[m[1]] = {"a": a, "b": b, "k": k, "day": day}
    return out, bad


def load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return parse(f.read())[0]
    except OSError:
        return {}


def save(path: str, new: dict) -> int:
    """併進檔案：同一檔比較新（或同一天）的蓋掉舊的。回傳檔案裡總共幾檔。"""
    old = load(path)
    for c, r in new.items():
        if c not in old or old[c]["day"] <= r["day"]:
            old[c] = r
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write("# 代號 低 高 切幾格 哪天畫的\n" + "".join(f"{c} {r['a']:g} {r['b']:g} {r['k']} {r['day']}\n" for c, r in sorted(old.items())))
    os.replace(path + ".tmp", path)
    return len(old)


def codes(path: str) -> list:
    """一行一檔的代號檔（自選）。"""
    try:
        with open(path, encoding="utf-8") as f:
            return [s.split("#")[0].strip().upper() for s in f if s.split("#")[0].strip()]
    except OSError:
        return []

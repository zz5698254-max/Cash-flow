"""盤中即時看盤（使用者 12/20 選的方案 A）：電腦跑這支，手機瀏覽器看 5 分 K＋區間＋二攻訊號。

只用 Python 標準函式庫；區間畫法、二攻規則、抓資料全部沿用 tools/zone_tool_mobile.py（和回測、手機盯盤同一套）。
  名單：預設讀 validation/page/playbook_data.json（每天晚上更新的反壓空名單，先 git pull）；也可以在指令後面直接給代號，
        或在網頁上「加一檔」。檔案更新（盤中 git pull）會自動重讀。
        自動同步（12/29 使用者問「看盤頁怎麼沒同步更新」）：盤外（08:55～13:35 以外）每 10 分鐘自己 git pull --ff-only 一次
        （--no-pull 關掉；拉不下來會在事件列說一次）；收盤後拉到明天的名單，就直接切到明天（區間算到今天收盤、
        「昨天」那段畫今天的 5 分 K），不用等隔天 08:00。程式本身有更新的話，要重開「重啟盤中看盤」才生效。
  區間：開盤前的資料算（20 天 15 分 K 密集區＋250 天 60 分 K 長期區，不重疊才加）；8:00 以後換成今天的區間。
  報價：Yahoo 奇摩的圖表 JSON（和報價頁同一份 1 分 K，實測晚約 12 秒；一次抓全部，10 檔約 15 KB）合成 5 分 K，盤中每 5 秒一輪；
        抓不到才用報價頁、再退回 Yahoo 國際版（晚約 20 分鐘，網頁會標紅）。
  訊號：只用收完的 5 分 K。第一次收回下緣以下＝預備；二攻不過（RH／RN）＝進場（下一根開盤空），停損＝碰進以來最高
        （至少上緣）＋1 檔，盤中碰到就出，沒停損就 13:20 那根收盤出場；11:00 以後不再找新訊號（§7.13）。
        進場後列出下個、下下個支撐區當參考（§7.23：停利規則目前都輸給抱到 13:20，只是參考）。
  40 均位置：每個二攻訊號標「40 均上面／附近／下面一段」；做在收盤所在或昨收上方的區間、卻已掉到下面一段的，加註「建議不做」。
        做在昨收下方區間的不加註（分不出好壞，只標歷史平均）。使用者 12/28 同意；只標示，訊號照樣出。
        算法同 review_batch3.dist：訊號那根收盤離 5 分 K 40 均（跨日）多遠 ÷ 前 20 天平均日振幅；驗證見 validation/2026-12-26。
  平盤下禁空（使用者 12/29）：限空令期間平盤（昨收）以下不能空，進場價在平盤以下的訊號（區間二攻、我的線都一樣）和只可能在平盤下
        成立的預備都不顯示、不提醒；過濾掉的那檔當天不再找（後來又在平盤上出的 162 筆只有 +0.08%，short_ban_study.py）。
        今天有沒有禁空看證交所每天的名單（zone_tool_mobile.par_ban），解除後自動恢復；查不到先當作禁空中。
        平盤以上 10% 內沒有區間的，今天不會有空得到的二攻訊號，頁面自動放進「隱藏」（no_room，使用者 2027-01-01）；自己加的不藏。
  我的線：使用者在每日畫線頁畫的等差線（data/user_lines.txt），另外出一組平行訊號（規則在 line_signal.py，觀察中），
        不影響區間二攻的訊號；只有股票本來就在看盤上才畫。有畫線但沒通過選股條件的不再自動加進來（使用者 12/28），
        想看就在網頁上「加一檔」；線都留著，股票上名單就會畫出來。
  網頁：http://<電腦的 IP>:8765/<通行碼>/ ；通行碼第一次執行時隨機產生，存在 data/live_token.txt（不進版控），
        網址加入手機書籤就好。沒有通行碼的請求一律 404。

怎麼跑（Windows，在 Cash-flow 資料夾）：
  git pull
  python tools\\live_server.py                 # 用今天的名單
  python tools\\live_server.py 3147 2464       # 只看這幾檔（加在名單後面用 --add）
第一次執行 Windows 防火牆會問要不要允許，勾「私人網路」按允許。
手機連線：
  在家（同一個 Wi-Fi）：手機瀏覽器打開程式印出的「區網」網址。
  在外面：電腦和手機都裝 Tailscale（免費）、登入同一個帳號，打開程式印出的 100.x.x.x 網址（只有你的裝置連得到）。
盤中電腦不能睡眠（設定 → 系統 → 電源 → 螢幕和睡眠：接上電源時「永不」）。
僅供研究討論，不構成投資建議。
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import line_signal as K  # noqa: E402
import zone_tool_mobile as M  # noqa: E402

ROOT = os.path.dirname(HERE)
LIST_FILE = os.path.join(ROOT, "validation", "page", "playbook_data.json")
TOKEN_FILE = os.path.join(ROOT, "data", "live_token.txt")
THEME_FILE = os.path.join(ROOT, "data", "themes.txt")          # 使用者自己的族群（手機上設，也可以直接改檔）
LINE_FILE = os.path.join(ROOT, "data", "user_lines.txt")       # 使用者畫的等差線（看盤頁貼上；不進 git）
GROUP_CACHE = os.path.join(ROOT, "data", "live_groups.json")   # 奇摩的產業／概念股（快取，不進 git）
PAGE_FILE = os.path.join(HERE, "live_page.html")
TZ = M.TZ
MIN_UP, LIMIT_UP, MIN_PRICE = 0.03, 0.095, 50
CLOSE_HIGH = 0.95   # 收最高：昨收在昨天高低的前 5%（和 nightly.py 同一個門檻）
FEE, TAX = 0.001425, 0.0015          # 手續費（不打折）、當沖稅；和回測一樣
EXIT_BAR = 260                       # 13:20 那根（開盤後第 260 分鐘）收盤出場


def net_short(entry: float, exit_: float) -> float:
    """空單淨報酬（同 zone_playbook.net_ret：手續費兩邊、當沖稅收賣出＝進場那邊）。"""
    return (entry - exit_ - FEE * (entry + exit_) - TAX * entry) / entry


def supports(zones: list, px: float) -> list[tuple[float, float]]:
    """進場價下面的支撐區（整個區在進場價以下），由近到遠。同 sj_backtest.supports。"""
    return sorted(((z[0], z[1]) for z in zones if z[1] < px), key=lambda z: -z[1])


def closed_bars(bars: list, t_data: float) -> list:
    """收完的 K 棒：開始時間在 5 分鐘整點上，而且開始時間＋5 分鐘 ≤ 資料的最新成交時間（同手機盯盤）。"""
    return [b for b in bars if b.ts % 300 == 0 and b.ts + 300 <= t_data + 5]


def _ln(y: float, label: str, kind: str) -> dict:
    return {"y": round(y, 4), "label": label, "kind": kind}


BONUS_TURNS = 21   # 加分標記：區間轉折 ≥21（validation/2026-12-21_密集區轉折門檻.md；只標出來，不改訊號規則）


def bonus(zs: list, lo: float, hi: float) -> str:
    """這個區間的轉折數 ≥ BONUS_TURNS 就回傳加分字樣（20 天、長期同一個門檻）。"""
    n = next((z[2] for z in zs if abs(z[0] - lo) < 1e-9 and abs(z[1] - hi) < 1e-9), 0)
    if n < M.MIN_COUNT:
        return f"【這區是鎖漲停的價位，實際只有 {n} 個轉折】"
    return f"【加分：轉折 {n} ≥{BONUS_TURNS}】" if n >= BONUS_TURNS else ""


# 40 均位置：門檻和 review_batch3.CUT 一樣（要一起改）；歷史平均＝2020-04～2026-12 前兩批沒抽到的 4,801 筆，2 折、沒算滑價
# 分成做在哪個區間（zone_near_study.py）：上＝收盤所在或昨收上方，下＝整個區間在昨收下方（只有 16 筆還在 40 均上面，不列平均）
MA_CUT = (-.30, .10)
MA_POS = ("40 均下面一段", "40 均附近", "40 均上面")
MA_AVG = {False: (-.0021, .0020, .0062), True: (.0026, .0027, None)}             # 做在下方區間？→ 三個位置的平均；上方區間的下面一段不含昨天漲停
OVER_ADV = "停損在漲停之上，建議不做"                                               # 停損價超過今天漲停：鎖住就買不回來（review_batch3_study／review_batch4_study；使用者 12/28）
OVER_NOTE = "漲停鎖住就買不回來：過去 34 筆有 16 筆收在漲停"
MA_LIM_LOW = .0048                   # 上方區間、昨天漲停又掉到下面一段（81 筆）：沒有別組那麼差


def ma_base(b5: list, prev: list, day: dt.date) -> dict | None:
    """看盤日之前的 45 根 5 分 K 收盤（13:25 以前）、前 20 天平均日振幅（高減低 ÷ 收）。"""
    pre = [b.close for b in b5 if b.time().date() < day and 0 <= M.minute_of(b) < 265][-45:]
    ds = [b for b in prev if b.volume > 0][-20:]                                 # 沒有量的是休市日的假 K 棒
    rng = sum((b.high - b.low) / b.close for b in ds) / len(ds) if ds else 0
    return {"pre": pre, "rng": rng} if len(pre) >= 40 and rng > 0 else None


def ma_prior(b5: list, days: list, before: dt.date, n: int = 39) -> list:
    """before 那天之前的 n 根 5 分 K 收盤，畫均線用：這樣 before 的第一根就有完整的 40 均。
    Yahoo 的歷史 5 分 K 沒有收盤那根（13:25～13:30），用日 K 收盤補（和永豐 602 個股票日對過，全部相同），才會和券商軟體一致。"""
    cl = {b.time().date(): b.close for b in days}
    by: dict[dt.date, list] = {}
    for b in b5:
        d = b.time().date()
        if d < before and 0 <= M.minute_of(b) < 265:
            by.setdefault(d, []).append(b.close)
    out = [c for d in sorted(by) for c in by[d] + ([cl[d]] if d in cl else [])]
    return [round(c, 2) for c in out[-n:]]


def ma_place(ma: dict | None, closes: list, chg_prev: float, low: bool = False) -> dict | None:
    """closes：今天收完的 5 分 K 收盤，到訊號那根為止；low：訊號用的區間整個在昨收下方。k：0 下面一段／1 附近／2 上面；資料不夠回 None。"""
    c = (ma["pre"] + closes)[-40:] if ma else []
    if len(c) < 40 or not closes:
        return None
    d = (closes[-1] / (sum(c) / 40) - 1) / ma["rng"]
    k = 0 if d <= MA_CUT[0] else 1 if d <= MA_CUT[1] else 2
    avg = MA_AVG[low][k]
    out = {"k": k, "d": round(d, 3), "label": MA_POS[k] + ("・下方區間" if low else ""), "adv": "",
           "note": f"歷史平均每筆 {avg:+.2%}（2 折，沒算滑價）" if avg is not None else "很少見（16 筆），沒有可靠的平均"}
    if chg_prev < MIN_UP:
        out["note"] = "昨天漲不到 3%，這個位置沒驗過"
    elif low:
        out["note"] += "；下方區間看 40 均分不出好壞" + ("，扣滑價後所剩不多" if avg is not None else "")
    elif k == 0:
        out["adv"] = "建議不做"
        if chg_prev >= LIMIT_UP:
            out["note"] = f"昨天漲停的例外：歷史平均 {MA_LIM_LOW:+.2%}，沒有別組那麼差，自己判斷"
    return out


def pos_text(st: dict) -> str:
    p = st.get("pos")
    return f"〔{p['label']}{'，' + p['adv'] if p['adv'] else ''}〕" if p else ""


def par_cut(bars: list, ts: int, pc: float) -> dict | None:
    """禁空期間：ts 那根出訊號，進場價（下一根開盤；還沒開就用訊號那根收盤）在平盤以下 → 換成「已過濾」的狀態；空得到回 None。"""
    i = next(k for k, b in enumerate(bars) if b.ts == ts)
    px = bars[i + 1].open if i + 1 < len(bars) else bars[i].close
    if px >= pc - 1e-9:
        return None
    return {"kind": "ban", "text": f"{bars[i].time():%H:%M} 出過訊號，但價位 {M.fp(px)} 在平盤 {M.fp(pc)} 以下，禁空期間不能空。這檔今天不再找",
            "lines": [], "marks": [], "entry": None, "stop": None, "exit": None, "pnl": None, "pos": None}


def no_room(zones: list, pc: float, ban: bool) -> bool:
    """禁空期間、平盤以上 10% 內沒有區間（區間本來就只畫昨收 ±10%；下緣在平盤以下的要收破平盤才成立，也算沒有）→ 頁面自動隱藏。"""
    return ban and not any(M.par_room(z[0], pc) for z in zones)


def par_lines(ls: dict, bars: list, pc: float) -> dict:
    """「我的線」的狀態套上平盤下禁空：訊號看進場價，預備看那條線（要收在線下才成立，線在平盤以下的一定空不到）。"""
    ts = next((m["ts"] for m in ls["marks"] if m["label"] == "訊號"), None)
    if ts is not None:
        return par_cut(bars, ts, pc) or ls
    if ls["kind"] == "pend" and not M.par_room(ls["x"], pc):
        return dict(ls, kind="wait", text="正在互動的線在平盤以下，禁空期間不能空", lines=[], marks=[])
    return ls


def evaluate(bars: list, t_data: float, pc: float, zones: list, now_min: int, ma: dict | None = None, chg_prev: float = 0.0, ban: bool = False) -> dict:
    """今天的 5 分 K（bars，含還沒收完的最後一根）→ 狀態。
    kind：wait 等待／pend 預備／signal 訊號剛成立（下一根開盤空）／skip 下一根開盤已經過停損，不進／
          hold 持有中／stop 停損出場／done 13:20 出場／late 11:00 以後沒訊號／ban 訊號在平盤以下、禁空期間過濾掉（ban＝這檔今天平盤下不能空）。
    zones：(下緣, 上緣, 轉折數[, 來源])。回傳 {kind, text, lines, marks, entry, stop, exit, pnl, pos}；pos＝訊號那根的 40 均位置，只標示。"""
    fp = M.fp
    zs = [(z[0], z[1], z[2]) for z in zones]
    closed = closed_bars(bars, t_data)
    hit, pend = M.second_signal(closed, pc, zs, M.SECOND_LAST)
    out = {"kind": "wait", "text": "", "lines": [], "marks": [], "entry": None, "stop": None, "exit": None, "pnl": None, "pos": None}
    if hit:
        i, stop, (lo, hi), kind = hit
        sig = closed[i]
        cut = par_cut(bars, sig.ts, pc) if ban else None
        if cut:
            return cut
        out.update(stop=stop, marks=[{"ts": sig.ts, "label": "訊號"}], pos=ma_place(ma, [b.close for b in closed[:i + 1]], chg_prev, hi < pc))
        if out["pos"] and stop > pc * 1.1 + 1e-9:                                # 只加註，訊號照出
            out["pos"].update(adv=OVER_ADV, note=OVER_NOTE)
        out["lines"].append(_ln(stop, f"停損 {fp(stop)}", "stop"))
        zr = M.round_zone(lo, hi)
        head = f"{sig.time():%H:%M} 那根收 {fp(sig.close)}，{kind}（區間 {fp(zr[0])}～{fp(zr[1])}）{bonus(zs, lo, hi)}"
        if i + 1 >= len(bars):
            out.update(kind="signal", text=f"★ {head} → 下一根開盤空，停損 {fp(stop)}，抱到 13:20")
            return out
        eb = bars[i + 1]
        entry = eb.open
        if entry >= stop:
            out.update(kind="skip", text=f"{head}；下一根開盤 {fp(entry)} 已經在停損 {fp(stop)} 以上，回測照規則不進")
            return out
        out.update(entry=entry)
        out["marks"].append({"ts": eb.ts, "label": "空"})
        out["lines"].append(_ln(entry, f"進場 {fp(entry)}", "entry"))
        for k, (a, b) in enumerate(supports(zs, entry)[:2]):
            ar, br = M.round_zone(a, b)
            out["lines"].append(_ln(b, f"{'下個' if k == 0 else '下下個'}支撐 {fp(ar)}～{fp(br)}", "support"))
        ex = None
        for j, b in enumerate(bars[i + 1:], i + 1):
            if j > i + 1 and b.open >= stop:
                ex = (b.open, b, "stop")
            elif b.high >= stop:
                ex = (stop, b, "stop")
            elif M.minute_of(b) >= EXIT_BAR and b in closed:
                ex = (b.close, b, "done")
            if ex:
                break
        last = bars[-1].close
        if ex:
            px, b, why = ex
            r = net_short(entry, px)
            out.update(kind=why, exit=px, pnl=r)
            out["marks"].append({"ts": b.ts, "label": "停" if why == "stop" else "出"})
            out["text"] = (f"{head}；{eb.time():%H:%M} 開盤空 {fp(entry)}，"
                           + (f"{b.time():%H:%M} 碰停損 {fp(px)} 出場" if why == "stop" else f"13:20 那根收盤 {fp(px)} 出場")
                           + f"，淨 {r:+.2%}（成本 0.435%）")
        else:
            r = net_short(entry, last)
            out.update(kind="hold", pnl=r)
            out["text"] = (f"{head}；{eb.time():%H:%M} 開盤空 {fp(entry)}，現在 {fp(last)}，"
                           f"未實現淨 {r:+.2%}。停損 {fp(stop)}（盤中碰到就出），沒停損就抱到 13:20 那根收盤")
        return out
    if ban:                                                                      # 要收在下緣以下才會出訊號：下緣在平盤（含）以下的空不到
        pend, zs = [p for p in pend if M.par_room(p["lo"], pc)], [z for z in zs if M.par_room(z[0], pc)]
    if pend:
        msgs = []
        for p in pend:
            lo, hi, h1, low1 = p["lo"], p["hi"], p["h1"], p["low1"]
            w = hi - lo
            ref_s = max(p["ext"], hi)
            stp = M.ceil_tick(ref_s + M.tick(ref_s) * 0.5)
            out["marks"].append({"ts": closed[p["i1"]].ts, "label": "預備"})
            out["lines"] += [_ln(h1, f"一攻高 {fp(h1)}", "pend"), _ln(low1, f"第一次收破那根低 {fp(low1)}", "pend"),
                             _ln(stp, f"停損（目前）{fp(stp)}", "stop")]
            msgs.append(bonus(zs, lo, hi) + f"◎ 預備：{closed[p['i1']].time():%H:%M} 那根第一次收回區間下緣（區間 {fp(M.ceil_tick(lo))}～"
                        f"{fp(M.below_tick(hi))}，一攻高 {fp(h1)}）。盯二攻：① 反彈碰到 {fp(M.ceil_tick(lo))} 以上、最高不超過 "
                        f"{fp(h1)}，5 分 K 再收在 {fp(M.below_tick(lo))} 以下 → 進；② 反彈到 {fp(M.ceil_tick(lo - 0.5 * w))}～"
                        f"{fp(M.below_tick(lo))}（沒碰到 {fp(M.ceil_tick(lo))}），5 分 K 收在 {fp(M.below_tick(low1))} 以下 → 進。"
                        f"盤中超過 {fp(h1)}（只取消 ①）或 5 分 K 收在 {fp(M.ceil_tick(hi))} 以上＝取消。停損（目前）{fp(stp)}")
        if now_min < M.SECOND_LAST:
            out.update(kind="pend", text="\n".join(msgs))
            return out
    if now_min >= M.SECOND_LAST:
        out.update(kind="late", text="11:00 以後不再找新訊號（回測只做到 11:00）")
        return out
    above = [z for z in sorted(zs) if z[1] > (closed[-1].close if closed else pc)][:2]
    if ban and not zs:
        out["text"] = "平盤下禁空中，這檔平盤以上沒有區間：今天不會有空得到的訊號"
        return out
    out["text"] = "等待：還沒碰進區間又收回下緣。" + (
        "上方的區 " + "、".join(f"{fp(M.round_zone(a, b)[0])}～{fp(M.round_zone(a, b)[1])}" for a, b, _ in above) if above else "")
    return out


def bar_rows(bars: list, t_data: float) -> list:
    done = {b.ts for b in closed_bars(bars, t_data)}
    return [[b.ts, b.open, b.high, b.low, b.close, round(b.volume / 1000), 1 if b.ts in done else 0] for b in bars]


def history(b5: list, d1: list, day: dt.date) -> dict:
    """看盤頁 15 分 K、日 K 的歷史（看盤日之前；當天的由網頁用 5 分 K 自己合成）。只拿來看圖，不進訊號。
    [時間, 開, 高, 低, 收, 張]；日 K 去掉沒有成交量的日子（休市日的假 K 棒）。"""
    row = lambda b: [b.ts, round(b.open, 2), round(b.high, 2), round(b.low, 2), round(b.close, 2), round(b.volume / 1000)]
    m15 = [b for d in M.by_day([b for b in b5 if b.time().date() < day and 0 <= M.minute_of(b) < 270])
           for b in M.resample_day(d, 15)]
    return {"session": day.isoformat(), "m15": [row(b) for b in m15],
            "d1": [row(b) for b in d1 if b.time().date() < day and b.volume > 0]}


def load_list(path: str = LIST_FILE) -> tuple[list[dict], dict]:
    """每晚的名單：[{code, name, lim, hc, pin, miss}]、meta。"""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return [], {}
    rows = [{"code": r["ysym"], "name": r.get("name") or "", "lim": bool(r.get("lim")), "hc": bool(r.get("hc")),
             "pin": bool(r.get("pin")), "miss": r.get("miss") or []} for r in d.get("watch", [])]
    return rows, d.get("meta", {})


# ---------- 族群：奇摩產業類別＋概念股（自動）、使用者族群（data/themes.txt） ----------
def parse_groups(html: str) -> dict:
    """奇摩基本資料頁 → {"ind": 產業類別, "con": [概念股…]}（概念股是奇摩的分類，偏舊，只當參考）。"""
    m = re.search(r'"sectorName":"([^"]*)"', html)
    con: list[str] = []
    for blk in re.findall(r'"stockList":\[(.*?)\]', html):
        for c, lab in re.findall(r'"categoryName":"([^"]*)".*?"categoryLabel":"([^"]*)"', blk):
            if lab == "概念股" and c not in con:
                con.append(c)
    ind = m.group(1) if m else None
    if ind and ind.startswith("櫃"):            # 上櫃的產業名前面多一個「櫃」
        ind = ind[1:]
    return {"ind": ind, "con": con[:5]}


def load_themes(path: str = THEME_FILE) -> dict[str, str]:
    """data/themes.txt：一行一個族群「資安：6690 6214 4739」（冒號全形半形都可以；代號用空白、逗號、頓號隔開；# 開頭是註解）。
    回傳 {代號: 族群}；同一個代號寫在兩行，後面的算。"""
    out: dict[str, str] = {}
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return out
    for ln in lines:
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        name, sep, rest = ln.replace(":", "：").partition("：")
        if not sep or not name.strip():
            continue
        for c in re.split(r"[\s,，、]+", rest):
            if c:
                out[c.split(".")[0].upper()] = name.strip()
    return out


def save_theme(code: str, theme: str, path: str = THEME_FILE) -> None:
    """把代號放進某個族群（theme 空字串＝拿掉）。保留註解和其他族群的順序。"""
    code = code.split(".")[0].upper()
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        lines = ["# 族群（盤中看盤「設族群」會改這個檔；也可以直接改）。一行一個：族群名：代號 代號 …",
                 "# 例：資安：6690 6214"]
    out, done = [], False
    for ln in lines:
        name, sep, rest = ln.replace(":", "：").partition("：")
        if ln.strip().startswith("#") or not sep:
            out.append(ln)
            continue
        codes = [c for c in re.split(r"[\s,，、]+", rest) if c and c.split(".")[0].upper() != code]
        if theme and name.strip() == theme:
            codes.append(code)
            done = True
        if codes:
            out.append(f"{name.strip()}：{' '.join(codes)}")
    if theme and not done:
        out.append(f"{theme}：{code}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def session_day(now: dt.datetime, live_day: dt.date | None) -> dt.date:
    """看哪一天：平日 8:00 以後＝今天（開盤前也是今天的區間）；其他時間＝最近有成交的那天。"""
    if now.weekday() < 5 and now.hour >= 8:
        return now.date()
    if live_day:
        return live_day
    d = now.date() - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def view_day(now: dt.datetime, live_day: dt.date | None, nxt: dt.date | None) -> dt.date:
    """看盤日：平常同 session_day；收盤後（13:35 以後、晚上、週末、隔天 08:00 前）名單已經是下一個交易日的，就直接看那天。"""
    d = session_day(now, live_day)
    if nxt and nxt > d and (now.date() > d or now.hour * 60 + now.minute >= 13 * 60 + 35):
        return nxt
    return d


def clock_min(now: dt.datetime, session: dt.date | None) -> int:
    """距 09:00 幾分鐘；看的是明天（收盤後先切過去）＝還沒開盤（−1），看的是過去的日子＝已收盤（999）。"""
    if session is None or now.date() > session:
        return 999
    if now.date() < session:
        return -1
    return now.hour * 60 + now.minute - 9 * 60


PULL_EVERY = 600   # 盤外每 10 分鐘自動 git pull 一次


def git_pull(root: str = ROOT) -> tuple[bool, str]:
    """git pull --ff-only（不會合併、不會蓋掉本機改過的檔案；拉不下來就回 False 和原因）。"""
    if not os.path.isdir(os.path.join(root, ".git")):
        return False, "這個資料夾不是 git 資料夾"
    try:
        r = subprocess.run(["git", "-C", root, "pull", "--ff-only", "-q"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    return r.returncode == 0, (r.stderr or r.stdout or "").strip()


def list_next(path: str = LIST_FILE) -> dt.date | None:
    """名單是給哪一天用的（meta.next）。"""
    try:
        return dt.date.fromisoformat(load_list(path)[1].get("next") or "")
    except ValueError:
        return None


class Board:
    def __init__(self, codes: list[str], use_list: bool, poll: int, pull: bool = False):
        self.lock = threading.Lock()
        self.poll = poll
        self.use_list = use_list
        self.manual = list(codes)
        self.items: dict[str, dict] = {}
        self.order: list[str] = []
        self.events: list[dict] = []
        self.meta: dict = {}
        self.list_mtime = None
        self.session: dt.date | None = None
        self.updated = None
        self.queue: list[str] = []
        self.msg = "啟動中…"
        try:
            self.groups: dict[str, dict] = json.load(open(GROUP_CACHE, encoding="utf-8"))
        except (OSError, ValueError):
            self.groups = {}
        self.themes: dict[str, str] = {}
        self.theme_mtime = None
        self.lines: dict[str, dict] = {}
        self.ban: dict | None = None                                             # 今天平盤下禁空的名單（zone_tool_mobile.par_ban）；None＝還沒查到
        self.ban_try = 0.0
        self.line_mtime = None
        self.pull = pull                 # 盤外自動 git pull（main 預設開）
        self.pull_at = 0.0
        self.pull_err = ""

    # ---------- 準備（開盤前的資料：區間、昨收） ----------
    def prepare(self, code: str, info: dict | None = None) -> dict | None:
        try:
            sym, b5, _ = M.get_data(code)
            d1 = M.chart(sym, "1y", "1d")
            b60 = M.chart(sym, "2y", "60m")
        except Exception as e:  # noqa: BLE001
            self.note(f"{code} 抓不到：{e}")
            return None
        day = self.session
        prev = [b for b in d1 if b.time().date() < day]
        if len(prev) < 2:
            self.note(f"{sym} 日 K 不夠")
            return None
        pc, ppc = prev[-1].close, prev[-2].close
        z20 = M.signal_zones(b5, day)
        zl = M.long_zones([b for b in b60 if b.time().date() < day], pc) if b60 else []
        zones = [(a, b, n, src) for a, b, n, src in M.merge_zones(z20, zl)]
        # 遠期（約兩年 60 分 K，§7.25）：只畫出來參考，不進 evaluate、不出訊號
        far = [(a, b, n) for a, b, n in M.far_zones([b for b in b60 if b.time().date() < day], pc, zones)
               if b >= pc * 0.9 and a <= pc * 1.1] if b60 else []
        # 轉折次數（顏色、★、表格）改成鎖漲停只算一次；區間位置和訊號不變
        b60p = [b for b in b60 if b.time().date() < day]
        p20, p250 = M.signal_past(b5, day), M.long_past(b60p)
        zones = [z for q in zones for z in M.recount([q], p250 if q[3] == "長期" else p20)]
        far = M.recount(far, M.long_past(b60p, M.FAR_DAYS))
        ov = M.overhead(prev)
        chg = pc / ppc - 1
        rng = prev[-1].high - prev[-1].low
        clv = (pc - prev[-1].low) / rng if rng > 0 else 1.0
        nsh, lbrk = M.shadow_tags(prev[-1], chg)
        miss = list((info or {}).get("miss") or [])
        if not info:
            if chg < MIN_UP:
                miss.append(f"昨天沒漲 3%（{chg:+.1%}）")
            if pc < MIN_PRICE:
                miss.append("低於 50 元")
            if M.trapped(ov):
                miss.append("套牢重")
        if not zones:
            miss.append("沒有密集區")
        yday = [b for b in b5 if b.time().date() == prev[-1].time().date() and 0 <= M.minute_of(b) < 270]
        ypre = ma_prior(b5, prev, prev[-1].time().date())                         # 畫昨天的四均用
        name = (info or {}).get("name") or M.stock_name(sym) or ""
        self.group_of(sym)
        return {"code": sym.split(".")[0], "sym": sym, "name": name, "pc": pc, "chg_prev": chg,
                "lim": chg >= LIMIT_UP, "hc": chg >= MIN_UP and clv >= CLOSE_HIGH, "nsh": nsh, "lbrk": lbrk, "surge": M.surged(prev), "pin": bool((info or {}).get("pin")), "manual": info is None, "miss": miss,
                "zones": zones, "far": far, "ma": ma_base(b5, prev, day), "hist": history(b5, d1, day), "yday": bar_rows(yday, float("inf")), "ypre": ypre, "bars": [], "t_data": None, "src": None,
                "status": {"kind": "wait", "text": "等開盤資料…", "lines": [], "marks": []}}

    def group_of(self, sym: str) -> dict:
        """奇摩產業／概念股，抓過的存在 data/live_groups.json（7 天內不重抓）。"""
        g = self.groups.get(sym)
        today = dt.date.today().isoformat()
        if g and g.get("at", "") >= (dt.date.today() - dt.timedelta(days=7)).isoformat():
            return g
        try:
            g = dict(parse_groups(M._get(f"https://tw.stock.yahoo.com/quote/{sym}/profile", 1).decode("utf-8", "ignore")), at=today)
        except Exception:  # noqa: BLE001
            return g or {"ind": None, "con": []}
        self.groups[sym] = g
        try:
            with open(GROUP_CACHE, "w", encoding="utf-8") as f:
                json.dump(self.groups, f, ensure_ascii=False)
        except OSError:
            pass
        return g

    def theme_map(self) -> dict[str, str]:
        try:
            mt = os.path.getmtime(THEME_FILE)
        except OSError:
            mt = None
        if mt != self.theme_mtime:
            self.themes, self.theme_mtime = load_themes(), mt
        return self.themes

    def set_theme(self, code: str, theme: str) -> None:
        with self.lock:
            save_theme(code, theme)
            self.theme_mtime = None

    def load_lines(self) -> None:
        """重讀線的檔案。只更新線，不加股票：看盤上只有當日名單（通過選股條件的＋備選）和手動加的（使用者 12/28）。"""
        try:
            self.line_mtime = os.path.getmtime(LINE_FILE)
        except OSError:
            self.line_mtime = None
        self.lines = K.load(LINE_FILE)

    def load_ban(self) -> None:
        self.ban, self.ban_try = M.par_ban(self.session) if self.session else None, time.time()

    def note(self, text: str, sym: str = "", kind: str = "info") -> None:
        now = dt.datetime.now(TZ)
        with self.lock:
            self.events.append({"id": len(self.events) + 1, "t": f"{now:%H:%M:%S}", "sym": sym, "kind": kind, "text": text})
            self.events = self.events[-200:]
        print(f"{now:%H:%M:%S} {sym} {text}".replace("\n", "\n   "), flush=True)

    def rebuild(self) -> None:
        """重讀名單、重算區間（啟動、換日、名單檔更新時）。"""
        rows, meta = load_list() if self.use_list else ([], {})
        try:
            self.list_mtime = os.path.getmtime(LIST_FILE)
        except OSError:
            self.list_mtime = None
        self.load_lines()
        self.load_ban()
        want = [(r["code"], r) for r in rows] + [(c, None) for c in self.manual]
        self.msg = f"準備 {len(want)} 檔的區間…"
        items, order = {}, []
        for code, info in want:
            it = self.prepare(code, info)
            if it and it["sym"] not in items:
                items[it["sym"]] = it
                order.append(it["sym"])
            time.sleep(0.3)
        with self.lock:
            self.items, self.order, self.meta = items, order, meta
        self.msg = ""
        self.note(f"看盤日 {self.session}，{len(order)} 檔：" + "、".join(f"{items[s]['code']}{items[s]['name']}" for s in order))

    # ---------- 盤中更新 ----------
    def refresh(self, sym: str, now: dt.datetime, live=None) -> None:
        """live：這一輪批次抓到的 (5 分 K, 資料時間)；沒有就自己抓（奇摩報價頁 → 國際版）。"""
        it = self.items.get(sym)
        if not it:
            return
        live = live or M.tw_live_5m(sym, now.timestamp())
        src = "奇摩"
        if live and live[0]:
            bars, t_data = live
        else:
            try:
                bars = M.chart(sym, "1d", "5m")
            except Exception:  # noqa: BLE001
                return
            t_data, src = float(M.LAST_TRADE.get(sym) or now.timestamp()), "國際版"
        bars = [b for b in bars if b.time().date() == self.session and 0 <= M.minute_of(b) < 270]
        now_min = clock_min(now, self.session)
        ban = M.par_banned(self.ban, sym)
        st = evaluate(bars, t_data, it["pc"], it["zones"], now_min, it.get("ma"), it["chg_prev"], ban)
        old = it["status"]["kind"]
        g = self.lines.get(it["code"])
        ls = K.evaluate(bars, closed_bars(bars, t_data), it["pc"], g["a"], (g["b"] - g["a"]) / g["k"], now_min, net_short) if g else None
        ls = par_lines(ls, bars, it["pc"]) if ls and ban else ls
        lold = (it.get("lst") or {}).get("kind")
        with self.lock:
            it.update(bars=bar_rows(bars, t_data), t_data=t_data, src=src, status=st, lst=ls,
                      last=bars[-1].close if bars else None)
        if st["kind"] != old and st["kind"] in ("pend", "signal", "hold", "stop", "done", "skip"):
            self.note(pos_text(st) + st["text"], f"{it['code']} {it['name']}", st["kind"])
        if ls and ls["kind"] != lold and ls["kind"] in ("pend", "signal", "hold", "stop", "done", "skip"):
            self.note("【我的線・觀察】" + ls["text"], f"{it['code']} {it['name']}", "l" + ls["kind"])

    def add(self, code: str) -> None:
        with self.lock:
            self.queue.append(code)

    def auto_pull(self) -> None:
        """盤外每 10 分鐘 git pull 一次，晚上的名單推上去之後電腦自己拉下來（失敗只在事件列說一次）。"""
        self.pull_at = time.time()
        ok, err = git_pull()
        if not ok and err != self.pull_err:
            self.note(f"自動 git pull 沒成功（名單不會自己更新，電腦上手動 git pull 或重開「重啟盤中看盤」）：{err[:160]}")
        self.pull_err = "" if ok else err

    def loop(self) -> None:
        while True:
            now = dt.datetime.now(TZ)
            m = now.hour * 60 + now.minute
            in_session = now.weekday() < 5 and 8 * 60 + 55 <= m <= 13 * 60 + 35
            if self.pull and not in_session and time.time() - self.pull_at >= PULL_EVERY:
                self.auto_pull()
            probe = self.order[0] if self.order else "2330.TW"
            day = view_day(now, self._live_day(probe, now), list_next() if self.use_list else None)
            try:
                mt = os.path.getmtime(LIST_FILE)
            except OSError:
                mt = None
            if day != self.session or (self.use_list and mt != self.list_mtime):
                self.session = day
                self.rebuild()
            try:
                lm = os.path.getmtime(LINE_FILE)
            except OSError:
                lm = None
            if lm != self.line_mtime:
                self.load_lines()
                self.note(f"我的線更新：{len(self.lines)} 檔")
            while self.queue:
                with self.lock:
                    code = self.queue.pop(0)
                it = self.prepare(code)
                if it and it["sym"] not in self.items:
                    with self.lock:
                        self.items[it["sym"]] = it
                        self.order.append(it["sym"])
                    self.manual.append(code)
                    self.note(f"加入 {it['code']} {it['name']}")
            if self.ban is None and time.time() - self.ban_try > 600:            # 沒查到：每 10 分鐘再試一次
                self.load_ban()
            t0 = time.time()
            syms = list(self.order)
            batch = M.tw_live_batch(syms, t0)            # 一次抓全部（奇摩圖表 JSON，10 檔壓縮後約 15 KB）
            for sym in syms:
                self.refresh(sym, dt.datetime.now(TZ), batch.get(sym))
            self.updated = dt.datetime.now(TZ)
            time.sleep(max(1.0, self.poll - (time.time() - t0)) if in_session else 300)

    def _live_day(self, sym: str, now: dt.datetime) -> dt.date | None:
        if now.weekday() < 5 and now.hour >= 8:
            return None
        live = M.tw_live_5m(sym, now.timestamp())
        return live[0][-1].time().date() if live and live[0] else None

    def hist(self, sym: str) -> dict | None:
        with self.lock:
            return (self.items.get(sym) or {}).get("hist")

    def state(self) -> dict:
        themes = self.theme_map()
        with self.lock:
            syms = []
            for s in self.order:
                it = self.items[s]
                row = {k: it[k] for k in ("code", "sym", "name", "pc", "chg_prev", "lim", "hc", "pin", "manual", "miss",
                                          "yday", "bars", "src", "status")}
                row.update(zones=[list(M.round_zone(z[0], z[1])) + [z[2], z[3]] for z in it["zones"]],
                           far=[list(M.round_zone(z[0], z[1])) + [z[2]] for z in it.get("far", [])],
                           last=it.get("last"), t_data=it["t_data"], nsh=it.get("nsh", False), lbrk=it.get("lbrk", False), surge=it.get("surge", False),
                           lst=it.get("lst"), line=self.lines.get(it["code"]),
                           noz=not it["manual"] and no_room(it["zones"], it["pc"], M.par_banned(self.ban, s)),
                           ypre=it.get("ypre", []), theme=themes.get(it["code"], ""), ind=(self.groups.get(s) or {}).get("ind"),
                           con=(self.groups.get(s) or {}).get("con", []))
                syms.append(row)
            return {"session": self.session.isoformat() if self.session else None, "msg": self.msg,
                    "updated": f"{self.updated:%H:%M:%S}" if self.updated else None,
                    "ban": "unknown" if self.ban is None else "all" if self.ban["all"] else "", "today": dt.datetime.now(TZ).date().isoformat(), "meta": self.meta, "syms": syms, "events": self.events[-60:]}


def get_token(path: str = TOKEN_FILE) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            t = f.read().strip()
        if t:
            return t
    except OSError:
        pass
    t = secrets.token_urlsafe(9)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(t)
    return t


def make_handler(board, token: str, page_file: str = PAGE_FILE):
    with open(page_file, "rb") as f:     # 啟動時讀一次：自動 git pull 拉到新的頁面，也要重開才換（和程式同一版）
        page = f.read()

    class H(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str = "text/plain; charset=utf-8", etag: str | None = None) -> None:
            """手機在外面用行動網路：資料沒變回 304（不重傳），有變就 gzip 壓縮（約小 5 倍）。"""
            if etag and self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.end_headers()
                return
            gz = len(body) > 1024 and "gzip" in (self.headers.get("Accept-Encoding") or "")
            if gz:
                body = gzip.compress(body, 6)
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-cache" if etag else "no-store")
            if etag:
                self.send_header("ETag", etag)
            if gz:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            parts = u.path.strip("/").split("/")
            if not parts or not secrets.compare_digest(parts[0], token):
                return self._send(404, b"not found")
            rest = "/".join(parts[1:])
            if rest == "" and not u.path.endswith("/"):
                self.send_response(301)
                self.send_header("Location", f"/{token}/")
                self.end_headers()
                return None
            if rest == "":
                return self._send(200, page, "text/html; charset=utf-8")
            if rest == "api/state":
                body = json.dumps(board.state(), ensure_ascii=False).encode("utf-8")
                return self._send(200, body, "application/json; charset=utf-8",
                                  '"' + hashlib.sha1(body).hexdigest()[:16] + '"')
            if rest == "api/hist":                  # 15 分 K、日 K 的歷史：?sym=6588.TWO（切過去才抓，不塞進每 5 秒的 state）
                h = board.hist((parse_qs(u.query).get("sym") or [""])[0])
                if not h:
                    return self._send(400, "沒有這檔".encode("utf-8"))
                body = json.dumps(h).encode("utf-8")
                return self._send(200, body, "application/json; charset=utf-8", '"' + hashlib.sha1(body).hexdigest()[:16] + '"')
            if rest == "api/add":
                code = (parse_qs(u.query).get("code") or [""])[0].strip().upper()
                if not code or len(code) > 12 or not all(ch.isalnum() or ch == "." for ch in code):
                    return self._send(400, "代號不對".encode("utf-8"))
                board.add(code)
                return self._send(200, b"ok")
            if rest == "api/theme":                 # 設族群：?code=6690&g=資安（g 空白＝拿掉）
                q = parse_qs(u.query, keep_blank_values=True)
                code = (q.get("code") or [""])[0].strip().upper()
                g = (q.get("g") or [""])[0].strip()
                if not code or len(code) > 12 or not all(ch.isalnum() or ch == "." for ch in code) \
                        or len(g) > 12 or any(ch in g for ch in "：:#\r\n\t,，、 "):
                    return self._send(400, "代號或族群名不對（族群名 12 字內，不要有冒號、逗號、空白）".encode("utf-8"))
                board.set_theme(code, g)
                return self._send(200, b"ok")
            return self._send(404, b"not found")

        def do_POST(self):  # noqa: N802
            parts = urlparse(self.path).path.strip("/").split("/")
            if not secrets.compare_digest(parts[0].encode(), token.encode()) or parts[1:] != ["api", "lines"]:
                return self._send(404, b"not found")
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if not 0 < n <= 50_000:
                self.close_connection = True
                return self._send(400, "內容是空的或太長".encode("utf-8"))
            new, bad = K.parse(self.rfile.read(n).decode("utf-8", "replace"))
            if not new:
                return self._send(400, "看不懂：要從每日畫線頁的「複製給看盤」複製".encode("utf-8"))
            with board.lock:
                total = K.save(LINE_FILE, new)
                on = sum(it["code"] in new for it in board.items.values())
            return self._send(200, (f"收到 {len(new)} 檔（在今天看盤上的 {on} 檔），總共存了 {total} 檔" + (f"；看不懂 {len(bad)} 行：{bad[0][:30]}" if bad else "")).encode("utf-8"))

        def log_message(self, *a):  # 不要每個請求都印
            pass

    return H


def local_ips() -> list[str]:
    ips = set()
    try:
        ips.update(i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("codes", nargs="*", help="只看這幾檔（不讀名單）；加 --add 就是加在名單後面")
    ap.add_argument("--add", action="store_true", help="代號加在每晚名單後面")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--poll", type=int, default=5, help="盤中每幾秒抓一輪（預設 5；10 檔一輪約 15 KB）")
    ap.add_argument("--no-pull", action="store_true", help="不要盤外自動 git pull（預設每 10 分鐘拉一次，拿到晚上的新名單）")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass
    board = Board(a.codes, use_list=(not a.codes) or a.add, poll=a.poll, pull=not a.no_pull)
    token = get_token()
    srv = ThreadingHTTPServer(("0.0.0.0", a.port), make_handler(board, token))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print("盤中看盤已啟動。手機瀏覽器打開下面的網址（加入書籤；通行碼存在 data/live_token.txt）：")
    for ip in local_ips():
        tag = "Tailscale（在外面用）" if ip.startswith("100.") else "區網（同一個 Wi-Fi）"
        print(f"  {tag}：http://{ip}:{a.port}/{token}/")
    print(f"  這台電腦：http://localhost:{a.port}/{token}/")
    print("關掉：這個視窗按 Ctrl+C。僅供研究討論，不構成投資建議。", flush=True)
    try:
        board.loop()
    except KeyboardInterrupt:
        print("已關閉。")


if __name__ == "__main__":
    main()

"""每日畫線頁的資料（使用者 12/23）：當天收盤後篩出活躍股，使用者當晚自己畫等差線，下一個交易日直接用，每天累積。

選股（使用者指定，不看漲跌）：全市場普通股週轉率前 100、成交量 >5,000 張、收盤 50～900 元（證交所＋櫃買中心，market_universe.py）。
自選：extra.txt 裡的不管條件都放、排最前面（驗證時和篩出來的分開算）。
排序：昨漲 ≥3%（現行空單名單的條件）的在前，其餘照週轉率。
K 線：Yahoo 15 分（60 天）、60 分（1 年）、日 K（2 年）；日 K 有跳價（>11%，減資等）只留之後的；分 K 照日 K 對齊，缺的日子補一根；收盤和官方對不上的不放、印出來。
輸出：validation/daily/today.json（網頁用，4～5 MB、每天覆蓋、不進 git）；data/universe/daily_draw/<日期>.csv（當天名單，進 git）。
頁面 validation/daily/index.html；使用者畫的在成品資料庫 lines/<YYYYMMDD-代號>：a、b＝兩條線（低、高）、k＝中間切幾格、sure、note、none、prev＝沿用哪一天的。
驗證規則（還沒有任何結果以前先寫死）：只用資料庫 updatedAt 早於下一個交易日 09:00 的；比「碰到線後先回頭 0.25 個日振幅的比例」，
對照＝同一把尺平移 1/4、1/2、3/4 格，和同寬的程式密集區；再比二攻用這些線當區間的每筆淨報酬。累積到 300 次碰線以前不下結論。
  python tools/daily_draw.py [--day 2026-12-23]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import line_signal as K  # noqa: E402
import market_universe as MU  # noqa: E402
import neck_draw as ND  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import fetch, load  # noqa: E402

ROOT = MU.ROOT
OUT = f"{ROOT}/validation/daily/today.json"
LISTS = f"{ROOT}/data/universe/daily_draw"
EXTRA = f"{LISTS}/extra.txt"
LO, HI, UP = 50, 900, .03


def screen(rows: dict) -> list:
    """[(代號, 資料)]：週轉率前 100、量 >5,000 張、50～900 元；昨漲 ≥3% 的在前，其餘照週轉率名次。"""
    v = [(s, r) for s, r in rows.items() if r["A"] and r["vol"] > MU.MIN_LOTS * 1000 and LO <= r["close"] <= HI]
    return sorted(v, key=lambda x: ((x[1]["chg"] or 0) < UP, x[1]["rank"]))


def extras(days: list, shares: dict, codes: list) -> list:
    """自選（data/universe/daily_draw/extra.txt）：不管條件都放；週轉率名次是全市場的。沒有成交資料的不放。"""
    d, prev = days[-1][1], days[-2][1]
    t = {s: v[0] / sh for s, v in d.items() if v[1] is not None and (sh := (v[2] if len(v) > 2 and v[2] else shares.get(s)))}
    rank = {s: i + 1 for i, s in enumerate(sorted(t, key=lambda x: -t[x]))}
    by = {s.split(".")[0]: s for s in t}
    pc = lambda s: (prev.get(s) or [None, None])[1]                              # noqa: E731
    return [(s, {"to": t[s], "rank": rank[s], "vol": d[s][0], "close": d[s][1], "chg": d[s][1] / pc(s) - 1 if pc(s) else None, "A": False, "own": True})
            for c in codes if (s := by.get(c))]


def by_day(bars: list, day: dt.date) -> dict:
    d: dict = {}
    for b in bars:
        if b.time(8).date() <= day:
            d.setdefault(b.time(8).date(), []).append(b)
    return dict(sorted(d.items()))


def no_holiday(d: dict) -> dict:
    """Yahoo 在休市或個股整天沒成交的日子有時會給一根假的日 K（量 0、開高低收都等於前一天收盤），去掉。一字鎖停的日子價格會變，不會被去掉。"""
    out, pc = {}, None
    for k, v in d.items():
        b = v[-1]
        if not b.volume and pc and b.open == b.high == b.low == b.close and abs(b.close / pc - 1) < 1e-4:
            continue
        out[k], pc = v, b.close
    return out


def cut_daily(d: dict) -> dict:
    """日 K 隔天開盤差 >11%（減資等沒還原）→ 只留之後的。"""
    k = list(d)
    for i in range(len(k) - 1, 0, -1):
        if abs(d[k[i]][0].open / d[k[i - 1]][-1].close - 1) > .11:
            return {x: d[x] for x in k[i:]}
    return d


def align(intra: dict, daily: dict) -> list:
    """分 K 對齊日 K：連續 5 天收盤和日 K 差的中位數 >3%（分 K 沒還原）→ 只留之後的，單日的收盤競價價差不算；
    日 K 有、分 K 沒有的日子（一字鎖漲跌停，Yahoo 沒給分 K）用日 K 補一根，天數才對得起來。不能用分 K 前後兩天的差判斷跳價：分 K 沒有收盤競價那一筆，6588 12/18 分 K 收 73.9、日 K 收 74.8，隔一個交易日漲停 82.2 就被算成 +11.2% 而誤砍。"""
    ks = [k for k in daily if intra and k >= min(intra)]
    off = [(k, abs(intra[k][-1].close / daily[k][-1].close - 1)) for k in ks if k in intra]
    for i in range(len(off) - 1, -1, -1):
        w = sorted(x for _, x in off[max(0, i - 4):i + 1])
        if w[len(w) // 2] > .03:
            ks = [k for k in ks if k > off[i][0]]
            break
    return [intra.get(k) or daily[k] for k in ks]


def one(sym: str, r: dict, day: dt.date, raw: str) -> dict:
    dk = by_day(load(fetch(sym, "2y", "1d", raw, tries=3, base_wait=5)), day)
    if day not in dk:
        raise ValueError(f"日 K 沒有 {day}")
    if abs(dk[day][-1].close / r["close"] - 1) > .005:
        raise ValueError(f"收盤對不上：Yahoo {dk[day][-1].close}、官方 {r['close']}")
    dk = cut_daily(no_holiday(dk))
    got = {"dk": list(dk.values())}
    for k, rng, iv in (("m15", "60d", "15m"), ("m60", "1y", "60m")):
        got[k] = align(by_day(load(fetch(sym, rng, iv, raw, tries=3, base_wait=5)), day), dk)
        if not got[k]:
            raise ValueError(f"{iv} 和日 K 對不上")
    fill = [len(got["m15"]) - 1 - i for i, v in enumerate(got["m15"]) if len(v) == 1]          # 用日 K 補的日子；量是整天的，放進分 K 會把其他量壓扁，歸零
    out = {k: [[x[0], *x[1:5], round(x[5] / 1000)] for x in ND.rows_of(v, len(v))] for k, v in got.items()}
    for k in ("m15", "m60"):
        one_ = {len(got[k]) - 1 - i for i, v in enumerate(got[k]) if len(v) == 1}
        for x in out[k]:
            if x[0] in one_:
                x[5] = 0
    return {**out, "fill": fill}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--day", default=dt.date.today().isoformat())
    a = ap.parse_args(argv)
    day = dt.date.fromisoformat(a.day)
    if not MU.fetch_day(day):
        raise SystemExit(f"{day} 休市或還沒有收盤資料")
    d = day
    while True:                                                                  # 前一個交易日，算漲跌用
        d -= dt.timedelta(days=1)
        if d.weekday() < 5 and MU.fetch_day(d):
            break
    days, shares = MU.load_days(d, day), MU.listed_shares()
    own = extras(days, shares, K.codes(EXTRA))
    mine = {s for s, _ in own}
    sel = own + [x for x in screen(MU.build_lists(days, shares)[-1]["rows"]) if x[0] not in mine]
    with open(f"{ROOT}/data/tw_profiles.json", encoding="utf-8") as f:
        names = {s: v.get("name") for s, v in json.load(f).items()}
    raw = f"{ROOT}/data/raw/nightly/draw_{day}"

    def job(x):
        s, r = x
        try:
            return {"id": f"{day:%Y%m%d}-{s.split('.')[0]}", "day": str(day), "code": s.split(".")[0], "name": names.get(s) or M.stock_name(s) or "", "rank": r["rank"], "to": round(r["to"], 4),
                    "vol": round(r["vol"] / 1000), "chg": round(r["chg"] or 0, 4), "pc": r["close"], "own": bool(r.get("own")), **one(s, r, day, raw)}
        except Exception as e:  # noqa: BLE001 — 一檔抓不到不影響其他檔
            return f"{s}：{e}"

    t = time.time()
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(job, sel))
    ok = [x for x in res if isinstance(x, dict)]
    os.makedirs(LISTS, exist_ok=True)
    with open(f"{LISTS}/{day}.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["sym", "name", "close", "chg", "lots", "turnover", "rank", "own"])
        nm = {x["code"]: x["name"] for x in ok}
        w.writerows([s, nm.get(s.split(".")[0], names.get(s) or ""), r["close"], f"{r['chg'] or 0:.4f}", round(r["vol"] / 1000), f"{r['to']:.4f}", r["rank"], int(bool(r.get("own")))] for s, r in sel)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in ok) + "\n]\n")
    print(f"{day}：符合 {len(sel) - len(own)} 檔、自選 {len(own)} 檔，放進頁面 {len(ok)} 檔（昨漲 ≥3% {sum(x['chg'] >= UP for x in ok)} 檔），{os.path.getsize(OUT) / 1e6:.1f} MB，{time.time() - t:.0f} 秒")
    for x in ok:
        if x["m15"][0][0] < 55 or x["m60"][0][0] < 230:
            print(f"  歷史較短：{x['code']} {x['name']}　15 分 K {x['m15'][0][0] + 1} 天、60 分 K {x['m60'][0][0] + 1} 天、日 K {len(x['dk'])} 天")
    for x in res:
        if isinstance(x, str):
            print("  沒放：", x)


if __name__ == "__main__":
    main()

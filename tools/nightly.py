"""每天晚上更新「區間反壓空」觀察名單與圖解頁（validation/page/）。

步驟：
  1. Yahoo 奇摩排行榜（上市／上櫃 成交量前 100＋成交值前 100）→ 候選池；股名、已發行股數（快取 data/tw_profiles.json，30 天更新一次）。
  2. 選股池＝固定池（validation/page/pool.txt）＋候選池（去 ETF）。
  3. 每檔抓 Yahoo 5 分 K（60 天）＋日 K（1 年），找最後一個交易日收漲 ≥3% 的（12/19 從 1% 提高，使用者同意；
     永豐兩年 5 分 K 回測：昨漲 1～3% 每筆 −0.14%、≥3% +0.19%、漲停 +0.51%，§7.20）；漲停（≥9.5%）標「漲停」；去掉 50 元以下、
     套牢重的（離 120 日高跌超過 25%，或 120 日成交量一半以上在收盤上方；zone_tool.trapped）。急漲股（5 日漲 ≥30% 或 3 天內 ≥2 個跳空；zone_tool.surged）只標記、不篩掉（使用者 12/22 晚上改：自己肉眼篩）。
  4. 加標籤（量 ≥5,000 張、候選池內週轉率前 100），**只留兩個標籤都有的**；這些再抓 60 分 K（2 年），
     區間＝20 天 15 分 K 的密集區＋250 天 60 分 K 的長期密集區（不重疊才加），上方或下方 3 個寬度（約 5%）內（含收盤所在）有區的才列
     （12/28 使用者同意改成上下都看，原本只看上方；validation/2026-12-28_選股區間條件_上下都看.md）。
  4b. 備選名單（validation/page/pins.txt）一定列出，標出沒通過的條件（--pins-only 只重算這部分）。
  5. 寫 validation/page/playbook_data.json（2395 範例、區間示範保留原樣），重建 validation/page/index.html。

最後一個完整交易日跟上次一樣（假日、還沒收盤）就不更新，結束碼 3。
K 線存在 data/raw/nightly/（不進版控），排行與週轉率存在 data/raw/<日期>/tw_rank/。

  python3 tools/nightly.py            # 正常跑
  python3 tools/nightly.py --force    # 日期沒變也重做
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import playbook_page as P  # noqa: E402
import tw_rank as R  # noqa: E402
import zone_playbook as Z  # noqa: E402
import zone_tool as ZT  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import fetch, load  # noqa: E402

TZ = dt.timezone(dt.timedelta(hours=8))
PAGE = "validation/page"
PROF_CACHE = "data/tw_profiles.json"
RAW = "data/raw/nightly"
WEEK = "一二三四五六日"
MIN_PRICE = 50
MIN_UP = 0.03       # 昨漲門檻（12/19 從 0.01 提高，§7.20）
LIMIT_UP = 0.095    # 漲停（回測用的同一個門檻）
CLOSE_HIGH = 0.95   # 收最高：收盤在當天高低的前 5%（clv ≥ 0.95；12/20 使用者同意加標籤，§7.27）


def load_pool(path: str = f"{PAGE}/pool.txt") -> list[str]:
    with open(path, encoding="utf-8") as f:
        return [x.strip() for x in f if x.strip() and not x.startswith("#")]


def get_ranks() -> tuple[dict, dict[str, int]]:
    ranks, volumes = {}, {}
    for kind, ex in R.RANKS:
        rs = R.parse_rank(R._get(f"{R.BASE}/rank/{kind}?exchange={ex}"))
        ranks[f"{kind}_{ex}"] = rs
        for r in rs:
            volumes[r["symbol"]] = r["volume"]
        time.sleep(0.5)
    return ranks, volumes


def get_profiles(syms: list[str], today: dt.date, max_age: int = 30) -> dict[str, dict]:
    cache = {}
    if os.path.exists(PROF_CACHE):
        with open(PROF_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    for s in syms:
        c = cache.get(s)
        if c and c.get("shares") and (today - dt.date.fromisoformat(c["at"])).days <= max_age:
            continue
        try:
            name, shares = R.parse_profile(R._get(f"{R.BASE}/quote/{s}/profile"))
        except Exception:  # noqa: BLE001
            name, shares = (c or {}).get("name"), (c or {}).get("shares")
        cache[s] = {"name": name, "shares": shares, "at": today.isoformat()}
        time.sleep(0.4)
    os.makedirs(os.path.dirname(PROF_CACHE), exist_ok=True)
    with open(PROF_CACHE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=0, sort_keys=True)
    return cache


def next_weekday(d: dt.date) -> dt.date:
    d += dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d


def attach_zones(r: dict, b5, b60) -> bool:
    """區間＝20 天 15 分 K＋250 天 60 分 K 長期（§7.6）。寫進 r；上方或下方 3 個寬度內（含收盤所在）有區就回 True
    （12/28 起下方也算：跌破下面的區再彈回來碰，一樣會出二攻）。下方用看盤和回測同一套區間（signal_zones_all）判斷，
    因為 tz 的畫法會多出一些看盤上沒有、不會出訊號的區（5388 在 12/24 的 104～106.5）。zone／stop 只放上方的，below＝下方最近的。
    tz 另外列出遠期（約兩年 60 分 K，src＝遠期）只當參考（§7.25）：區間／停損欄、有沒有區都不看它。"""
    tz = ZT.build_zones(b5, r["close"], bars60=b60)
    w = tz["width"]
    real = [z for z in tz["zones"] if z["src"] != "遠期"]
    above = [z for z in real if z["side"] == "上方" and z["lo"] - r["close"] <= 3 * w]
    inside = [z for z in real if z["side"] == "收盤所在"]
    sig = M.signal_zones_all(b5, b60 or [], b5[-1].time(8).date() + dt.timedelta(days=1), r["close"]) if b5 else []
    side, zb = ZT.near_zone(r["close"], sig)
    below = list(ZT.round_zone(zb[0], zb[1])) if side == "下" else None
    za = min(above, key=lambda z: z["lo"]) if above else None
    r.update({"zone": [za["lo"], za["hi"]] if za else None, "stop": za["stop"] if za else None,
              "dist": za["dist"] if za else None, "zsrc": za["src"] if za else None,
              "inside": [inside[0]["lo"], inside[0]["hi"]] if inside else None,
              "below": below,
              "tz": [{k: (round(v, 4) if k == "dist" else v) for k, v in z.items()} for z in tz["zones"]]})
    return bool(above or inside or below)


def shadow(r: dict) -> dict:
    """無上影線（3～9.5% 收在當天最高）、漲停沒鎖（≥9.5% 收在最高以下，別盲空）；只標記。和 zone_tool_mobile.shadow_tags 同一個定義。"""
    return {"nsh": MIN_UP <= r["chg"] < LIMIT_UP and r["flat"], "lbrk": r["chg"] >= LIMIT_UP and not r["flat"]}


def watch_key(r: dict):
    """名單排序：昨天漲停或收最高的排前面（兩年回測二攻贏盲空的就是這兩組，§7.26），組內照漲幅。"""
    return (not (r.get("lim") or r.get("hc")), -r["chg"])


def pin_rows(asof: dt.date, rank_path: str, skip: set[str] = frozenset()) -> list[dict]:
    """備選名單（validation/page/pins.txt）：照樣算標籤、套牢、區間，但不篩掉，列出沒通過的條件（miss）。"""
    out = []
    for s in load_pool(f"{PAGE}/pins.txt"):
        if s in skip:
            continue
        try:
            b5 = load(fetch(s, "60d", "5m", RAW, tries=3, base_wait=15))
            d1 = load(fetch(s, "1y", "1d", RAW, tries=3, base_wait=15))
            b60 = load(fetch(s, "2y", "60m", RAW, tries=3, base_wait=15))
        except Exception as e:  # noqa: BLE001
            print(f"備選 {s} 抓不到：{e}")
            continue
        r = Z.scan_next_day(s, b5, d1, min_up=-1.0)
        if not r or r["day"] != asof:
            print(f"備選 {s}：沒有 {asof} 的完整資料")
            continue
        ov = ZT.overhead([b for b in d1 if b.time(8).date() <= asof])
        row = {"sym": s.split(".")[0], "ysym": s, "close": round(r["close"], 2), "chg": r["chg"],
               "lots": r["vol_lots"], "dd120": ov["dd"] if ov else None, "above120": ov["above"] if ov else None,
               "pin": True, "lim": r["chg"] >= LIMIT_UP, "clv": round(r["clv"], 3), "hc": r["chg"] >= MIN_UP and r["clv"] >= CLOSE_HIGH, **shadow(r),
               "surge": ZT.surged([b for b in d1 if b.time(8).date() <= asof])}
        P.tag_rows([row], rank_path)
        has_zone = attach_zones(row, b5, b60)
        miss = []
        if r["chg"] < MIN_UP:
            miss.append(f"昨天沒漲 {MIN_UP:.0%}")
        if r["close"] < MIN_PRICE:
            miss.append("低於 50 元")
        if ZT.trapped(ov):
            miss.append("套牢重")
        if not row["vol5k"]:
            miss.append("量不到 5 千張")
        if not row["top100"]:
            miss.append("週轉率不在前 100")
        if not has_zone:
            miss.append("上下 3 個寬度內沒有區")
        row["miss"] = miss
        out.append(row)
        time.sleep(0.3)
    return out


def write_index(data: dict) -> None:
    """用範本重建 index.html；examples.json（upper_examples.py 產生的固定案例）有就一起放進去，不寫進 playbook_data.json。"""
    try:
        with open(f"{PAGE}/examples.json", encoding="utf-8") as f:
            data = {**data, "upper": json.load(f)}
    except OSError:
        pass
    with open(f"{PAGE}/template.html", encoding="utf-8") as f:
        t = f.read()
    with open(f"{PAGE}/index.html", "w", encoding="utf-8") as f:
        f.write(t.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))


def build_page(data: dict) -> None:
    with open(f"{PAGE}/playbook_data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    write_index(data)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--pins-only", action="store_true", help="只重算備選名單（用現有名單與排行），不重跑整個選股池")
    a = ap.parse_args(argv)
    today = dt.datetime.now(TZ).date()
    with open(f"{PAGE}/playbook_data.json", encoding="utf-8") as f:
        data = json.load(f)
    if a.pins_only:
        asof = dt.date.fromisoformat(data["meta"]["asof"])
        main_rows = [r for r in data["watch"] if not r.get("miss")]
        pins = set(load_pool(f"{PAGE}/pins.txt"))
        for r in main_rows:
            if r["ysym"] in pins:
                r["pin"], r["miss"] = True, []
        os.makedirs(RAW, exist_ok=True)
        data["watch"] = main_rows + pin_rows(asof, f"data/raw/{asof.isoformat()}/tw_rank/tw_rank.json",
                                             {r["ysym"] for r in main_rows})
        build_page(data)
        for r in data["watch"]:
            if r.get("pin"):
                print(r["sym"], r.get("name"), f"{r['chg']:+.1%}", r["close"], r["zone"], r["stop"],
                      "沒通過：" + ("、".join(r["miss"]) or "無"))
        return 0

    # 先看加權：最後一個交易日是哪天
    os.makedirs(RAW, exist_ok=True)
    idx = load(fetch("^TWII", "5d", "1d", RAW))
    asof = idx[-1].time(8).date()
    if not a.force and data.get("meta", {}).get("asof") == asof.isoformat():
        print(f"最後一個交易日還是 {asof}，不更新。")
        return 3

    ranks, volumes = get_ranks()
    pool = load_pool()
    cands = [s for s in volumes if not R.is_etf(s)]
    universe = list(dict.fromkeys(pool + cands))
    profiles = get_profiles(universe, today)
    table = R.turnover_table(volumes, profiles, 100)
    rk_dir = f"data/raw/{asof.isoformat()}/tw_rank"
    os.makedirs(rk_dir, exist_ok=True)
    with open(f"{rk_dir}/tw_rank.json", "w", encoding="utf-8") as f:
        json.dump({"source": R.BASE, "ranks": ranks,
                   "profiles": {s: {"name": profiles[s]["name"], "shares": profiles[s]["shares"]} for s in universe},
                   "turnover": table}, f, ensure_ascii=False, indent=0)

    rows, n_scan, n_up, fails = [], 0, 0, []
    n_cheap = n_trap = 0
    cache = {}
    for i, s in enumerate(universe):
        try:
            b5 = load(fetch(s, "60d", "5m", RAW, tries=3, base_wait=15))
            d1 = load(fetch(s, "1y", "1d", RAW, tries=3, base_wait=15))
        except Exception as e:  # noqa: BLE001
            fails.append(f"{s}（{e}）")
            continue
        time.sleep(0.3)
        n_scan += 1
        r = Z.scan_next_day(s, b5, d1, min_up=MIN_UP)
        if not r or r["day"] != asof:
            continue
        n_up += 1
        if r["close"] < MIN_PRICE:          # 使用者要求：50 元以下不要
            n_cheap += 1
            continue
        ov = ZT.overhead([b for b in d1 if b.time(8).date() <= asof])
        if ZT.trapped(ov):                  # 使用者要求：上方壓力太大／前波高點太高的不要
            n_trap += 1
            continue
        cache[s] = b5
        rows.append({"sym": s.split(".")[0], "ysym": s, "close": round(r["close"], 2), "chg": r["chg"],
                     "lim": r["chg"] >= LIMIT_UP, "clv": round(r["clv"], 3), "hc": r["chg"] >= MIN_UP and r["clv"] >= CLOSE_HIGH, **shadow(r),
                     "surge": ZT.surged([b for b in d1 if b.time(8).date() <= asof]),
                     "lots": r["vol_lots"], "dd120": ov["dd"] if ov else None, "above120": ov["above"] if ov else None})
    cut = P.tag_rows(rows, f"{rk_dir}/tw_rank.json")
    tagged = [r for r in rows if r["vol5k"] and r["top100"]]  # 使用者要求：兩個標籤都要有
    kept = []
    for r in tagged:
        # 長期區間（§7.6）：250 天 60 分 K，跟 20 天的不重疊才加
        try:
            b60 = load(fetch(r["ysym"], "2y", "60m", RAW, tries=3, base_wait=15))
        except Exception as e:  # noqa: BLE001
            fails.append(f"{r['ysym']} 60 分 K（{e}）")
            b60 = None
        time.sleep(0.3)
        if not attach_zones(r, cache[r["ysym"]], b60):   # 上下 3 個寬度內都沒有密集區，這個打法很難有訊號
            continue
        kept.append(r)
    data["watch"] = sorted(kept, key=watch_key)
    pins = set(load_pool(f"{PAGE}/pins.txt"))
    for r in data["watch"]:
        if r["ysym"] in pins:
            r["pin"], r["miss"] = True, []
    data["watch"] += pin_rows(asof, f"{rk_dir}/tw_rank.json", {r["ysym"] for r in kept})
    prev = idx[-2].close if len(idx) > 1 else None
    nxt = next_weekday(asof)
    data["meta"] = {"asof": asof.isoformat(), "next": nxt.isoformat(), "next_wd": WEEK[nxt.weekday()],
                    "idx_close": idx[-1].close, "idx_prev": prev, "idx_chg": idx[-1].close / prev - 1 if prev else None,
                    "n_universe": len(universe), "n_scan": n_scan, "n_up": n_up, "n_cheap": n_cheap, "n_trap": n_trap, "n_surge": sum(1 for r in kept if r.get("surge")),
                    "n_rows": len(rows), "n_tagged": len(tagged),
                    "n_kept": len(kept), "cut": cut, "n_rank": len(table),
                    "min_up": MIN_UP, "n_lim": sum(1 for r in kept if r.get("lim")),
                    "n_hc": sum(1 for r in kept if r.get("hc") and not r.get("lim")),   # 收最高但沒漲停（漲停幾乎都收最高）
                    "updated": dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M")}
    build_page(data)
    print(f"{asof}：選股池 {len(universe)} 檔（抓到 {n_scan}），收漲 ≥{MIN_UP:.0%} {n_up} 檔，去掉 50 元以下 {n_cheap}、"
          f"套牢重 {n_trap} 檔後 {len(rows)} 檔，兩個標籤都有 {len(tagged)} 檔，附近有區 {len(kept)} 檔（漲停 {data['meta']['n_lim']}、收最高沒漲停 {data['meta']['n_hc']}、急漲股 {data['meta']['n_surge']} 檔）；"
          f"加權 {data['meta']['idx_chg']:+.2%}")
    for r in data["watch"][:15]:
        z = f"{r['zone'][0]}～{r['zone'][1]} 停 {r['stop']}" if r["zone"] else "－"
        print(f"  {r['sym']} {r.get('name') or ''} {r['chg']:+.1%} 收 {r['close']} 上方區 {z}"
              f"{' 漲停' if r.get('lim') else ''}{' 收最高' if r.get('hc') else ''}{' 急漲股' if r.get('surge') else ''}{' ≥5千張' if r['vol5k'] else ''}{' 週轉前100' if r['top100'] else ''}")
    if fails:
        print("抓不到：", "、".join(fails[:10]), f"等 {len(fails)} 檔" if len(fails) > 10 else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())

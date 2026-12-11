"""從 K 線截圖讀出每根 K 棒的高低點（只用標準函式庫）。

台指期沒有可以抓的資料來源（Yahoo 沒有、期交所被擋），只能靠使用者提供的看盤軟體截圖。
這支工具把截圖換成逐根讀值，讓對帳可以重跑。

限制：
- 只讀 8-bit、非交錯的 PNG（RGB／RGBA；手機截圖多半是這種）。JPEG 不行：先在別處轉成 PNG
  （例如 ImageMagick `convert 圖.jpg 圖.png`，轉出來的檔放暫存區，原檔照存），再用 --palette twsoft 讀。
- K 棒太細（實體和影線一樣寬）時只讀得到**高低點和紅綠**，讀不到開收。
- 讀出來的數字一律算「目測（像素換算）」；圖上有標示的數字要另外照抄、覆蓋。

價格校準：給兩個以上「像素列:價格」（通常用圖上的格線），分段線性換算。
K 棒位置：先找出每根 K 棒的中心，再用最小平方法擬合「第一根位置 + 間距」，缺的 K 棒也補得回來。

    # 先找格線在第幾列像素（灰色長橫線）
    python3 tools/chart_reader.py gridrows 截圖.png --x0 0 --x1 1120 --y0 700 --y1 1800

    # 逐根讀值（12/09 小台日夜盤那張；遮罩蓋掉標示框和關閉鈕）
    python3 tools/chart_reader.py bars knowledge/sources/2026-12-10_小台日夜盤5分K_使用者提供.png \\
        --grid 785.5:40000 1019.5:39500 1253:39000 1487:38500 1722:38000 \\
        --box 8,1129,770,1721 \\
        --mask 978,1100,860,928 --mask 1094,1121,893,926 --mask 80,224,1505,1572 \\
        --mask 82,114,1505,1546 --mask 1108,1175,780,850 --mask 1111,1129,770,789 \\
        --sessions 12:25x16 15:00x168

    # TradingView 截圖（12/10 CPI 夜的微型小那）：藍綠＝漲、紅＝跌；現價虛線用 --max-gap 排除；
    # 實體幾乎相連，用 --split-wide 切開黏在一起的 K 棒；21:30 那根被十字線蓋住，用圖上的標示值
    python3 tools/chart_reader.py bars knowledge/sources/2026-12-11_微型小那12-10CPI5分K_使用者提供.png \\
        --grid 1156:27000 1260:26750 1364:26500 1468:26250 --box 0,915,1000,1500 \\
        --palette tv --max-gap 3 --split-wide

    # JPEG 截圖（12/10 小台日盤，右邊價格軸被裁掉）：先轉 PNG；綠 K 偏淡、成交量柱半透明疊在 K 棒下段，
    # 用 --palette twsoft；--max-gap 15：均線橫穿 K 棒留下的空隙（最多約 12 像素）要接起來，
    # 均線暗邊的零星點（離 K 棒 24 像素以上）要排除；遮罩蓋掉最高價的標示框和連接線
    python3 tools/chart_reader.py bars 暫存/day.png \\
        --grid 771.5:40000 886.5:39800 1001.5:39600 1116:39400 1231:39200 1346:39000 1461:38800 1576:38600 1691:38400 \\
        --box 5,660,760,1689 --mask 21,165,848,918 --palette twsoft --max-gap 15 --sessions 08:45x59
"""

from __future__ import annotations

import argparse
import csv
import statistics as st
import struct
import sys
import zlib
from dataclasses import dataclass

PNG_SIG = b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------- PNG 讀寫

@dataclass
class Image:
    width: int
    height: int
    channels: int          # 3 = RGB、4 = RGBA
    rows: list             # 每列一個 bytes

    def pixel(self, x: int, y: int) -> tuple:
        r = self.rows[y]
        i = x * self.channels
        return r[i], r[i + 1], r[i + 2]


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _unfilter(raw: bytes, height: int, stride: int, bpp: int) -> list:
    rows = []
    prev = bytearray(stride)
    pos = 0
    for _ in range(height):
        ftype = raw[pos]
        line = bytearray(raw[pos + 1:pos + 1 + stride])
        pos += 1 + stride
        if ftype == 1:      # Sub
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif ftype == 2:    # Up
            line = bytearray((a + b) & 0xFF for a, b in zip(line, prev))
        elif ftype == 3:    # Average
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:    # Paeth
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                upleft = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(left, prev[i], upleft)) & 0xFF
        elif ftype != 0:
            raise ValueError(f"不認得的 PNG 濾波類型 {ftype}")
        rows.append(bytes(line))
        prev = line
    return rows


def read_png(path: str) -> Image:
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != PNG_SIG:
        raise ValueError(f"{path} 不是 PNG（JPEG 截圖請改存 PNG）")
    pos, idat, ihdr = 8, [], None
    while pos < len(data):
        (n, ctype) = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if ctype == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif ctype == b"IDAT":
            idat.append(body)
        elif ctype == b"IEND":
            break
    if ihdr is None:
        raise ValueError("PNG 缺少 IHDR")
    width, height, depth, color, _, _, interlace = ihdr
    if depth != 8 or color not in (2, 6) or interlace != 0:
        raise ValueError(f"只支援 8-bit、非交錯的 RGB／RGBA PNG（這張：depth={depth} color={color} interlace={interlace}）")
    channels = 3 if color == 2 else 4
    raw = zlib.decompress(b"".join(idat))
    return Image(width, height, channels, _unfilter(raw, height, width * channels, channels))


def write_png(path: str, width: int, height: int, rgb_rows: list, filters: list | None = None) -> None:
    """寫 RGB PNG（測試用；可以指定每一列的濾波類型，用來測讀檔）。"""
    bpp, stride = 3, width * 3
    out = bytearray()
    prev = bytes(stride)
    for y, row in enumerate(rgb_rows):
        row = bytes(row)
        f = filters[y] if filters else 0
        if f == 0:
            enc = row
        elif f == 1:
            enc = bytes((row[i] - (row[i - bpp] if i >= bpp else 0)) & 0xFF for i in range(stride))
        elif f == 2:
            enc = bytes((row[i] - prev[i]) & 0xFF for i in range(stride))
        elif f == 3:
            enc = bytes((row[i] - (((row[i - bpp] if i >= bpp else 0) + prev[i]) >> 1)) & 0xFF for i in range(stride))
        elif f == 4:
            enc = bytes((row[i] - _paeth(row[i - bpp] if i >= bpp else 0, prev[i],
                                         prev[i - bpp] if i >= bpp else 0)) & 0xFF for i in range(stride))
        else:
            raise ValueError(f)
        out.append(f)
        out += enc
        prev = row

    def chunk(t: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + t + body + struct.pack(">I", zlib.crc32(t + body) & 0xFFFFFFFF)

    with open(path, "wb") as fh:
        fh.write(PNG_SIG)
        fh.write(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)))
        fh.write(chunk(b"IDAT", zlib.compress(bytes(out))))
        fh.write(chunk(b"IEND", b""))


# ---------------------------------------------------------------- 讀 K 棒

def classify(rgb: tuple) -> str | None:
    """紅（R）＝收>開、綠（G）＝收<開、灰（N）＝平盤；其他顏色（均線、格線、背景）回 None。"""
    r, g, b = rgb
    if r >= 0x60 and r > 2.2 * g and r > 2.2 * b:
        return "R"
    if g >= 0x60 and g > 2.0 * r and g > 1.35 * b:
        return "G"
    if r >= 0x50 and abs(r - g) < 8 and abs(g - b) < 8:
        return "N"
    return None


def classify_tv(rgb: tuple) -> str | None:
    """TradingView 預設配色：藍綠（G）＝漲、紅（R）＝跌（跟台灣看盤軟體相反）。

    均線常用的純紅（綠、藍都很低）、黃、橘都不算；TradingView 沒有平盤灰。"""
    r, g, b = rgb
    if r >= 200 and 30 <= g <= 95 and 40 <= b <= 110:
        return "R"
    if r <= 45 and 110 <= g <= 185 and 95 <= b <= 170:
        return "G"
    return None


def classify_twsoft(rgb: tuple) -> str | None:
    """台灣配色、顏色偏淡（例如 JPEG 截圖轉成 PNG）：綠 K 約 (99,162,92)，classify 的「g > 2r」抓不到。

    另外，成交量柱（藍紫）半透明疊在 K 棒下段時，紅＋藍紫約 (149,69,82)、綠＋藍紫約 (101,157,118)，
    也算 K 棒。均線（橘約 (176,144,112)、青約 (112,160,160)、紫約 (144,128,160)）不算。
    不判平盤灰（格線是灰的）。均線的暗邊偶爾會被判成紅綠，讀值時要加 max_gap 排除零星點；
    max_gap 要大於均線橫穿 K 棒留下的空隙、小於零星點離 K 棒的距離（12/10 小台日盤那張用 15）。"""
    r, g, b = rgb
    if r >= 0x60 and r > 2.2 * g and r > 2.2 * b:
        return "R"
    if g >= 0x60 and g > 1.4 * r and g > 1.4 * b:
        return "G"
    if r >= 0x60 and r > 1.6 * g and r > 1.3 * b and b >= 0.9 * g:       # 紅＋藍紫（橘色均線的藍很低，排除）
        return "R"
    if g >= 0x60 and g > 1.25 * r and g > 1.15 * b and b >= 1.1 * r:     # 綠＋藍紫（青色均線的藍太高，排除）
        return "G"
    return None


PALETTES = {"tw": classify, "tv": classify_tv, "twsoft": classify_twsoft}


class PriceScale:
    """像素列 → 價格，分段線性（格線之間各自換算，容許圖上間距有一兩個像素的誤差）。"""

    def __init__(self, points: list):
        pts = sorted((float(y), float(p)) for y, p in points)
        if len(pts) < 2:
            raise ValueError("至少要兩個「像素列:價格」")
        self.pts = pts

    def price(self, y: float) -> float:
        pts = self.pts
        for (ya, pa), (yb, pb) in zip(pts, pts[1:]):
            if y <= yb or (yb, pb) == pts[-1]:
                return pa + (y - ya) * (pb - pa) / (yb - ya)
        raise AssertionError


def _masked(x: int, y: int, masks) -> bool:
    return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, x1, y0, y1 in masks)


def scan_columns(img: Image, box: tuple, masks=(), classify_fn=classify) -> dict:
    """box = (x0, x1, y0, y1)，含頭不含尾。回傳 {x: [(y, 顏色), ...]}。"""
    x0, x1, y0, y1 = box
    cols = {}
    for x in range(x0, x1):
        hits = []
        for y in range(y0, y1):
            if masks and _masked(x, y, masks):
                continue
            k = classify_fn(img.pixel(x, y))
            if k:
                hits.append((y, k))
        if hits:
            cols[x] = hits
    return cols


def candle_centers(cols: dict, split_wide: bool = False) -> list:
    """相鄰的有色欄位併成一根，回傳每根的中心（用像素數加權）。

    split_wide：K 棒實體之間幾乎沒有空隙（例如 TradingView）時，相鄰兩三根會黏成一塊；
    比一般寬度（中位數）寬 1.6 倍以上的塊，照寬度平均切成幾根；不到一般寬度一半的碎塊
    （現價虛線的點、標示的邊）不當成 K 棒中心（它們的像素還在，讀高低點時用 max_gap 排除）。"""
    xs = sorted(cols)
    if not xs:
        return []
    groups, cur = [], [xs[0]]
    for x in xs[1:]:
        if x - cur[-1] <= 1:
            cur.append(x)
        else:
            groups.append(cur)
            cur = [x]
    groups.append(cur)
    if split_wide and len(groups) >= 3:
        w0 = st.median(len(g) for g in groups)
        split = []
        for g in groups:
            k = round(len(g) / w0)
            if len(g) < 0.5 * w0:
                continue
            if len(g) >= 1.6 * w0 and k >= 2:
                size = len(g) / k
                split += [g[int(round(j * size)):int(round((j + 1) * size))] for j in range(k)]
            else:
                split.append(g)
        groups = [g for g in split if g]
    out = []
    for g in groups:
        tot = sum(len(cols[x]) for x in g)
        out.append(sum(len(cols[x]) * x for x in g) / tot)
    return out


def _lsq(centers: list, a: float, p: float, iters: int = 10) -> tuple:
    for _ in range(iters):
        idx = [round((c - a) / p) for c in centers]
        n, si, sx = len(centers), sum(idx), sum(centers)
        sii = sum(i * i for i in idx)
        six = sum(i * c for i, c in zip(idx, centers))
        den = n * sii - si * si
        if den == 0:
            break
        p = (n * six - si * sx) / den
        a = (sx - p * si) / n
    return a, p


def fit_pitch(centers: list, pitch: float | None = None) -> tuple:
    """最小平方法擬合 x = a + p·i。回傳 (a, p, 每個中心的編號, 最大殘差)。

    間距只要差 1%，一百多根之後編號就會錯一兩根（擬合會收斂到錯的答案），
    所以先用前 8 根擬合，再每次把範圍加倍，邊擴大邊修正。
    """
    if len(centers) < 3:
        raise ValueError("K 棒太少，沒辦法擬合間距")
    if pitch is None:
        pitch = st.median(b - a for a, b in zip(centers, centers[1:]))
    a, p = centers[0], pitch
    k = min(len(centers), 8)
    while True:
        a, p = _lsq(centers[:k], a, p)
        if k == len(centers):
            break
        k = min(len(centers), k * 2)
    idx = [round((c - a) / p) for c in centers]
    resid = max(abs(c - (a + p * i)) for c, i in zip(centers, idx))
    return a, p, idx, resid


def _longest_run(pts: list, max_gap: int) -> list:
    """只留最長的一段垂直連續像素（相鄰兩點差距 ≤ max_gap）：排除現價虛線、標示這類零星的點。"""
    ys = sorted({y for y, _ in pts})
    runs, run = [], [ys[0]]
    for y in ys[1:]:
        if y - run[-1] <= max_gap:
            run.append(y)
        else:
            runs.append(run)
            run = [y]
    runs.append(run)
    best = max(runs, key=lambda r: (r[-1] - r[0], len(r)))
    return [(y, k) for y, k in pts if best[0] <= y <= best[-1]]


def read_bars(img: Image, scale: PriceScale, box: tuple, masks=(), pitch: float | None = None,
              window: int = 2, palette: str = "tw", max_gap: int | None = None,
              split_wide: bool = False) -> dict:
    """逐根讀高低點。回傳 {a, p, resid, bars:[{i, x, high, low, color, ytop, ybot}]}；讀不到的那根 high/low = None。

    palette：tw＝台灣看盤軟體（R＝收>開）；tv＝TradingView（G＝漲、R＝跌）；
    twsoft＝台灣配色但顏色偏淡、成交量柱半透明疊在 K 棒上（見 classify_twsoft）。
    max_gap：每根只取最長的垂直連續段（見 _longest_run）；省略就取全部像素的最高、最低。"""
    cols = scan_columns(img, box, masks, PALETTES[palette])
    centers = candle_centers(cols, split_wide)
    a, p, idx, resid = fit_pitch(centers, pitch)
    n = max(idx) + 1
    bars = []
    for i in range(n):
        xc = a + p * i
        xi = int(round(xc))
        pts = [h for x in range(xi - window, xi + window + 1) for h in cols.get(x, [])]
        if pts and max_gap is not None:
            pts = _longest_run(pts, max_gap)
        if not pts:
            bars.append(dict(i=i, x=round(xc, 1), high=None, low=None, color=None, ytop=None, ybot=None))
            continue
        ytop = min(y for y, _ in pts)
        ybot = max(y for y, _ in pts)
        nr = sum(1 for _, k in pts if k == "R")
        ng = sum(1 for _, k in pts if k == "G")
        nn = len(pts) - nr - ng
        color = ("R" if nr >= ng else "G") if nr + ng > nn else "N"
        bars.append(dict(i=i, x=round(xc, 1), high=round(scale.price(ytop), 1), low=round(scale.price(ybot), 1),
                         color=color, ytop=ytop, ybot=ybot))
    return dict(a=a, p=p, resid=resid, bars=bars)


def session_times(specs: list, interval: int = 5) -> list:
    """["12:25x16", "15:00x168"] → 每根 K 棒的開始時間（跨午夜自動換日不處理，只給 HH:MM）。"""
    out = []
    for spec in specs:
        start, count = spec.split("x")
        hh, mm = (int(v) for v in start.split(":"))
        m0 = hh * 60 + mm
        for k in range(int(count)):
            m = (m0 + k * interval) % (24 * 60)
            out.append(f"{m // 60:02d}:{m % 60:02d}")
    return out


def gray_rows(img: Image, box: tuple, min_run: float = 0.5) -> list:
    """找格線：box 範圍內，灰色像素佔比超過 min_run 的列。"""
    x0, x1, y0, y1 = box
    out = []
    for y in range(y0, y1):
        cnt = 0
        for x in range(x0, x1):
            r, g, b = img.pixel(x, y)
            if abs(r - g) < 18 and abs(g - b) < 18 and 45 < r < 140:
                cnt += 1
        if cnt >= min_run * (x1 - x0):
            out.append((y, cnt))
    return out


# ---------------------------------------------------------------- CLI

def _box(s: str) -> tuple:
    v = tuple(int(t) for t in s.split(","))
    if len(v) != 4:
        raise argparse.ArgumentTypeError("格式：x0,x1,y0,y1")
    return v


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="K 線截圖讀值（PNG，只用標準函式庫）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gridrows", help="找格線所在的像素列")
    g.add_argument("png")
    g.add_argument("--x0", type=int, default=0)
    g.add_argument("--x1", type=int)
    g.add_argument("--y0", type=int, default=0)
    g.add_argument("--y1", type=int)

    b = sub.add_parser("bars", help="逐根讀高低點")
    b.add_argument("png")
    b.add_argument("--grid", nargs="+", required=True, help="像素列:價格，例如 785.5:40000 1722:38000")
    b.add_argument("--box", type=_box, required=True, help="K 棒區域 x0,x1,y0,y1（含頭不含尾）")
    b.add_argument("--mask", type=_box, action="append", default=[], help="要忽略的區域（標示框、按鈕），可重複")
    b.add_argument("--pitch", type=float, help="K 棒間距（像素）的初始猜測，省略就自動估")
    b.add_argument("--sessions", nargs="*", default=[], help="每段的開始時間x根數，例如 12:25x16 15:00x168")
    b.add_argument("--interval", type=int, default=5, help="K 棒週期（分鐘）")
    b.add_argument("--out", help="輸出 CSV；省略就印在螢幕上")
    b.add_argument("--palette", choices=sorted(PALETTES), default="tw",
                   help="tw＝台灣看盤軟體（紅＝收>開）；tv＝TradingView（藍綠＝漲、紅＝跌，純紅均線不算）；"
                        "twsoft＝台灣配色但顏色偏淡（JPEG 轉檔），成交量柱半透明疊在 K 棒上也讀得到（要配 --max-gap）")
    b.add_argument("--max-gap", type=int, help="每根只取最長的垂直連續段（容許的空隙像素），排除現價虛線等零星點")
    b.add_argument("--split-wide", action="store_true",
                   help="K 棒黏在一起時照寬度切開；不到一般寬度一半的碎塊不算 K 棒")

    args = ap.parse_args(argv)
    img = read_png(args.png)
    if args.cmd == "gridrows":
        box = (args.x0, args.x1 or img.width, args.y0, args.y1 or img.height)
        for y, cnt in gray_rows(img, box):
            print(y, cnt)
        return 0

    scale = PriceScale([tuple(float(t) for t in s.split(":")) for s in args.grid])
    res = read_bars(img, scale, args.box, args.mask, args.pitch, palette=args.palette,
                    max_gap=args.max_gap, split_wide=args.split_wide)
    bars = res["bars"]
    times = session_times(args.sessions, args.interval) if args.sessions else []
    if times and len(times) != len(bars):
        print(f"警告：--sessions 共 {len(times)} 根，但圖上讀到 {len(bars)} 根；時間欄留空", file=sys.stderr)
        times = []
    print(f"第一根 x={res['a']:.2f}、間距 {res['p']:.4f} 像素、最大殘差 {res['resid']:.2f}、共 {len(bars)} 根",
          file=sys.stderr)
    missing = [bar["i"] for bar in bars if bar["high"] is None]
    if missing:
        print(f"讀不到的 K 棒（可能被游標線或標示蓋住）：{missing}", file=sys.stderr)

    fh = open(args.out, "w", encoding="utf-8", newline="") if args.out else sys.stdout
    w = csv.writer(fh)
    w.writerow(["bar", "time", "x", "high", "low", "color", "ytop", "ybot"])
    for bar in bars:
        w.writerow([bar["i"], times[bar["i"]] if times else "", bar["x"], bar["high"], bar["low"],
                    bar["color"], bar["ytop"], bar["ybot"]])
    if args.out:
        fh.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

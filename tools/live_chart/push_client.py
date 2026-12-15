"""把券商 API 收到的 NQ 即時成交推給看盤工具（給各家券商轉接程式 import 用；只用標準函式庫）。

    from push_client import NQPusher
    pusher = NQPusher(source="群益", contract="NQH7")   # contract 只是顯示用
    # 券商 API 每來一筆成交就呼叫：
    pusher.tick(price=26390.25, volume=1, ts=None)      # ts=None 用現在時間；券商有給成交時間就傳 epoch 秒
    # 也可以直接推 1 分 K：pusher.bar(ts, o, h, l, c, v)

內部每 0.5 秒批次送一次到 http://127.0.0.1:8765/api/push/nq，看盤工具沒開也不會讓券商程式當掉。
"""

from __future__ import annotations

import json
import threading
import time
import urllib.request


class NQPusher:
    def __init__(self, source: str = "券商", contract: str = "",
                 url: str = "http://127.0.0.1:8765/api/push/nq", interval: float = 0.5):
        self.source, self.contract, self.url, self.interval = source, contract, url, interval
        self._ticks: list[dict] = []
        self._bars: list[dict] = []
        self._lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    def tick(self, price: float, volume: float = 0, ts: float | None = None) -> None:
        with self._lock:
            self._ticks.append({"t": ts if ts is not None else time.time(), "p": float(price), "v": float(volume)})

    def bar(self, ts: float, o: float, h: float, l: float, c: float, v: float = 0) -> None:
        with self._lock:
            self._bars.append({"t": ts, "o": o, "h": h, "l": l, "c": c, "v": v})

    def flush(self) -> bool:
        with self._lock:
            ticks, bars, self._ticks, self._bars = self._ticks, self._bars, [], []
        if not ticks and not bars:
            return True
        body = json.dumps({"source": self.source, "contract": self.contract, "ticks": ticks, "bars": bars}).encode()
        try:
            req = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=3).read()
            return True
        except OSError:
            with self._lock:  # 看盤工具沒開：留著下次再送（最多留 2 萬筆）
                self._ticks = (ticks + self._ticks)[-20000:]
                self._bars = (bars + self._bars)[-2000:]
            return False

    def _loop(self):
        while True:
            time.sleep(self.interval)
            self.flush()

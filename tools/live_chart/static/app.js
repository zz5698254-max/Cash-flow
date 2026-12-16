/* NQ × 台指期 即時看盤（前端）
 * 時間：伺服器給 epoch 秒；分 K 加 8 小時讓圖表（以 UTC 顯示）直接顯示台北時間，日／週 K 是日期 00:00 UTC。
 * 對齊：兩張圖都放一條「時間軸序列」（兩盤時間的聯集，只有時間沒有值），所以同一個位置就是同一個時間，
 *       再同步可見範圍和十字線。
 */
(() => {
  'use strict';
  const LWC = window.LightweightCharts;
  const TPE = 8 * 3600;
  const INTRADAY = { jb: 60, '15m': 900, '60m': 3600, '240m': 14400 };
  const TF_NAME = { jb: '江波', '15m': '15分', '60m': '小時', '240m': '四小時', '1d': '日', '1wk': '週' };
  const MA_DAILY = [[5, '週'], [20, '月'], [60, '季'], [120, '半年'], [240, '年']];
  const MA_TREND = [[10, '10'], [20, '20'], [30, '30'], [40, '40']];
  const MA_COLORS = ['#facc15', '#38bdf8', '#e879f9', '#fb923c', '#a3e635'];
  const EV_COLORS = { FOMC: '#f97316', CPI: '#eab308', '非農': '#a855f7', '央行': '#06b6d4', PCE: '#84cc16', GDP: '#14b8a6' };
  const SPEC = {
    NQ: { tick: 0.25, digits: 2, title: 'NQ 小那' },
    TX: { tick: 1, digits: 0, title: '台指期' },
  };
  const LS = (k, v) => v === undefined ? JSON.parse(localStorage.getItem('lc.' + k) || 'null')
    : localStorage.setItem('lc.' + k, JSON.stringify(v));

  const state = {
    tf: LS('tf') || '15m',
    txmode: LS('txmode') || 'day',
    jb: LS('jb') || { NQ: 20, TX: 30 },
    data: null,
    union: [],
    events: [],
    drawings: { NQ: { lines: [], grids: [] }, TX: { lines: [], grids: [] } },
    freshTf: true,
  };

  const $ = (s, el = document) => el.querySelector(s);
  const fmt = (v, d) => v == null || isNaN(v) ? '—' : Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  const pad = n => String(n).padStart(2, '0');
  const utcStr = (t, withTime) => {
    const d = new Date(t * 1000);
    const s = `${d.getUTCFullYear()}/${pad(d.getUTCMonth() + 1)}/${pad(d.getUTCDate())}`;
    return withTime ? `${s} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}` : s;
  };
  const tpeStr = ts => utcStr(ts + TPE, true);
  const uid = () => Math.random().toString(36).slice(2, 9);

  // ================================================================ 圖表窗格
  class Pane {
    constructor(key) {
      this.key = key;
      this.spec = SPEC[key];
      this.root = $('#pane-' + key);
      this.el = $('.chart', this.root);
      this.legend = $('.legend', this.root);
      this.tools = $('.tools', this.root);
      this.bars = [];
      this.byTime = new Map();
      this.priceLines = [];   // [{line, ref}]
      this.chart = LWC.createChart(this.el, {
        autoSize: true,
        layout: { background: { color: '#0f1218' }, textColor: '#aab3c0', fontSize: 11 },
        grid: { vertLines: { color: '#1a2029' }, horzLines: { color: '#1a2029' } },
        rightPriceScale: { borderColor: '#262d38', minimumWidth: 86, scaleMargins: { top: 0.08, bottom: 0.24 } },
        timeScale: { borderColor: '#262d38', rightOffset: 6, barSpacing: 7, timeVisible: true, secondsVisible: false },
        crosshair: { mode: LWC.CrosshairMode.Normal },
        localization: { locale: 'zh-TW', timeFormatter: t => utcStr(t, state.tf in INTRADAY) },
      });
      const pf = { type: 'price', precision: this.spec.digits, minMove: this.spec.tick };
      this.candles = this.chart.addCandlestickSeries({
        upColor: '#ef4444', downColor: '#22c55e', borderUpColor: '#ef4444', borderDownColor: '#22c55e',
        wickUpColor: '#ef4444', wickDownColor: '#22c55e', priceFormat: pf,
      });
      this.volume = this.chart.addHistogramSeries({ priceScaleId: 'vol', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false });
      this.chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
      this.timeline = this.chart.addLineSeries({ visible: false, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false });
      this.mas = MA_COLORS.map(color => this.chart.addLineSeries({
        color, lineWidth: 1, priceFormat: pf, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false,
      }));
      this.zz = this.chart.addLineSeries({ color: '#f8fafc', lineWidth: 2, priceFormat: pf, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false });
      this.maVals = [];
      this.mode = null;  // 'line' | 'gridA' | 'gridB'
      this.pendingA = null;
      this.buildTools();
      this.bindDrawing();
    }

    shift(t) { return state.tf in INTRADAY ? t + TPE : t; }

    setData(feed, tf) {
      const raw = feed.bars || [];
      this.feed = feed;
      this.bars = raw.map(b => ({ time: this.shift(b.t), open: b.o, high: b.h, low: b.l, close: b.c, v: b.v }));
      this.byTime = new Map(this.bars.map((b, i) => [b.time, i]));
      this.candles.setData(this.bars.map(({ time, open, high, low, close }) => ({ time, open, high, low, close })));
      this.volume.setData(this.bars.map(b => ({ time: b.time, value: b.v, color: b.close >= b.open ? 'rgba(239,68,68,.45)' : 'rgba(34,197,94,.45)' })));
      this.timeline.setData(state.union.map(time => ({ time })));
      // 均線：只有日 K 用週／月／季／半年／年（5/20/60/120/240），其他週期一律 10/20/30/40 根
      const defs = tf === '1d' ? MA_DAILY : MA_TREND;
      const closes = this.bars.map(b => b.close);
      this.maVals = [];
      this.mas.forEach((s, i) => {
        if (i >= defs.length) { s.setData([]); s.applyOptions({ visible: false }); return; }
        const n = defs[i][0];
        const vals = sma(closes, n);
        this.maVals.push({ label: defs[i][1], n, vals, color: MA_COLORS[i] });
        s.applyOptions({ visible: true });
        s.setData(this.bars.map((b, j) => vals[j] == null ? { time: b.time } : { time: b.time, value: vals[j] }));
      });
      this.zz.setData(tf === 'jb' && feed.zz ? feed.zz.map(p => ({ time: this.shift(p.t), value: p.p })) : []);
      this.applyMarkers();
      this.renderLines();
      this.updateLegend(null);
    }

    applyMarkers() {
      const tf = state.tf, bars = this.bars;
      if (!bars.length) { this.candles.setMarkers([]); return; }
      const byBar = new Map();
      for (const ev of state.events) {
        let target;
        if (tf in INTRADAY) target = ev.ts + TPE;
        else {
          const d = new Date((ev.ts + TPE) * 1000);  // 事件的台北日期
          let day = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) / 1000;
          if (tf === '1wk') day -= ((d.getUTCDay() + 6) % 7) * 86400;
          target = day;
        }
        const dur = INTRADAY[tf] || 0;
        // 找包含事件的那根，休市時就放下一根（最多 4 天內）
        let lo = 0, hi = bars.length - 1, idx = -1;
        while (lo <= hi) { const m = (lo + hi) >> 1; if (dur ? bars[m].time + dur > target : bars[m].time >= target) { idx = m; hi = m - 1; } else lo = m + 1; }
        if (idx < 0) continue;
        if (bars[idx].time - target > 4 * 86400) continue;
        const k = bars[idx].time;
        if (!byBar.has(k)) byBar.set(k, []);
        byBar.get(k).push(ev);
      }
      const markers = [...byBar.entries()].sort((a, b) => a[0] - b[0]).map(([time, evs]) => ({
        time, position: 'aboveBar', shape: 'arrowDown',
        color: EV_COLORS[evs[0].kind] || '#94a3b8',
        text: [...new Set(evs.map(e => e.kind))].join('/'),
      }));
      this.candles.setMarkers(markers);
    }

    updateLegend(time) {
      const f = this.feed || {}, meta = f.meta || {}, d = this.spec.digits;
      let i = time != null && this.byTime.has(time) ? this.byTime.get(time) : this.bars.length - 1;
      const b = this.bars[i], p = this.bars[i - 1];
      let html = `<div class="name">${this.spec.title}　<span class="meta">${meta.name || ''} ${meta.symbol ? '(' + meta.symbol + ')' : ''}　${TF_NAME[state.tf]}${this.key === 'TX' && !(state.tf in INTRADAY) ? (state.txmode === 'full' ? '・全盤' : '・日盤') : ''}</span></div>`;
      if (b) {
        const chg = p ? b.close - p.close : 0, cls = chg >= 0 ? 'up' : 'down';
        html += `<div>${utcStr(b.time, state.tf in INTRADAY)}　開 ${fmt(b.open, d)} 高 ${fmt(b.high, d)} 低 ${fmt(b.low, d)} 收 <span class="${cls}">${fmt(b.close, d)} (${chg >= 0 ? '+' : ''}${fmt(chg, d)})</span>　量 ${fmt(b.v, 0)}</div>`;
        html += '<div class="ma">' + this.maVals.map(m => `<span style="color:${m.color}">MA${m.label}${/\d/.test(m.label) ? '' : '(' + m.n + ')'} ${fmt(m.vals[i], d)}</span>`).join('') + '</div>';
      } else html += '<div class="meta">（還沒有資料）</div>';
      const notes = [];
      if (this.key === 'NQ') {
        if (meta.realtime) {
          const rt = meta.realtime, d = new Date((rt.time + TPE) * 1000);
          notes.push(`<span class="live">● 即時</span> 最新成交 ${tpeStr(rt.time)}:${pad(d.getUTCSeconds())}`);
        } else if (meta.time) notes.push('Yahoo 最新成交 ' + tpeStr(meta.time));
        notes.push(meta.delayed_note || 'Yahoo CME 行情延遲約 10 分鐘');
      } else {
        if (meta.updated) notes.push('期交所 MIS 更新 ' + tpeStr(meta.updated));
        if (f.status && f.status !== '完成') notes.push(f.status);
      }
      html += `<div class="meta">${notes.join('　')}</div>`;
      if (f.error) html += `<div class="err">${f.error}</div>`;
      if (meta.warning) html += `<div class="err">${meta.warning}</div>`;
      this.legend.innerHTML = html;
    }

    // ------------------------------------------------ 繪圖：水平虛線＋等差區間（各週期共用）
    levels() {
      const dr = state.drawings[this.key], out = [];
      dr.lines.forEach(l => out.push({ price: l.price, kind: 'line', id: l.id, title: '' }));
      dr.grids.forEach(g => gridLevels(g).forEach(x => out.push({ ...x, kind: 'grid', id: g.id })));
      return out;
    }

    renderLines() {
      this.priceLines.forEach(p => this.candles.removePriceLine(p));
      this.priceLines = this.levels().map(lv => this.candles.createPriceLine({
        price: lv.price,
        color: lv.kind === 'line' ? '#3b82f6' : (lv.role === 'ext' ? 'rgba(245,158,11,.7)' : '#f59e0b'),
        lineWidth: lv.kind === 'grid' && lv.role !== 'ext' ? 2 : 1,
        lineStyle: lv.kind === 'grid' && lv.role !== 'ext' ? LWC.LineStyle.LargeDashed : LWC.LineStyle.Dashed,
        axisLabelVisible: true,
        title: lv.title,
      }));
    }

    round(p) { const t = this.spec.tick; return Math.round(p / t) * t; }

    hit(y) {
      let best = null, bestD = 6;
      for (const lv of this.levels()) {
        const c = this.candles.priceToCoordinate(lv.price);
        if (c == null) continue;
        const dist = Math.abs(c - y);
        if (dist <= bestD) { bestD = dist; best = lv; }
      }
      return best;
    }

    bindDrawing() {
      const el = this.el;
      const yOf = e => e.clientY - el.getBoundingClientRect().top;
      const inPlot = e => e.clientX - el.getBoundingClientRect().left < el.clientWidth - this.chart.priceScale('right').width();
      let drag = null;
      el.addEventListener('mousedown', e => {
        if (e.button !== 0 || this.mode) return;
        const lv = this.hit(yOf(e));
        if (!lv) return;
        e.stopPropagation(); e.preventDefault();
        const dr = state.drawings[this.key];
        const obj = lv.kind === 'line' ? dr.lines.find(l => l.id === lv.id) : dr.grids.find(g => g.id === lv.id);
        drag = { lv, obj, start: this.candles.coordinateToPrice(yOf(e)), orig: { ...obj } };
        this.chart.applyOptions({ handleScroll: false, handleScale: false });
      }, true);
      window.addEventListener('mousemove', e => {
        if (!drag) {
          if (e.target.closest && e.target.closest('.chart') === el && !this.mode)
            el.style.cursor = inPlot(e) && this.hit(yOf(e)) ? 'ns-resize' : '';
          return;
        }
        const p = this.candles.coordinateToPrice(yOf(e));
        if (p == null) return;
        const { lv, obj, orig } = drag;
        if (lv.kind === 'line') obj.price = this.round(p);
        else if (lv.role === 'a') obj.a = this.round(p);
        else if (lv.role === 'b') obj.b = this.round(p);
        else { const dlt = this.round(p - drag.start); obj.a = orig.a + dlt; obj.b = orig.b + dlt; }
        this.renderLines();
      });
      window.addEventListener('mouseup', () => {
        if (!drag) return;
        drag = null;
        this.chart.applyOptions({ handleScroll: true, handleScale: true });
        saveDrawings();
      });
      this.chart.subscribeClick(param => {
        if (!this.mode || !param.point) return;
        const p = this.round(this.candles.coordinateToPrice(param.point.y));
        const dr = state.drawings[this.key];
        if (this.mode === 'line') { dr.lines.push({ id: uid(), price: p }); this.setMode(null); }
        else if (this.mode === 'gridA') { this.pendingA = p; this.setMode('gridB'); return; }
        else if (this.mode === 'gridB') {
          if (p !== this.pendingA) dr.grids.push({ id: uid(), a: this.pendingA, b: p });
          this.setMode(null);
        }
        saveDrawings();
      });
    }

    setMode(m) {
      this.mode = m;
      if (m !== 'gridB') this.pendingA = m === 'gridA' ? null : this.pendingA;
      this.el.style.cursor = m ? 'crosshair' : '';
      $('.b-line', this.tools).classList.toggle('on', m === 'line');
      $('.b-grid', this.tools).classList.toggle('on', m === 'gridA' || m === 'gridB');
      $('.mode-hint', this.tools).textContent =
        m === 'line' ? '在圖上點一下放水平線' : m === 'gridA' ? '點第一個價位（A）' : m === 'gridB' ? `A = ${fmt(this.pendingA, this.spec.digits)}，再點第二個價位（B）` : '';
    }

    buildTools() {
      const step = this.spec.tick;
      this.tools.innerHTML = `
        <h4>${this.spec.title}・繪圖（所有週期共用）</h4>
        <div class="row"><button class="b-line">＋水平虛線</button><input class="in-line" type="number" step="${step}" placeholder="價位"><button class="add-line">加</button></div>
        <div class="row"><button class="b-grid">等差區間</button><span class="hint">點兩個價位，或輸入</span></div>
        <div class="row"><input class="in-a" type="number" step="${step}" placeholder="A"><input class="in-b" type="number" step="${step}" placeholder="B"><button class="add-grid">畫</button></div>
        <div class="hint mode-hint"></div>
        <div class="hint">兩價差 = 一格，A、B 以外上下各延伸 5 條。線可以直接拖；拖 A 或 B 改格距，拖延伸線整組平移。Esc 取消。</div>
        <ul class="list"></ul>`;
      $('.b-line', this.tools).onclick = () => this.setMode(this.mode === 'line' ? null : 'line');
      $('.b-grid', this.tools).onclick = () => this.setMode(this.mode && this.mode.startsWith('grid') ? null : 'gridA');
      const addLine = () => {
        const v = parseFloat($('.in-line', this.tools).value);
        if (isNaN(v)) return;
        state.drawings[this.key].lines.push({ id: uid(), price: this.round(v) });
        $('.in-line', this.tools).value = '';
        saveDrawings();
      };
      $('.add-line', this.tools).onclick = addLine;
      $('.in-line', this.tools).onkeydown = e => { if (e.key === 'Enter') addLine(); };
      const addGrid = () => {
        const a = parseFloat($('.in-a', this.tools).value), b = parseFloat($('.in-b', this.tools).value);
        if (isNaN(a) || isNaN(b) || a === b) return;
        state.drawings[this.key].grids.push({ id: uid(), a: this.round(a), b: this.round(b) });
        $('.in-a', this.tools).value = $('.in-b', this.tools).value = '';
        saveDrawings();
      };
      $('.add-grid', this.tools).onclick = addGrid;
      $('.in-b', this.tools).onkeydown = e => { if (e.key === 'Enter') addGrid(); };
    }

    renderList() {
      const ul = $('.list', this.tools), dr = state.drawings[this.key], st = this.spec.tick, d = this.spec.digits;
      ul.innerHTML = '';
      const sortedLines = [...dr.lines].sort((a, b) => b.price - a.price);
      for (const g of dr.grids) {
        const li = document.createElement('li');
        li.className = 'grid';
        li.innerHTML = `<span class="tag"></span>A<input type="number" step="${st}" value="${g.a}">B<input type="number" step="${st}" value="${g.b}"><button class="x" title="刪除">✕</button>
          <span class="step">格距 ${fmt(Math.abs(g.a - g.b), d)}　${fmt(Math.min(g.a, g.b) - 5 * Math.abs(g.a - g.b), d)} ～ ${fmt(Math.max(g.a, g.b) + 5 * Math.abs(g.a - g.b), d)}</span>`;
        const [ia, ib] = li.querySelectorAll('input');
        const upd = () => { const a = parseFloat(ia.value), b = parseFloat(ib.value); if (!isNaN(a) && !isNaN(b) && a !== b) { g.a = this.round(a); g.b = this.round(b); saveDrawings(); } };
        ia.onchange = ib.onchange = upd;
        li.querySelector('.x').onclick = () => { dr.grids = dr.grids.filter(x => x !== g); saveDrawings(); };
        li.style.flexWrap = 'wrap';
        ul.appendChild(li);
      }
      for (const l of sortedLines) {
        const li = document.createElement('li');
        li.innerHTML = `<span class="tag"></span>水平線<input type="number" step="${st}" value="${l.price}"><button class="x" title="刪除">✕</button>`;
        const inp = li.querySelector('input');
        inp.onchange = () => { const v = parseFloat(inp.value); if (!isNaN(v)) { l.price = this.round(v); saveDrawings(); } };
        li.querySelector('.x').onclick = () => { dr.lines = dr.lines.filter(x => x !== l); saveDrawings(); };
        ul.appendChild(li);
      }
    }
  }

  function gridLevels(g) {
    const lo = Math.min(g.a, g.b), hi = Math.max(g.a, g.b), step = hi - lo, out = [];
    if (!(step > 0)) return out;
    for (let k = 5; k >= 1; k--) out.push({ price: hi + k * step, role: 'ext', title: '上' + k });
    out.push({ price: g.a, role: 'a', title: 'A' });
    out.push({ price: g.b, role: 'b', title: 'B' });
    for (let k = 1; k <= 5; k++) out.push({ price: lo - k * step, role: 'ext', title: '下' + k });
    return out;
  }

  function sma(values, n) {
    const out = new Array(values.length).fill(null);
    let s = 0;
    for (let i = 0; i < values.length; i++) {
      s += values[i];
      if (i >= n) s -= values[i - n];
      if (i >= n - 1) out[i] = s / n;
    }
    return out;
  }

  const panes = { NQ: new Pane('NQ'), TX: new Pane('TX') };
  const list = [panes.NQ, panes.TX];

  // ================================================================ 同步（範圍、十字線）
  let syncing = false;
  for (const a of list) {
    const b = a === panes.NQ ? panes.TX : panes.NQ;
    a.chart.timeScale().subscribeVisibleLogicalRangeChange(r => {
      if (syncing || !r) return;
      syncing = true; b.chart.timeScale().setVisibleLogicalRange(r); syncing = false;
    });
    a.chart.subscribeCrosshairMove(p => {
      a.updateLegend(p.time ?? null);
      if (syncing) return;
      syncing = true;
      if (p.time == null || !p.point) { b.chart.clearCrosshairPosition(); b.updateLegend(null); }
      else {
        const i = b.byTime.get(p.time);
        const price = i != null ? b.bars[i].close : (b.bars.length ? b.bars[b.bars.length - 1].close : 0);
        try { b.chart.setCrosshairPosition(price, p.time, b.candles); } catch (_) { /* 沒有這個時間 */ }
        b.updateLegend(p.time);
      }
      syncing = false;
    });
  }

  // ================================================================ 資料
  let inflight = false, timer = null;
  async function poll() {
    clearTimeout(timer);
    if (inflight) return;
    inflight = true;
    const tf = state.tf;
    try {
      const q = new URLSearchParams({ tf, txmode: state.txmode, jbnq: state.jb.NQ, jbtx: state.jb.TX });
      const r = await fetch('/api/chart?' + q);
      const data = await r.json();
      if (tf === state.tf && !data.error) apply(data);
    } catch (e) {
      panes.NQ.legend.insertAdjacentHTML('beforeend', `<div class="err">連不到本機伺服器：${e}</div>`);
    } finally {
      inflight = false;
      timer = setTimeout(poll, tf === 'jb' || tf === '15m' ? 3000 : 6000);
    }
  }

  function apply(data) {
    const ts = panes.NQ.chart.timeScale();
    const before = ts.getVisibleLogicalRange();
    const oldLen = state.union.length;
    const sh = t => state.tf in INTRADAY ? t + TPE : t;
    const set = new Set();
    for (const k of ['nq', 'tx']) for (const b of data[k].bars) set.add(sh(b.t));
    state.union = [...set].sort((a, b) => a - b);
    list.forEach(p => p.chart.applyOptions({ timeScale: { timeVisible: state.tf in INTRADAY } }));
    panes.NQ.setData(data.nq, data.tf);
    panes.TX.setData(data.tx, data.tf);
    const n = state.union.length;
    syncing = true;
    let r;
    if (state.freshTf || !before) { r = { from: n - 160, to: n + 6 }; state.freshTf = false; }
    else if (before.to >= oldLen - 3) r = { from: before.from + (n - oldLen), to: before.to + (n - oldLen) };
    else r = before;
    list.forEach(p => p.chart.timeScale().setVisibleLogicalRange(r));
    syncing = false;
  }

  // ================================================================ 繪圖存檔（存在本機伺服器 data/live/drawings.json）
  let saveTimer = null;
  function saveDrawings() {
    list.forEach(p => { p.renderLines(); p.renderList(); });
    LS('drawings', state.drawings);
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => fetch('/api/drawings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(state.drawings) }), 300);
  }
  async function loadDrawings() {
    let d = null;
    try { d = await (await fetch('/api/drawings')).json(); } catch (_) { }
    if (!d || !d.NQ) d = LS('drawings');
    if (d && d.NQ && d.TX) state.drawings = d;
    list.forEach(p => { p.renderLines(); p.renderList(); });
  }
  document.addEventListener('keydown', e => { if (e.key === 'Escape') list.forEach(p => p.setMode(null)); });

  // ================================================================ 事件
  let evTimer = null;
  async function loadEvents() {
    clearTimeout(evTimer);
    try {
      const d = await (await fetch('/api/events')).json();
      state.events = d.events || [];
      const notes = [];
      if (d.errors && d.errors.length) notes.push('抓取失敗：' + d.errors.join('；'));
      notes.push('FOMC、台灣央行理監事會：自動從官網抓（央行只有已開過的會，下一次請自己新增）。');
      notes.push(d.bls ? 'CPI／非農：從 BLS 自動抓。' : 'CPI／非農：BLS 擋程式抓取，請在上面手動新增；或啟動前設定環境變數 CASHFLOW_BLS_CONTACT=你的信箱。');
      $('#ev-note').innerHTML = notes.join('<br>');
      renderEvents();
      list.forEach(p => p.applyMarkers());
    } catch (_) { }
    evTimer = setTimeout(loadEvents, 10 * 60 * 1000);
  }

  function renderEvents() {
    const ul = $('#ev-list'), now = Date.now() / 1000;
    ul.innerHTML = '';
    const evs = [...state.events].sort((a, b) => b.ts - a.ts);
    for (const e of evs) {
      const li = document.createElement('li');
      li.className = e.ts > now ? 'future' : 'past';
      li.innerHTML = `<span class="k" style="color:${EV_COLORS[e.kind] || '#94a3b8'}">${e.kind}</span><span class="t">${tpeStr(e.ts)}${e.approx_time ? '*' : ''}</span><span>${e.title}${e.source ? ` <a href="${e.source}" target="_blank" rel="noopener">來源</a>` : ''}</span>` +
        (e.editable ? '<button class="x" title="刪除">✕</button>' : '');
      li.onclick = ev => { if (ev.target.tagName !== 'A' && ev.target.tagName !== 'BUTTON') jumpTo(e.ts); };
      const x = li.querySelector('.x');
      if (x) x.onclick = () => saveUserEvents(state.events.filter(o => o.editable && o !== e));
      ul.appendChild(li);
    }
  }

  async function saveUserEvents(rows) {
    await fetch('/api/events', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(rows.map(({ ts, kind, title, source }) => ({ ts, kind, title, source }))) });
    loadEvents();
  }

  $('#ev-form').onsubmit = e => {
    e.preventDefault();
    const v = $('#ev-time').value; // YYYY-MM-DDTHH:MM，當作台北時間
    if (!v) return;
    const [d, t] = v.split('T'); const [y, mo, da] = d.split('-').map(Number); const [h, mi] = t.split(':').map(Number);
    const ts = Date.UTC(y, mo - 1, da, h, mi) / 1000 - TPE;
    const user = state.events.filter(o => o.editable);
    user.push({ ts, kind: $('#ev-kind').value, title: $('#ev-title').value || $('#ev-kind').value, source: '' });
    $('#ev-title').value = '';
    saveUserEvents(user);
  };

  function jumpTo(ts) {
    const target = state.tf in INTRADAY ? ts + TPE : ts + TPE - ((ts + TPE) % 86400);
    const u = state.union;
    let i = u.findIndex(t => t >= target);
    if (i < 0) i = u.length - 1;
    const r = panes.NQ.chart.timeScale().getVisibleLogicalRange();
    const half = r ? (r.to - r.from) / 2 : 80;
    panes.NQ.chart.timeScale().setVisibleLogicalRange({ from: i - half, to: i + half });
  }

  $('#btn-tools').onclick = () => document.body.classList.toggle('tools-open');
  $('#btn-events').onclick = () => { const d = $('#events-drawer'); d.hidden = !d.hidden; };
  $('#events-close').onclick = () => { $('#events-drawer').hidden = true; };

  // ================================================================ 上方控制列
  function syncControls() {
    document.querySelectorAll('#tabs button').forEach(b => b.setAttribute('aria-selected', String(b.dataset.tf === state.tf)));
    $('#opt-jb').style.display = state.tf === 'jb' ? '' : 'none';
    $('#opt-txmode').style.display = state.tf === '1d' || state.tf === '1wk' ? '' : 'none';
    $('#jb-nq').value = state.jb.NQ; $('#jb-tx').value = state.jb.TX;
    $('#txmode').value = state.txmode;
  }
  document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => {
    if (state.tf === b.dataset.tf) return;
    state.tf = b.dataset.tf; LS('tf', state.tf); state.freshTf = true; state.union = [];
    syncControls(); poll();
  });
  $('#txmode').onchange = e => { state.txmode = e.target.value; LS('txmode', state.txmode); poll(); };
  const jbChange = () => {
    const a = parseFloat($('#jb-nq').value), b = parseFloat($('#jb-tx').value);
    if (a > 0) state.jb.NQ = a; if (b > 0) state.jb.TX = b;
    LS('jb', state.jb); poll();
  };
  $('#jb-nq').onchange = jbChange; $('#jb-tx').onchange = jbChange;

  setInterval(() => {
    const now = Date.now() / 1000;
    $('#clock').textContent = '台北 ' + tpeStr(now).slice(5) + ':' + pad(new Date((now + TPE) * 1000).getUTCSeconds());
  }, 1000);

  syncControls();
  loadDrawings();
  loadEvents();
  poll();
})();

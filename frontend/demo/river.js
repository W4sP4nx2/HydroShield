'use strict';

// The private replicated dashboard is the only surface that runs the river worker.
(() => {
  if (!document.querySelector('meta[name="hs-cluster"][content="local"]')) return;
  const el = (part) => document.getElementById('river-' + part);
  const panel = el('panel');
  document.querySelector('#flood .page-intro').after(panel);
  const source = el('source');
  const plot = el('plot');
  const pause = el('pause');
  const text = (part, value) => { el(part).textContent = value; };
  const metres = (value) => (value / 1000).toFixed(3) + ' m';
  const utc = (seconds) => new Date(seconds * 1000).toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
  const visible = () => location.hash === '#flood' && !document.hidden;
  const messages = {
    loading: 'Waiting for the first snapshot…',
    offline: 'Monitor offline. Checking again shortly.',
    unavailable: 'Station unavailable. No estimate until the next successful check.',
    stale: 'Last observation is over two hours old. Forecast withheld.',
    gap: 'Missing readings. Forecast withheld until the series is continuous again.',
    warming: 'Collecting enough uninterrupted history to estimate a trend.',
  };
  let snapshot;
  let timer;
  let request;
  let paused = false;

  function draw() {
    const width = plot.clientWidth;
    if (!width || !snapshot?.history || el('data').hidden) return;
    const {history, step, forecast, mode} = snapshot;
    const demo = mode !== 'public';
    const band = 2400;
    const actual = history.filter(([offset]) => offset >= -9 * step);
    const predicted = (forecast || []).map((value, i) => [(i + 1) * step, value]);
    const values = [...actual, ...predicted].map(([, v]) => v);
    if (demo) values.push(band);
    const padding = Math.max(2, (Math.max(...values) - Math.min(...values)) * 0.12);
    const lower = Math.floor(Math.min(...values) - padding);
    const upper = Math.ceil(Math.max(...values) + padding);
    const left = 48;
    const right = width - 10;
    const x = (offset) => left + (right - left) * (9 + offset / step) / 12;
    const y = (mm) => 128 - 114 * (mm - lower) / (upper - lower);
    const svg = document.createDocumentFragment();
    const add = (name, attrs, value = '') => {
      const node = document.createElementNS('http://www.w3.org/2000/svg', name);
      for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
      if (value) node.textContent = value;
      svg.append(node);
      return node;
    };
    add('rect', {x:x(0),y:8,width:right-x(0),height:121,fill:'#91aeff',opacity:'.055'});
    for (const mark of [0, 0.5, 1]) {
      const value = lower + mark * (upper - lower);
      add('line', {x1:left,x2:right,y1:y(value),y2:y(value),stroke:'#29394b'});
      add('text', {x:left-8,y:y(value)+4,'text-anchor':'end'}, (value/1000).toFixed(3));
    }
    const times = width < 430 ? [-9,-5,0,3] : [-9,-6,-3,0,3];
    for (const i of times) {
      const offset = demo ? (i * 5) + 'm' : i + 'h';
      add('text', {x:x(i*step),y:149,'text-anchor':i===3?'end':i===-9?'start':'middle'},
        i === 0 ? 'Latest' : (i > 0 ? '+' : '') + offset);
    }
    if (demo) add('line', {x1:left,x2:right,y1:y(band),y2:y(band),stroke:'#f5c777','stroke-dasharray':'2 4'});
    const series = (points, projected) => {
      const color = projected ? '#9db8ff' : '#5ce4ca';
      const d = points.map(([t,v],i) => (i && t - points[i-1][0] <= step * 1.25 ? 'L':'M') + x(t) + ' ' + y(v)).join(' ');
      add('path', {d,stroke:color,fill:'none','stroke-width':2.5,'stroke-linejoin':'round','stroke-dasharray':projected?'6 5':'none'});
      for (const [t,v] of points) {
        if (projected && !t) continue;
        const dot = add('circle', {cx:x(t),cy:y(v),r:t===0?4.8:projected?3.3:2.3,
          fill:projected?'#101d2d':color,stroke:color,'stroke-width':1.6});
        const title = document.createElementNS(plot.namespaceURI,'title');
        title.textContent = (demo ? t/60 + ' min' : utc(snapshot.observed+t)) + ' · ' + metres(v);
        dot.append(title);
      }
    };
    if (predicted.length) series([actual.at(-1), ...predicted], true);
    series(actual, false);
    plot.replaceChildren(svg);
  }

  function climate(data) {
    el('climate').hidden = data.mode !== 'public';
    const seasons = data.seasons || [];
    const latest = seasons.at(-1);
    const period = s => {
      const months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
      const i = 'DJF JFM FMA MAM AMJ MJJ JJA JAS ASO SON OND NDJ'.split(' ').indexOf(s.season);
      const start = months[(i+11)%12] + (i === 0 ? ' ' + (s.year-1) : '');
      return start + '–' + months[(i+1)%12] + ' ' + (i === 11 ? s.year+1 : s.year);
    };
    const value = v => (v > 0 ? '+' : '') + v.toFixed(2) + ' °C';
    el('seasons').replaceChildren(...seasons.map(s => {
      const cell = document.createElement('span');
      cell.textContent = period(s) + ' · ' + value(s.value);
      return cell;
    }));
    if (!latest) {
      text('season', data.checking_index || data.status === 'loading' ? 'Checking Pacific index…' : 'Index unavailable');
      return;
    }
    const band = latest.value >= .5 ? 'Warm' : latest.value <= -.5 ? 'Cool' : 'Neutral';
    text('season', band + ' · ' + value(latest.value) + ' · ' + period(latest));
  }

  function accuracy(data) {
    const report = data.mode === 'public' && data.benchmark;
    el('benchmark').hidden = !report;
    if (!report) return;
    const {year, possible, all} = report;
    const count = n => n.toLocaleString('en-US');
    text('sample', year + ' test · ' + count(all.n) + ' of ' + count(possible) +
      ' hourly windows · Mean absolute error, lower is better.');
    const rows = [['Level + rain', all.forecast], ['Level only', all.level_only], ['Previous reading', all.previous]];
    el('results').replaceChildren(...rows.map(([name, numbers]) => {
      const row = document.createElement('tr');
      const header = document.createElement('th');
      header.scope = 'row';
      header.textContent = name;
      row.append(header, ...numbers.map(v => Object.assign(document.createElement('td'), {textContent:v.toFixed(2)})));
      return row;
    }));
  }

  function render(data) {
    snapshot = data;
    const {mode, status, history, trend, forecast, step, scores} = data;
    const demo = mode !== 'public';
    el('state').dataset.status = paused ? 'paused' : status;
    const label = {ready:demo?'Simulated':'Monitoring',gap:'Demo · Gap',stale:'Delayed',warming:'Collecting',
      loading:'Connecting',unavailable:'Unavailable',offline:'Offline'}[status];
    text('state', paused ? 'Paused' : label);
    text('time', demo ? '5 min per step · every 3 s' : history ?
      utc(data.observed) + ' · ' + Math.floor(data.age / 60) + ' min old · Q' + data.quality + ' · Unvalidated' : 'Queensland WMIP');
    el('data').hidden = !history;
    el('message').hidden = !messages[status];
    text('message', messages[status] || '');
    climate(data);
    if (!history) return;
    const last = history.at(-1)[1];
    accuracy(data);
    text('height', metres(last));
    text('rate-label', demo ? 'Trend / 5 min' : 'Trend / hour');
    text('rate', trend == null ? '—' : (trend > 0 ? '+' : '') + trend + ' mm');
    text('lead', demo ? 'Next 15 min' : 'Level at +3 h');
    text('projection', forecast ? metres(forecast[2]) : '—');
    text('actual', demo ? 'Simulated' : 'Observed');
    el('band').hidden = !demo;
    el('future').hidden = !forecast;
    el('credit').hidden = demo;
    text('note', demo ? !forecast ? '' : data.crossing === 0 ? 'At or above demo band' :
      data.crossing ? 'Band reached in ~' + data.crossing * 5 + ' min' : 'Below band through +15 min' :
      data.rain_6h == null ? 'Rain unavailable · WMIP' : 'Rain · 6 h   ' + (data.rain_6h/100).toFixed(2) + ' mm · WMIP');
    const methods = {
      rain:'Rust uses three hourly level changes and six hours of rain through ' +
        (data.rain_end ? utc(data.rain_end) : 'the observation') + '.',
      level:'Levels only. Six complete rainfall hours were unavailable.',
      trend:'Irregular timestamps. Using the damped level trend.',
      demo:'Simulated levels use a damped trend.',
      none:'Forecast withheld.'
    };
    text('method', methods[data.method] + (demo ? '' : ' Station model fitted on 2022–24 data.'));
    text('steps', forecast ? forecast.map((mm, i) => (demo ? '+' + (i+1)*5 + ' min' :
      utc(data.observed + (i+1)*step)) + ' · ' + metres(mm)).filter((_, i) => (i + 1) * step > data.age).join('   /   ') : 'No forecast for this snapshot.');
    const [n, error, flat] = scores;
    text('score', n ? n + (demo ? ' recent five-minute checks' : ' recent hourly checks') + ' · Mean absolute error · Forecast ' +
      (error/n).toFixed(2) + ' mm · Previous reading ' + (flat/n).toFixed(2) + ' mm.' : 'Too few complete steps to compare errors.');
    draw();
  }

  async function refresh() {
    clearTimeout(timer);
    request?.abort();
    if (!visible() || paused) return;
    panel.hidden = false;
    const mode = source.value;
    const controller = new AbortController();
    request = controller;
    if (!snapshot || snapshot.mode !== mode) render({mode, status:'loading'});
    try {
      const result = await fetch('/demo/cluster/river/' + mode, {
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(6500)]), cache:'no-store', redirect:'error',
      });
      if (!result.ok) throw new Error('Monitor unavailable');
      const data = await result.json();
      if (data.mode !== mode) throw new Error('Feed mismatch');
      if (!controller.signal.aborted) render(data);
    } catch {
      if (!controller.signal.aborted) render({mode, status:'offline'});
    } finally {
      if (!controller.signal.aborted) {
        const delay = snapshot.status === 'loading' ? 1500 : mode === 'public' ? 10000 : 3000;
        timer = setTimeout(() => { void refresh(); }, delay);
      }
    }
  }

  function setPaused(value) {
    paused = value;
    pause.textContent = paused ? 'Resume' : 'Pause';
    pause.setAttribute('aria-pressed', String(paused));
    if (snapshot) render(snapshot);
    void refresh();
  }
  source.addEventListener('change', () => setPaused(false));
  pause.addEventListener('click', () => setPaused(!paused));
  window.addEventListener('hashchange', () => { void refresh(); });
  document.addEventListener('visibilitychange', () => { void refresh(); });
  new ResizeObserver(draw).observe(plot);
  void refresh();
})();

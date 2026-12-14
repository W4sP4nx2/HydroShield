function drawHistory() {
  const graph = el('plot');
  const width = graph.clientWidth;
  if (!width) return;
  const ns = 'http://www.w3.org/2000/svg';
  const add = (tag, attrs, text) => {
    const item = document.createElementNS(ns, tag);
    for (const [name, value] of Object.entries(attrs)) item.setAttribute(name, value);
    if (text) item.textContent = text;
    graph.append(item);
  };
  const series = Array.from({length:25}, (_, i) => record.rows[position - 24 + i]?.[0] ?? null);
  const limit = record.cutoff_fnu;
  const peak = Math.max(limit, ...series.filter(Number.isFinite));
  const top = Math.max(80, Math.ceil(peak * 1.10 / 10) * 10);
  const left = 55, right = width - 6;
  const x = i => left + i * (right - left) / 24;
  const y = value => 144 - 128 * value / top;
  const label = (a, b, text, anchor='start', fill='var(--muted)') =>
    add('text', {x:a,y:b,fill,'text-anchor':anchor,'font-size':11}, text);
  graph.replaceChildren();
  graph.setAttribute('viewBox', '0 0 ' + width + ' 176');
  graph.setAttribute('aria-label', 'Last 12 hours to ' + stamp(position) + ' UTC. ' +
    series.filter(Number.isFinite).length + ' of 25 readings available. Scale 0 to ' + top +
    ' FNU. Research cutoff ' + limit + ' FNU. Gaps are missing readings.');
  add('line',{x1:left,x2:right,y1:y(0),y2:y(0),stroke:'var(--border)'});
  add('line',{x1:left,x2:right,y1:y(limit),y2:y(limit),stroke:'var(--amber)','stroke-dasharray':'4 4'});
  label(left-6,20,String(top),'end');
  label(left-6,148,'0','end');
  for (let i=0; i<=24; i+=width < 390 ? 12 : 6) {
    label(x(i),164,stamp(position-24+i).slice(11),i===0 ? 'start' : i===24 ? 'end' : 'middle');
  }
  const values = [];
  for (let i=0; i<series.length; i++) {
    const v = series[i];
    if (v !== null) values.push((i && series[i-1] !== null ? 'L' : 'M') + x(i) + ',' + y(v));
  }
  if (values.length) {
    add('path',{d:values.join(' '),stroke:'var(--accent)','stroke-width':2.5,fill:'none','stroke-linejoin':'round'});
    series.forEach((v,i) => {
      if (v !== null) add('circle',{cx:x(i),cy:y(v),r:i===24 ? 4 : 2,fill:'var(--accent)'});
    });
  } else {
    label((left+right)/2,105,'No observations in this window','middle');
  }
  label(left-6,y(limit)-3,'Cutoff','end','var(--amber)');
  label(left-6,y(limit)+10,limit.toFixed(1),'end','var(--amber)');
}

(() => {
  const el = name => document.getElementById('ts-' + name);
  const {stations} = JSON.parse(el('data').textContent);
  const halfHour = 1800000;
  const digits = n => n.toLocaleString('en-US');
  const text = (tag, value, cls) => {
    const item = document.createElement(tag);
    item.textContent = value;
    if (cls) item.className = cls;
    return item;
  };
  let record, start, position, days;
  const stamp = i => new Date(start + i * halfHour).toISOString().slice(0,16).replace('T',' ');
  const flagged = row => row.slice(3,6).includes(1);
  const format = value => value.toFixed(1) + ' FNU';
  const explain = (reading, cutoff) => {
    if (reading === null) return 'No approved reading at this time';
    if (reading > cutoff) return 'Already above the cutoff';
    return 'Incomplete two-hour history';
  };
  const state = ['Below trigger','Review selected','Daily limit used'];
  const asText = lead => lead === -1 ? 'Unknown · missing later reading'
    : lead === 0 ? 'No crossing in this window'
    : 'Crossed after ' + lead + ' minutes';
  const horizons = ['30 minutes','2 hours'];

  function card(row, n) {
    const rec = text('article','','stat');
    const header = text('div','','arrange');
    const status = row[3+n], score = row[1+n], trigger = record.triggers[n === 0 ? '30' : '120'];
    header.append(text('h2','Within ' + horizons[n]),
      text('span',status === null ? 'Withheld' : state[status],
        'pill ' + (status === 1 ? 'teal' : status === 2 ? 'amber' : 'neutral')));
    rec.append(header);
    if (score === null) {
      rec.append(text('p',explain(row[0], record.cutoff_fnu),'status-text'));
    } else {
      const scoreLine = text('div','','now-line');
      scoreLine.append(text('strong', score.toFixed(4)), text('span','Trigger ' + trigger.toFixed(4),'muted'));
      const delta = Math.abs(score - trigger);
      const distance = delta === 0 ? 'At trigger' : (delta < .0001 ? 'Less than 0.0001' : delta.toFixed(4))
        + (score > trigger ? ' above' : ' below') + ' trigger';
      rec.append(scoreLine, text('span','LoRA score · ' + distance,'muted'));
    }
    const totals = record.results[n];
    rec.append(text('p',totals.lora + ' of ' + totals.eligible + ' eligible rises detected across the archive','muted'));
    rec.append(text('span','Fit ' + record.trained_at_utc[n === 0 ? '30' : '120'].slice(0,10) +
      ' UTC · historical evaluation only','muted'));
    return rec;
  }

  function reveal(show) {
    const area = el('outcome'), row = record.rows[position];
    const open = show && row[1] !== null;
    area.replaceChildren();
    area.hidden = !open;
    el('reveal').setAttribute('aria-expanded', String(open));
    el('reveal').textContent = open ? 'Hide outcome' : 'Reveal outcome';
    if (!open) return;
    for (const n of [0,1]) {
      const lead = row[n+6];
      const result = status => lead === -1 ? (status === 1 ? 'unscored review' : 'unknown outcome')
        : lead > 0 ? (status === 1 ? 'rise detected' : 'no flag at this check')
        : status === 1 ? 'false review' : 'correctly skipped';
      area.append(text('p',horizons[n] + ' · ' + asText(lead) + ' · LoRA ' + result(row[n+3])
        + ' · Current reading ' + result(row[5])));
    }
    const later = [1,2,3,4].map(n => {
      const reading = record.rows[position + n]?.[0] ?? null;
      const label = stamp(position+n);
      const time = label.slice(0,10) === stamp(position).slice(0,10) ? label.slice(11) : label;
      return time + ' ' + (reading === null ? 'missing' : format(reading));
    });
    area.append(text('p','Subsequent observations (UTC) · ' + later.join(' · '),'muted'));
  }

  function display(next) {
    position = Math.max(0, Math.min(record.rows.length-1,next));
    const row = record.rows[position], value = row[0], cutoff = record.cutoff_fnu;
    const day = stamp(position).slice(0,10);
    if (day !== el('date').value || !el('time').options.length || el('time').dataset.day !== day) {
      el('date').value = day;
      el('time').dataset.day = day;
      el('time').replaceChildren(...days.get(day).map(i => new Option(stamp(i).slice(11),String(i))));
    }
    el('time').value = String(position);
    el('prev').disabled = !position;
    el('next').disabled = position === record.rows.length-1;
    el('flag').disabled = !record.rows.slice(position+1).some(flagged);
    el('now').textContent = value === null ? 'Missing reading' : format(value);
    el('diff').textContent = value === null ? 'No interpolation' : value === cutoff ?
      'At research cutoff' : format(Math.abs(value-cutoff)) + (value < cutoff ? ' below' : ' above') + ' cutoff';
    el('at').textContent = stamp(position) + ' UTC';
    const step = (name, line) => window.HydroShieldFrame?.line('turbidity', name, line);
    step('reading', value === null ? 'No approved reading at this time.' : 'Turbidity ' + format(value) + ' at ' + stamp(position) + ' UTC.');
    step('rule', value === null ? 'No check without a reading.' : format(value) + ' is ' + (value > cutoff ? 'above' : 'not above') + ' the ' + format(cutoff) + ' research limit.');
    const observed = last => record.rows.slice(Math.max(0,position-last),position+1).filter(r => r[0] !== null).length;
    el('coverage').textContent = 'Past 12 hours · ' + observed(24) + ' of 25 readings · gaps left blank';
    el('history').textContent = 'Forecast inputs · ' + observed(4) + ' of 5';
    el('cards').replaceChildren(card(row,0),card(row,1));
    el('baseline').textContent = (row[5] === null ? 'Withheld' : state[row[5]]) +
      ' · reading trigger ' + record.triggers.current.toFixed(2) + ' FNU' +
      (value === null ? '' : ' · ' + Math.abs(value - record.triggers.current).toFixed(2) +
      (value >= record.triggers.current ? ' FNU above trigger' : ' FNU below trigger'));
    el('reveal').disabled = row[1] === null;
    reveal(false);
    drawHistory();
  }

  function selectStation(index) {
    record = stations[index];
    el('latest').hidden = record.id !== 'USGS-073802512';
    start = Date.parse(record.start);
    days = new Map();
    record.rows.forEach((_, i) => {
      const day = stamp(i).slice(0,10);
      if (!days.has(day)) days.set(day,[]);
      days.get(day).push(i);
    });
    el('date').replaceChildren(...Array.from(days.keys(),key => new Option(key,key)));
    el('time').replaceChildren();
    el('source').replaceChildren(text('span','USGS · ' + record.id + ' · ' + digits(record.observations)
      + ' approved readings · ' + stamp(0).slice(0,10) + ' to ' + stamp(record.rows.length-1).slice(0,10) + ' · '));
    const link = text('a','Station record');
    link.href = record.url;
    link.target = '_blank';
    link.rel = 'noopener';
    el('source').append(link);
    el('training').textContent = 'Both LoRA models were trained at Empire Waterway on observations through September 2024. '
      + 'The triggers use October–December 2024. Fit completed ' + record.trained_at_utc['30'].slice(0,10)
      + ' UTC. The 2025 comparisons use frozen weights and a ' + format(record.cutoff_fnu) + ' research cutoff.';
    display(record.rows.findIndex((r,i) => i >= 24 && flagged(r)));
  }

  // CHART_RENDERER
  for (const item of stations) {
    el('station').add(new Option(item.station, String(el('station').length)));
    el('comparison').append(text('b',item.station + ' · ' + digits(item.observations) + ' approved observations'));
    item.results.forEach((t,n) => el('comparison').append(text('p',horizons[n] + ' · ' + t.eligible
      + ' eligible rises · LoRA detected ' + t.lora + ' in ' + t.reviews + ' reviews · current reading detected '
      + t.current + ' in ' + t.baseline + ' reviews')));
  }
  el('comparison').append(text('p','Results use different coverage and the same one-per-day limit. Compare methods within a station.','muted'));
  el('station').onchange = () => selectStation(Number(el('station').value));
  el('date').onchange = () => {
    const time = stamp(position).slice(11);
    const choices = days.get(el('date').value);
    display(choices.find(i => stamp(i).slice(11) === time) ?? choices[0]);
  };
  el('time').onchange = () => display(Number(el('time').value));
  el('prev').onclick = () => display(position-1);
  el('next').onclick = () => display(position+1);
  el('flag').onclick = () => {
    const next = record.rows.findIndex((row,i) => i > position && flagged(row));
    if (next > position) display(next);
  };
  el('reveal').onclick = () => reveal(el('outcome').hidden);
  selectStation(0);
  new ResizeObserver(drawHistory).observe(el('plot'));
})();

(() => {
  const el = key => document.getElementById('capacity-' + key);
  const {cohorts, metrics, upstream_check: screen} = JSON.parse(el('data').textContent);
  const names = {both:'Shared LoRA', current:'Current FNU', logistic:'Logistic regression'};
  const windows = [[120,'2 hours'], [30,'30 minutes']];
  const count = (v, unit) => v.toLocaleString('en-US') + ' ' + unit + (v === 1 ? '' : 's');
  const text = (tag, value, cls = '') => {
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = value;
    return node;
  };
  const detail = row => [
    count(row.reviews,'review'), row.false + ' false', row.unknown + ' unknown',
    row.late + ' late', ...(row.repeat ? [row.repeat + ' repeated'] : [])
  ].join(' · ');
  const difference = (n, unit) => n === 0 ? 'same number of ' + unit + 's'
    : count(Math.abs(n), (n > 0 ? 'more ' : 'fewer ') + unit);

  function card(minutes, label, reachable, lookup, matched) {
    const box = text('article', '', 'panel');
    box.dataset.window = String(minutes);
    const heading = text('div', '', 'cap-heading');
    heading.append(text('h2', 'Within ' + label), text('span', count(reachable, 'reachable rise'), 'muted'));
    box.append(heading);
    for (const [method, title] of Object.entries(names)) {
      const row = lookup(method, minutes);
      const item = text('div', '', 'cap-item');
      item.dataset.method = method;
      const line = text('div', '', 'cap-heading');
      line.append(text('b', title), text('strong', row.useful + ' timely'));
      const bar = text('div', '', 'cap-bar');
      bar.setAttribute('aria-hidden', 'true');
      const fill = text('span', '');
      fill.style.width = (reachable ? 100 * row.useful / reachable : 0) + '%';
      bar.append(fill);
      item.append(line, bar, text('p', detail(row), 'muted'));
      box.append(item);
    }
    const both = lookup('both', minutes), current = lookup('current', minutes);
    const summary = text('div', '', 'cap-summary');
    if (matched && both.reviews && reachable) {
      summary.append(text('p', 'LoRA vs current FNU · ' + difference(both.useful - current.useful, 'timely warning')
        + ' · ' + difference(both.false - current.false, 'false review')));
    } else {
      summary.append(text('p', matched ? 'Too little shared coverage to compare warnings.'
        : 'Review counts can differ. Match by month to compare at equal workload.'));
    }
    box.append(summary);
    return box;
  }

  el('screen').textContent = screen.passed + ' of ' + screen.trials
    + ' comparisons caught more of the 41 jumps than all three methods without adding false or unknown reviews.';
  for (const [h, name] of windows) {
    const row = screen.hydro[h];
    el('hydro').append(text('p', name + ' · ' + row.matched_each + ' reviews each · Level + flow added to LoRA · '
      + row.candidate_jumps + ' jumps, ' + row.candidate_false + ' false · Current FNU · '
      + row.current_jumps + ' jumps, ' + row.current_false + ' false'));
  }

  let resetNote = '';
  function render() {
    const id = el('site').value, cohort = cohorts[id];
    const policy = el('mode').value, delay = Number(el('delay').value);
    const matched = policy === 'monthly';
    const rows = metrics.filter(row => row.cohort === id);
    const lookup = (method, minutes, mode = policy, lag = delay) => rows.find(row =>
      row.policy === mode && row.delay_min === lag && row.method === method && row.horizon_min === minutes);
    el('signals').hidden = id !== 'hackberry_2025' || delay !== 0 || !matched;
    const shared = lookup('both', 120, 'native', 0).reviews;
    el('rule').textContent = (matched
      ? 'Each month keeps the first common number of reviews across all three methods. This uses the full month in hindsight.'
      : 'Each method keeps every daily selection, including reviews with missing outcomes.')
      + ' Both windows score the same selections.' + resetNote;
    el('gap').hidden = id !== 'hackberry_2026';
    el('gap').textContent = id === 'hackberry_2026'
      ? 'Limited coverage · Approved readings end on 3 February. No approved Bayou Perot levels were available to test the upstream inputs.'
      : '';
    el('cards').replaceChildren(...windows.map(([h, label]) => card(h, label, cohort.reachable[h], lookup, matched)));
    window.HydroShieldFrame?.line('capacity', 'reading', cohort.approved.toLocaleString('en-US') + ' approved readings from ' + cohort.name + '.');
    window.HydroShieldFrame?.line('capacity', 'rule', 'One review a day. Early warnings within 2 hours: model ' + lookup('both', 120).useful + ', current reading ' + lookup('current', 120).useful + '.');
    const used = cohort.two_review_days;
    el('workload').replaceChildren(
      text('b', count(cohort.separate_review_times,'review time')), ' with separate limits → ',
      text('b', count(shared,'review time')), ' with one shared limit. ',
      count(used,'day') + (used === 1 ? ' had a second review.' : ' had two reviews.')
    );
    const separate = cohort.separate_zero_delay['120'], kept = lookup('both',120,'native',0);
    el('cost').textContent = 'With one slot, ' + [
      difference(kept.useful-separate.useful,'timely warning'), difference(kept.false-separate.false,'false review'),
      difference(kept.repeat-separate.repeat,'repeat')].join(' · ') + '.';
    el('single').hidden = matched;
    const extra = el('alternatives');
    extra.replaceChildren();
    if (!matched) {
      for (const [h, label] of windows) {
        extra.append(text('h3', 'Within ' + label));
        for (const [key, title] of [['both','Either trigger'], ['short','30-minute trigger'], ['long','2-hour trigger']]) {
          const row = lookup(key, h);
          extra.append(text('p', title + ' · ' + row.useful + ' timely · ' + detail(row), 'muted'));
        }
      }
    }
    el('source').textContent = cohort.name + ' · ' + cohort.approved.toLocaleString('en-US') + ' approved readings of '
      + count(cohort.scheduled,'scheduled slot') + ' · ' + count(cohort.eligible,'eligible check') + ' · '
      + cohort.first_utc.slice(0,10) + ' to ' + cohort.last_utc.slice(0,10) + ' UTC';
  }
  for (const key of ['site','mode','delay']) el(key).addEventListener('change',()=>{resetNote='';render();});
  // Carry only controls available on both pages. Keep the later period isolated.
  const timing = key => document.getElementById('timing-' + key);
  timing('cap').addEventListener('click', () => {
    el('site').value = timing('site').value === '1' ? 'empire_2025' : 'hackberry_2025';
    const chosen = timing('lag').querySelector('[aria-pressed=true]').textContent;
    el('delay').value = [...el('delay').options].some(o => o.value === chosen) ? chosen : '0';
    resetNote = chosen === el('delay').value ? '' : ' The shared test did not include ' + chosen + ' minutes of delay. Showing zero delay.';
    el('mode').value = timing('rule').value === 'receipt_day' ? 'native' : 'monthly';
    render();
  });
  render();
})();

'use strict';

// Local, read-only replay. Changing the comparison never changes the live map, role or case.
window.HydroShieldRegionalResults = (el,selected)=>{
  const report=window.HydroShieldValidation;
  const panel=el('benchmark');
  const buttons=el('bench-cities').querySelectorAll('button');
  const make=(tag,textContent)=>Object.assign(document.createElement(tag),{textContent});
  const link=(text,href)=>Object.assign(make('a',text+' ↗'),{href,rel:'noreferrer',target:'_blank'});
  const time=n=>n==null?'—':[Math.floor(n/60)?Math.floor(n/60)+'h':'',n%60?n%60+'m':''].filter(Boolean).join(' ');
  const day=value=>new Date(value.slice(0,10)+'T00:00:00Z').toLocaleDateString('en-GB',
    {month:'short',day:'numeric',year:'numeric',timeZone:'UTC'});
  const label={miss:'Missed',unknown:'Gap'};
  function stats(result) {
    const cells=[
      ['Warned',result.hits+' / '+(result.hits+result.misses)],
      ['Missed',result.misses],
      ['Median lead',time(result.median_minutes)],
      ['False alarms',result.controls?result.false_alarms+' / '+result.controls:'Unknown']
    ];
    el('bench-stats').replaceChildren(...cells.map(([name,value])=>{
      const cell=document.createElement('div');
      cell.append(make('small',name),make('b',value));
      if ((name==='Missed'&&value)||(name==='False alarms'&&result.false_alarms)) cell.className='replay-warn';
      return cell;
    }));
  }
  function row(event) {
    const tr=document.createElement('tr');
    const stamp=document.createElement('th');
    stamp.scope='row';
    stamp.append(link(day(event.at)+' · '+event.at.slice(11),report.sources[event.source]),
      make('small',event.label));
    tr.append(stamp);
    for (const result of [event.rust,event.baseline]) {
      const cell=make('td',label[result.result]||time(result.lead_min));
      if (result.result==='miss') cell.className='replay-warn';
      if (result.origin) cell.append(make('small',result.origin.slice(11)+' · '+(result.rule==='rising'?'Rise':'Level')));
      tr.append(cell);
    }
    return tr;
  }
  function show(city) {
    const r=report.cities[city];
    for (const button of buttons) button.setAttribute('aria-pressed',String(button.dataset.key===city));
    stats(r.rust);
    el('bench-rows').replaceChildren(...r.cases.filter(x=>!x.control).map(row));
    const c=r.coverage;
    const reason={
      br:'The 4 m reference gave both cues. Only a few bulletins were available before the 8 m flood reports.',
      th:'The rise rule added one hour before the October update. September used the 3.70 m reference.',
      bkk:'In 2021 the first cue coincided with the reported overflow. In 2022 one missing observation leaves the level-only result uncertain.'
    };
    el('bench-note').textContent=reason[city];
    el('bench-coverage').textContent=city==='br'?'Four bulletin readings including the near miss · Sparse coverage':
      c.valid.toLocaleString('en-US')+' of '+c.expected.toLocaleString('en-US')+' station readings · '+
      (city==='th'?'P.1 · Sep–Oct 2024':'CPY015 · Four months in 2021, 2022 and 2025');
    const control=r.cases.find(e=>e.control);
    const negative=el('bench-control');
    if (control) {
      negative.replaceChildren('One false alarm against the flood criterion. A ',
        link('6.73 m reading',report.sources.br0926obs),' triggered review before the ',
        link('7.86 m crest',report.sources[control.source]),' on 12 Sep 2026. One control cannot establish a rate.');
    } else {
      negative.textContent='No independent no-flood controls. The impact false-alarm rate is unknown.';
    }
    const rise=r.rises;
    el('bench-rises').textContent=rise?
      'Of '+(rise.crossed+rise.unconfirmed+rise.unknown)+' rising episodes, '+rise.crossed+
      ' reached the gauge reference within 12 hours, '+rise.unconfirmed+' stayed below and '+rise.unknown+
      ' had incomplete follow-up. Streets can flood below that reference.':
      'The long gaps between bulletins prevent checking five-minute trends.';
    const extra=el('bench-untimed');
    extra.hidden=!r.untimed.length;
    if (r.untimed.length) extra.replaceChildren('Excluded for uncertain timing or location · ',
      ...r.untimed.map(([date,place,id])=>Object.assign(link(day(date),report.sources[id]),{title:place})));
    const inputs=el('bench-inputs');
    if (city==='br') inputs.replaceChildren('Observations · ',link('7 Oct',report.sources.br7obs),
      link('7 Oct update',report.sources.br7second),link('12 Oct',report.sources.br12obs),
      link('City register','https://defesacivil.blumenau.sc.gov.br/p/enchentes'));
    else inputs.replaceChildren('River levels · ',link('ThaiWater','https://www.thaiwater.net/'));
  }
  for (const b of buttons) b.onclick=()=>show(b.dataset.key);
  el('replay').onclick=()=>{
    show(selected());el('bench-details').open=false;panel.showModal();panel.scrollTop=0;
  };
  if (el('case-replay')) el('case-replay').onclick=el('replay').onclick;
  el('exit-replay').onclick=()=>panel.close();
  const initialURL=new URL(location.href);
  if (initialURL.hash==='#indicators'&&initialURL.searchParams.get('replay')==='1') {
    requestAnimationFrame(()=>{
      if (selected()&&!panel.open) el('replay').click();
    });
    panel.addEventListener('close',()=>{
      const url=new URL(location.href);
      url.searchParams.delete('replay');
      history.replaceState(history.state,'',url);
    },{once:true});
  }
};

// The public overview shares only the historical dialog with the local board.
if (document.querySelector('meta[name="hs-hosted"][content="public"]')) {
  const source = document.getElementById('regional-template').content;
  const intro = document.querySelector('#indicators .municipal-intro');
  const open = source.getElementById('reg-replay').cloneNode(true);
  open.textContent = 'Flood warning replay';
  open.className = 'hosted-replay';
  intro.append(open);
  document.body.append(source.getElementById('reg-benchmark').cloneNode(true));
  window.HydroShieldRegionalResults(id => document.getElementById('reg-' + id), () => 'br');
}

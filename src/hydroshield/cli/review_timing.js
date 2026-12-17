(() => {
  const el = id => document.getElementById('timing-' + id);
  const {stations,upstream} = JSON.parse(el('data').textContent);
  const labels = {lora:'LoRA', current:'Current FNU'};
  const notes = {
    monthly:'Each month keeps the first shared number of reviews. Months without a shared review drop out.',
    matched:'Each method keeps its first equal number of reviews. End dates can differ and change which method appears ahead.',
    fixed:'Each method keeps its original daily selections, even if a delayed reading crosses midnight. Review counts may differ.',
    receipt_day:'The first qualifying reading received each UTC day uses the allowance. Midnight can change which checks get selected.'
  };
  const text = (tag,value,cls='') => {
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = value;
    return node;
  };
  let lag = 0;
  const now = () => stations[Number(el('site').value)];
  function totals(t,rule,h,k) {
    if (rule === 'receipt_day') {
      return Object.fromEntries(Object.entries(t.receipt_day[h][k]).map(([name,values]) => [name,values[lag]]));
    }
    if (rule === 'fixed') {
      const row = t.receipt_day[h][k];
      return {reviews:row.reviews[0],detected:row.detected[0],false:row.false[0],unknown:row.unknown[0],
        repeat:row.repeat[0],useful:t.useful[h][k][lag]};
    }
    const row = t[rule][h][k];
    return {...row,reviews:t[rule][h].reviews_each,detected:row.useful[0],useful:row.useful[lag]};
  }
  function panel(site,h,index,rule) {
    const container = text('article','','panel');
    const horizon = index ? '2 hours' : '30 minutes';
    const limit = site.reachable[index];
    container.setAttribute('aria-label',horizon+' advance warnings');
    container.dataset.window=h;
    const header=text('div','','timing-row');
    header.append(text('h2','Within '+horizon),text('span',limit+' reachable rises','note'));
    container.append(header);
    const rows = {};
    for (const [method,title] of Object.entries(labels)) {
      const row=rows[method]=totals(site.timing,rule,h,method);
      const box=text('div','','data-row');
      box.dataset.method=method;
      const heading=text('div','','timing-row');
      heading.append(text('b',title),text('strong',row.useful+' early'));
      const bar=text('div','','bar row-'+method), fill=text('span','');
      bar.setAttribute('aria-hidden','true');
      fill.style.width=(100*row.useful/limit)+'%';
      bar.append(fill);
      const counts=[row.reviews+' reviews',row.false+' false',row.unknown+' unknown',
        (row.detected-row.useful)+' too late'];
      if (row.repeat) counts.push(row.repeat+' repeated');
      box.append(heading,bar,text('p',counts.join(' · '),'note'));
      container.append(box);
    }
    const lead=rows.lora.useful-rows.current.useful, fp=rows.lora.false-rows.current.false;
    const diff=(n,noun)=>n===0?'equal '+noun:Math.abs(n)+(n>0?' more ':' fewer ')+noun;
    container.append(text('p','LoRA vs current FNU · '+diff(lead,'early warnings')+' · '+diff(fp,'false reviews'),'readout'));
    if (rule==='matched') container.append(text('p','Last reviews · LoRA '+rows.lora.end_utc.slice(0,10)+
      ' · Current FNU '+rows.current.end_utc.slice(0,10),'note'));
    return container;
  }
  function render() {
    const site=now(), rule=el('rule').value;
    Array.from(el('lag').children).forEach((b,i)=>b.setAttribute('aria-pressed',String(i===lag)));
    el('note').textContent=notes[rule]+' Both bars start at zero and span all reachable rises.';
    el('cards').replaceChildren(panel(site,'30',0,rule),panel(site,'120',1,rule));
    const two=method=>totals(site.timing,rule,'120',method);
    window.HydroShieldFrame?.line('timing','reading',site.count.toLocaleString('en-US')+' approved readings from '+site.name+'.');
    window.HydroShieldFrame?.line('timing','rule','Early warnings before 60.3 FNU, within 2 hours: model '+two('lora').useful+', current reading '+two('current').useful+'.');
    const j=site.timing.joint_lora;
    el('joint').textContent=j.selections+' selections · '+j.same_time+' simultaneous pairs · '+
      j.distinct_times+' distinct review times on '+j.review_days+' days. '+j.two_review_days+' days had two review times.';
    el('fit').textContent='Fitted '+site.fit+' UTC using Empire observations through September 2024. '+
      'Triggers use October–December 2024. The test covers '+site.start+' to '+site.end+' at '+site.name+'.';
    el('scope').textContent=site.name+' · '+site.count.toLocaleString('en-US')+' approved observations · '+site.id+
      ' · ' +site.start+' to '+site.end+' · Simulated delivery only';
    el('upstream').hidden=site.id!==upstream.station_id;
  }
  function drawStudy() {
    const result = upstream.monthly;
    const box = el('findings');
    box.append(text('p',result.joint_wins+' of '+result.tests+' comparisons caught more jumps than both controls without more false or unknown reviews.','caution'));
    for (const [h,label] of [['30','30 min · Perot level + Davis Pond flow'],['120','2 hours · Perot level']]) {
      const set=result[h];
      box.append(text('h3',label+' · '+set.reviews_each+' reviews each'));
      for (const [name,method] of [['LoRA + upstream','candidate'],['LoRA','lora'],['Current FNU','current']]) {
        const m=set[method];
        box.append(text('p',name+' · '+m.jumps+' jumps · '+m.all_rises+' rises overall · '+m.false+' false · '+m.unknown+' unknown'+(m.repeat?' · '+m.repeat+' repeated':'')));
      }
    }
    box.append(text('p','Matched by month. July through September had no shared reviews. Both extra 30-minute catches occurred above the fitted flow range.','note'));
    const detail=text('details','');
    detail.append(text('summary','Check each candidate against LoRA alone'));
    detail.append(text('p','Frozen LoRA → LoRA with extra observations. Each pair keeps its first equal number of reviews for the year.','note'));
    box.append(detail);
    for (const [key,label] of [['level_flow_30','30 min · Perot level and Davis Pond flow'],
      ['within_range_30','30 min · fall back to LoRA outside the fitted flow range'],
      ['level_120','2 h · Perot level alone'],['within_range_120','2 h · level and flow with fallback']]) {
      const p=upstream[key];
      const row=text('p',label+' · '+p.reviews_each+' reviews each. Jumps '+p.lora.jumps+' → '+
        p.candidate.jumps+'. False reviews '+p.lora.false+' → '+p.candidate.false+'.');
      detail.append(row);
    }
    el('findings').append(text('p',upstream.follow_up,'caution'));
  }
  for (const [i,s] of stations.entries()) el('site').add(new Option(s.name,String(i)));
  now().timing.lags_min.forEach((v,i)=>{
    const button=text('button',String(v));
    button.type='button';
    button.setAttribute('aria-label',v+' min delay');
    button.onclick=()=>{lag=i;render();};
    el('lag').append(button);
  });
  const replay=document.getElementById('ts-station');
  el('open').addEventListener('click',()=>{
    if (replay.value!==el('site').value) {
      replay.value=el('site').value;
      replay.dispatchEvent(new Event('change'));
    }
  });
  el('site').onchange=el('rule').onchange=render;
  replay.addEventListener('change',()=>{el('site').value=replay.value;render();});
  drawStudy();
  render();
})();

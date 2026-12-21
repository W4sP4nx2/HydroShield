'use strict';

window.HydroShieldRegionalWater = (el,terrain,overview,locate) => {
  const path='/demo/cluster/regional-water';
  const roles=window.HydroShieldRoles;
  const map=window.HydroShieldRegionalStation;
  const modal=el('evidence'),button=el('live'),gauge=el('gauge');
  const colors={observe:'#8bddff',watch:'#ffd180',reached:'#ffaaa6',hold:'#c3cbd7'};
  const set=(key,value)=>{if (el(key).textContent!==value) el(key).textContent=value;};
  const stamp=(time,zone)=>new Date(time*1000).toLocaleString('en-GB',{
    timeZone:zone,day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',timeZoneName:'short'
  });
  const metres=(n,s)=>Number.isFinite(n)?(n/1000).toFixed(2)+' '+s.datum:'—';
  const rain=n=>Number.isFinite(n)?Number((n/100).toFixed(2))+' mm':'—';
  let key,mode,current,records={},pending=false,timer,writing=false,unavailable=false;
  let openedId,serverTime,notice='';
  window.HydroShieldRegionalResults(el,()=>key);

  function cue({level,rain,native}) {
    const gap=level.state!=='current'||rain.state!=='current';
    if (!native) return ['hold','Rules offline'];
    if (level.signal==='reached') return ['reached','Level reached'];
    if (level.signal==='rising') return ['watch','Rising fast'];
    if (rain.signal==='heavy') return ['watch','Heavy rain'];
    if (gap || level.signal==='hold'||rain.signal==='hold') return ['hold','Data gap'];
    return ['observe','Monitoring'];
  }

  function evidence() {
    const r=current;
    if (!r) {
      el('confirm').hidden=true;el('show-station').disabled=true;
      set('level-time','Previous reading');set('rain-time','Previous reading');
      set('trend','Trend withheld');el('history').hidden=true;
      set('case-note','Updates unavailable. This file is frozen. Recheck the sources.');
      set('trigger','Live checks paused');
      set('criteria','Previous observations only. Current conditions are unknown.');
      return;
    }
    el('show-station').disabled=false;
    const s=r.station,[tone,label]=cue(r);
    const height=metres(r.level.mm,s);
    const rainfall=rain(r.rain.centi_mm);
    set('number','River case · '+r.id);
    set('gauge-title',s.city+' · '+s.river);
    set('bridge',s.site+' · '+s.source);
    set('level-station','River · '+s.gauge);
    set('level-read',height);
    set('rain-station','Rain 1 h · '+s.pluviometer);
    set('rain-read',rainfall);
    for (const field of ['level','rain']) {
      const v=r[field];
      set(field+'-time',v.at?stamp(v.at,s.zone)+' · '+v.state:'Unreported');
      el(field+'-time').classList.toggle('reg-gap',v.state!=='current');
    }
    const rate=r.rate;
    set('trend',!r.native?'Trend unavailable':r.level.signal==='hold'?'Trend withheld · River reading unavailable':rate==null?'Trend withheld · Need three consecutive readings':
      'Recent change · '+(rate>0?'+':'')+(rate/1000).toFixed(3)+' m/h');
    map.history(el('history'),r);
    set('trigger',(r.native?'Rust · ':'')+label);
    el('trigger').style.color=colors[tone];
    const notes=[s.reference+' '+metres(r.level.ref,s)+'.'];
    if (s.datum==='m MSL') notes.push('MSL means mean sea level. Tides affect this gauge.');
    if (r.level.signal==='hold') notes.push('River check withheld.');
    else if (r.level.signal==='reached') notes.push('River at or above reference. Check local bulletins.');
    else if (r.level.signal==='rising') notes.push('Two rises within 0.30 m of the reference at ≥0.10 m/h.');
    else notes.push('River below reference.');
    if (r.rain.signal==='heavy') notes.push('Rain reached the 20 mm hourly review threshold.');
    else if (r.rain.signal==='hold') notes.push('Rain check withheld.');
    else notes.push('Rain below 20 mm in one hour.');
    notes.push('Research cues only. Verify locally before acting.');
    set('criteria',notes.join(' '));
    const link=document.createElement('a');
    link.target='_blank';link.rel='noreferrer';link.textContent='Source ↗';
    link.href=key==='br'?'https://monitoramento.defesacivil.itajai.sc.gov.br/monitoramento/rios?municipio_id=3':'https://www.thaiwater.net/';
    el('provider').replaceChildren('Checked '+stamp(r.checked,s.zone)+' · ',link);
    const ack=r.review;
    el('confirm').hidden=Boolean(ack)||!roles.can('acknowledge')||openedId!==r.id;
    el('confirm').disabled=writing;
    set('case-note',ack?'Reviewed by '+ack.actor+' · '+stamp(ack.at,s.zone):
      notice||(openedId!==r.id?'New evidence. Reopen this file before signing.':
        roles.can('acknowledge')?'Review records this snapshot only.':'Operator sign-in required to mark reviewed.'));
  }

  function render() {
    current=records[key];
    gauge.hidden=true;
    el('terrain').station=null;
    el('locate').disabled=button.disabled=!current;
    if (!current) {
      set('river',unavailable?'Public gauges offline':'Checking public gauges…');
      for (const id of ['stage-value','rain-value','cue','open-label']) set(id,'');
    } else {
      const s=current.station,[tone,label]=cue(current);
      const height=metres(current.level.mm,s);
      const reading=(id,title,v,value)=>{
        const age=Math.floor((serverTime-v.at)/60);
        const label=v.state!=='current'?v.state:age<1?'just now':age+' min ago';
        const small=Object.assign(document.createElement('small'),{textContent:label});
        if (v.state!=='current') small.className='reg-gap';
        el(id).replaceChildren(title+' '+value+' ',small);
      };
      button.style.setProperty('--cue',colors[tone]);
      set('river',s.river+' · '+s.gauge);
      reading('stage-value','River',current.level,height);
      reading('rain-value','Rain 1 h ·',current.rain,rain(current.rain.centi_mm));
      set('cue',(current.native?'Rust · ':'')+label);
      set('open-label','Case file ↗');
      if (mode==='map') {
        set('gauge','≋ '+(tone==='observe'?height:label));
        gauge.style.setProperty('--cue',colors[tone]);
        gauge.setAttribute('aria-label',s.city+' river case · '+label+' · '+height);
        gauge.title=s.river+' · '+label+' · Open river case';
        el('terrain').station=map.pin(gauge,current,colors[tone]);
      }
    }
    terrain.redraw();
    if (modal.open) evidence();
  }

  function showStation() {
    if (!current) return;
    if (modal.open) modal.close();
    locate(current.station.ll);
    el('terrain').scrollIntoView({block:'center'});
  }
  el('locate').onclick=el('show-station').onclick=showStation;
  gauge.onclick=button.onclick=()=>{
    if (!current) return;
    notice='';openedId=current.id;evidence();modal.showModal();
  };
  el('dismiss').onclick=()=>modal.close();
  roles.watch(()=>{if (modal.open) evidence();});
  el('confirm').onclick=async ()=>{
    if (writing||!current||current.id!==openedId||!roles.can('acknowledge')) return;
    const id=current.id;
    writing=true;evidence();
    try {
      const response=await fetch(path,{method:'POST',cache:'no-store',redirect:'error',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({key,id}),signal:AbortSignal.timeout(9000)});
      if (!response.ok) throw new Error();
      const review=await response.json();
      if (review.id!==id||current?.id!==id) throw new Error();
      current.review=review;
    } catch {
      notice='Review unconfirmed. Check the latest evidence and sign-in.';
      void refresh();
    } finally { writing=false; if (modal.open) evidence(); }
  };

  async function refresh() {
    if (pending) return;
    clearTimeout(timer);
    if (overview.hidden||document.hidden) return;
    pending=true;
    let delay=30000;
    try {
      const response=await fetch(path,{cache:'no-store',redirect:'error',signal:AbortSignal.timeout(10000)});
      if (!response.ok) throw new Error();
      const data=await response.json();
      if (!data.cases || !Number.isFinite(data.now)) throw new Error();
      records=data.cases;serverTime=data.now;
      unavailable=false;
      if (!Object.keys(records).length||Object.values(records).some(r=>serverTime-r.checked>=390)) delay=3000;
    } catch { records={};unavailable=true; }
    finally { pending=false;timer=setTimeout(()=>{void refresh();},delay); }
    render();
  }
  const wake=()=>{void refresh();};
  document.addEventListener('visibilitychange',wake);
  new MutationObserver(wake).observe(overview,{attributes:true,attributeFilter:['hidden']});
  wake();
  return (region,display)=>{key=region;mode=display;render();};
};

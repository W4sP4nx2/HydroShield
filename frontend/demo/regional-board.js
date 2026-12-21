'use strict';

(() => {
  const hosted=Boolean(document.querySelector('meta[name="hs-hosted"][content="public"]'));
  if (!hosted&&!document.querySelector('meta[name="hs-cluster"][content="local"]')) return;
  const demo=hosted?window.HydroShieldPublicAtlas:null;
  const byId=id=>document.getElementById(id);
  const el=id=>byId('reg-'+id);
  const overview=byId('indicators');
  const intro=overview.querySelector('.municipal-intro');
  const keys=['br','th','bkk'];
  const query=new URLSearchParams(location.search);
  let lastWarning;
  function warning(snapshot) {
    lastWarning=snapshot;
    if (!el('signal')) return;
    const gauge=snapshot?.signal?.river;
    const status=byId('city-state').textContent;
    const lead=gauge?.lead;
    const text=!gauge||gauge.action==='withhold'?'Withheld':
      lead==null?status:lead===0?'Band reached':'~'+lead+' min';
    el('signal').textContent='Rust · '+text;
    el('wave').title='Simulation only · '+status;
    el('wave').classList.toggle('reg-attention',Boolean(snapshot?.review&&!snapshot.review.ack_at));
  }
  if (!hosted) document.addEventListener('hs-city-warning',event=>warning(event.detail));

  async function read(key) {
    const response=await fetch('/demo/cluster/region/'+key,{cache:'no-store',redirect:'error',credentials:'omit'});
    if (!response.ok) throw new Error();
    const data=await response.json();
    if (data.region!==key||!data.sites.length||!data.bases.length||!data.terrain.startsWith('data:image/webp;base64,')) throw new Error();
    data.image=new Image();
    data.image.src=data.terrain;
    await data.image.decode();
    delete data.terrain;
    return data;
  }

  function install(packs,world) {
    const fragment=byId('regional-template').content.cloneNode(true);
    const heading=intro.querySelector('h1');
    heading.textContent='Regional board';
    const title=document.createElement('div');
    const label=Object.assign(document.createElement('p'),{className:'eyebrow',textContent:hosted?'Regional operator · Public demo':'Regional operator'});
    title.append(label,heading);
    intro.prepend(title);
    intro.append(fragment.querySelector('.reg-tools'));
    intro.after(fragment);
    const small=matchMedia('(max-width:810px)');
    const hydro=byId('hydro-bubble');
    const dock=()=>{
      if (small.matches && !overview.hidden) title.after(hydro);
      else if (hydro.parentElement===intro) byId('hydro-panel').before(hydro);
    };
    small.addEventListener('change',dock);
    new MutationObserver(dock).observe(overview,{attributes:true,attributeFilter:['hidden']});
    dock();
    intro.classList.add('reg-head');
    const board=byId('regional-board');
    const cards=overview.querySelector('.overview-cards');
    const limits=overview.querySelector('.limits-line');
    const city=byId('city-ops');
    if (!hosted) city.after(limits,cards);
    let data,base,site,mode;
    const country=el('country');
    const thaiCity=el('city');
    const fromLink=query.get('region')==='th' && query.get('city')==='bangkok'?'bkk':query.get('region');
    const allowed=key=>keys.includes(key)&&packs[key];
    const thailand=allowed('th')?'th':'bkk';
    const initial=allowed(fromLink)?fromLink:fromLink==='th'&&allowed(thailand)?thailand:keys.find(allowed);
    if (fromLink && !allowed(fromLink)) label.textContent='Region locked · Showing default';
    for (const o of country.options) o.disabled=!allowed(o.value==='th'?thailand:o.value);
    for (const o of thaiCity.options) o.disabled=!allowed(o.value);
    const globeSites={};
    for (const [key,d] of Object.entries(packs)) {
      const [lon,lat]=d.bases[0].ll;
      const thai=key!=='br';
      globeSites[key]={lat,lon,side:key==='th'?1:-1,name:d.bases[0].name,
        boundary:!thai||key===thailand?d.boundary:null,
        focus:thai?{latitude:16.3,longitude:100,zoom:1.42}:null};
    }
    const atlas=window.HydroShieldGlobe.initGlobe(el('world'),{
      sites:globeSites,world,selected:initial,onSelect:key=>changeRegion(key),
      onLocked:()=>{el('locked').textContent='Not yet unlocked';}
    });
    const terrain=window.HydroShieldTerrain(el('terrain'),s=>{
      if (s.filed) el('scenario').value=s.filed;
      select(s,'stay',Boolean(s.filed)||s===site||!el('case').hidden);
    },el('scale'));
    const setLayers=window.HydroShieldAtlasLayers.controls(el,terrain,atlas);
    const maps=!hosted&&Boolean(document.querySelector('meta[name="hs-maps"][content="embed"]'));
    el('google-btn').hidden=!maps;

    const {save,viewURL,restore}=window.HydroShieldAtlasLayers.links(el,query,()=>mode);
    let restoreView=hosted?restore:null;
    const bookmark=s=>data.region.toUpperCase()+'-'+base.id+'-'+s.id.padStart(2,'0');
    function refreshPins() {
      for (const s of data.sites) s.filed=files.filed(bookmark(s));
      el('filed').hidden=!data.sites.some(s=>s.filed);
      terrain.redraw();
    }
    const files=hosted?demo.controls(el,save,()=>data?.region):window.HydroShieldRegionalCases(el,save,refreshPins);
    const stations=hosted?null:window.HydroShieldRegionalWater(el,terrain,overview,ll=>{display('map');terrain.locate(ll);save();});

    function display(name) {
      mode=name;
      setLayers(mode,data.region);
      el('world').hidden=mode!=='globe';
      el('terrain').hidden=mode!=='map';
      stations?.(data.region,mode);
      board.querySelector('.reg-world-list').hidden=mode!=='globe';
      board.querySelector('.reg-rose').hidden=mode!=='map';
      board.querySelector('.reg-zoom').hidden=mode==='google';
      el('fit').hidden=mode!=='map';
      el('legend').hidden=mode!=='map';
      board.querySelector('.reg-credit').hidden=mode==='google';
      el('embed').hidden=mode!=='google';
      if (mode==='google'&&maps) el('embed').src='/demo/cluster/region/'+data.region+'/embed/'+site.id;
      else el('embed').removeAttribute('src');
      for (const key of ['map','globe','google']) el(key+'-btn').setAttribute('aria-pressed',String(mode===key));
      if (mode==='globe') {
        el('locked').textContent='Other regions locked';
        if (hosted) window.dispatchEvent(new Event('hydroshield-globe'));
        atlas.focus(data.region);
      }
    }

    function readings() {
      const br=!hosted&&data.region==='br';
      el('source').textContent=hosted?'Planning point · '+data.bases[0].name:br?'Surface water · 5 Oct 2026':
        data.region==='bkk'?'Bangkok · Krung Thep Maha Nakhon':'Planning point · Chiang Mai';
      el('address').textContent=hosted&&site.name!==site.address?site.name+' · '+site.address:site.address;
      el('coverage').textContent=br?'One historical sample at this point.':'No municipal readings at this planning point.';
      if (hosted) demo.summary(el,data);
      else el('values').replaceChildren();
      if (!hosted) for (const [id,name] of [['pH','pH'],['OD_mg_l','O₂ mg/L'],['DBO5_mg_l','BOD₅ mg/L'],['IQA___LABB','IQA']]) {
        const cell=document.createElement('span');
        const value=site.measures?.[id];
        cell.append(Object.assign(document.createElement('b'),{textContent:Number.isFinite(value)?value:'—'}),name);
        el('values').append(cell);
      }
      const [distance,bearing]=base.legs[data.sites.indexOf(site)];
      const heading=['N','NE','E','SE','S','SW','W','NW'][Math.round(bearing/45)%8];
      el('distance').textContent=distance?(distance/1000).toFixed(1)+' km '+heading+' · Straight line from base':'At planning base';
      el('distance').title='Rust · '+distance+' metres, initial bearing '+bearing+'°';
      const coords=p=>encodeURIComponent(p.ll.slice().reverse().map(n=>n.toFixed(6)).join(','));
      el('pin').href='https://www.google.com/maps/search/?api=1&query='+coords(site);
      el('route').href='https://www.google.com/maps/dir/?api=1&origin='+coords(base)+'&destination='+coords(site);
      el('route').hidden=distance===0;
      el('pin').title=site.ll.slice().reverse().join(', ');
    }

    function select(point,move,open=!el('case').hidden) {
      site=point;
      el('site').value=site.id;
      display('map');
      if (hosted) {
        const after=restoreView;
        demo.draw(el,terrain,data,base,site,move,()=>{after?.();save();});
        restoreView=null;
      }
      else terrain.set(data,base,site,move);
      readings();
      files.show(bookmark(site),open);
    }
    function changeRegion(key,baseId,siteId,exercise) {
      if (!allowed(key)) return;
      data=packs[key];
      country.value=key==='br'?'br':'th';
      el('city-label').hidden=key==='br';
      if (key!=='br') thaiCity.value=key;
      base=data.bases.find(b=>b.id===baseId)||data.bases[0];
      refreshPins();
      el('base').replaceChildren(...data.bases.map(b=>new Option(b.name,b.id)));
      el('base').value=base.id;
      el('site').replaceChildren(...data.sites.map(s=>new Option((key==='br'&&!hosted?s.name:s.id+' · '+s.name)+(s.name===s.address?'':' — '+s.address),s.id)));
      el('count').textContent=data.sites.length+(key==='br'&&!hosted?' samples':' locations');
      for (const k of keys) el(k).setAttribute('aria-pressed',String(k===key));
      const directed=data.sites.find(s=>s.id===siteId);
      const valid=!hosted&&Array.from(el('scenario').options).some(o=>o.value===exercise);
      el('scenario').value=valid?exercise:'FLOOD-01';
      select(directed||data.sites[base.home],directed&&directed!==data.sites[base.home]?'site':'base',valid);
    }

    for (const key of keys) {
      el(key).disabled=!allowed(key);
      el(key).onclick=()=>changeRegion(key);
    }
    el('site').onchange=e=>select(data.sites.find(p=>p.id===e.target.value),'site');
    el('base').onchange=e=>changeRegion(data.region,e.target.value);
    country.onchange=()=>changeRegion(country.value==='th'?thailand:'br');
    thaiCity.onchange=()=>changeRegion(thaiCity.value);
    el('map-btn').onclick=()=>{display('map');save();};
    el('globe-btn').onclick=()=>{display('globe');save();};
    if (maps) el('google-btn').onclick=()=>display('google');
    el('plus').onclick=()=>mode==='globe'?atlas.zoomIn():terrain.magnify(1.35);
    el('minus').onclick=()=>mode==='globe'?atlas.zoomOut():terrain.magnify(1/1.35);
    el('home').onclick=()=>{if (mode==='globe') atlas.focus(data.region);else terrain.home();save();};
    el('fit').onclick=()=>{terrain.fit();save();};
    el('copy').onclick=async ()=>{
      try {
        await navigator.clipboard.writeText(viewURL().href);
        el('copy').textContent='Copied';
        setTimeout(()=>{el('copy').textContent='Copy view';},1600);
      } catch { window.prompt('Copy this view',viewURL().href); }
    };
    if (!hosted) wireQueue();
    function wireQueue() {
      for (const k of ['holds','waiting']) {
        const card=byId('card-'+k);
        const refresh=()=>{el(k).textContent=card.textContent||'–';};
        new MutationObserver(refresh).observe(card,{childList:true,characterData:true,subtree:true});refresh();
      }
      el('wave').onclick=()=>{
        const target=byId('city-warning-title');
        target.tabIndex=-1;target.focus();target.scrollIntoView({block:'center'});
      };
      el('cases').onclick=()=>{
        if (el('case').hidden) el('file').click();
        el('scenario').focus();
        el('scenario').scrollIntoView({block:'center'});
      };
      el('actions').onclick=()=>setTimeout(()=>byId('bell').click(),0);
      window.addEventListener('storage',event=>{
        if (event.key?.startsWith('hs.board.v1.')) refreshPins();
      });
      warning(lastWarning);
    }
    if (initial===fromLink) changeRegion(initial,query.get('base'),query.get('site'),query.get('exercise'));
    else changeRegion(initial);
    if (!hosted) restore();
  }
  async function waterLayer() {
    const response=await fetch('/demo/cluster/region/globe',{cache:'no-store',redirect:'error',credentials:'omit'});
    if (!response.ok) throw new Error();
    return response.json();
  }
  if (hosted) {
    demo.start(overview,intro,install);
    return;
  }
  Promise.allSettled([...keys.map(read),waterLayer()]).then(results=>{
    const world=results.pop();
    const packs={};
    for (const result of results) if (result.status==='fulfilled') packs[result.value.region]=result.value;
    if (Object.keys(packs).length) install(packs,world.value||{});
    else intro.append(Object.assign(document.createElement('span'),{className:'muted',textContent:'Regional maps offline'}));
  }).catch(()=>{intro.append('Map unavailable');});
})();

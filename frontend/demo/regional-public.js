'use strict';

// Only the hosted page has a hashed atlas. Never fall back to a cluster URL.
window.HydroShieldPublicAtlas = (() => {
  const assets = new Map();
  let selection = 0;
  function read(url, name) {
    if (!new RegExp('^/assets/'+name+'\\.[0-9a-f]{16}\\.json$').test(url)) {
      throw new Error('Missing public map');
    }
    return fetch(url, {credentials:'omit', redirect:'error'}).then(response => {
      if (!response.ok) throw new Error('Map unavailable');
      return response.json();
    });
  }

  async function terrainFor(data) {
    const layer = await read(data.asset,'terrain-'+data.region);
    if (layer.region !== data.region || !layer.terrain.startsWith('data:image/webp;base64,')) {
      throw new Error('Invalid terrain');
    }
    const image = new Image();
    image.src = layer.terrain;
    await image.decode();
    delete layer.terrain;
    return {...layer,...data,image};
  }

  function draw(el,terrain,data,base,site,move,restore) {
    const ticket = ++selection;
    const stage = el('terrain').parentElement;
    const status = el('map-status');
    stage.setAttribute('aria-busy','true');
    status.hidden = false;
    status.textContent = 'Loading '+data.bases[0].name+'…';
    if (!assets.has(data)) assets.set(data,terrainFor(data));
    assets.get(data).then(layer => {
      if (ticket !== selection) return;
      terrain.set(layer,base,site,move);
      stage.setAttribute('aria-busy','false');
      status.hidden = true;
      restore?.();
    }).catch(() => {
      assets.delete(data);
      if (ticket !== selection) return;
      stage.setAttribute('aria-busy','false');
      status.textContent = 'Terrain unavailable. ';
      const retry = Object.assign(document.createElement('button'),{type:'button',textContent:'Try again'});
      retry.onclick = () => draw(el,terrain,data,base,site,move,restore);
      status.append(retry);
    });
  }

  function controls(el,save,selected) {
    const board = document.getElementById('regional-board');
    board.classList.add('reg-public');
    const status = document.createElement('div');
    status.id = 'reg-map-status';
    status.setAttribute('role','status');
    el('terrain').parentElement.append(status);
    el('terrain').setAttribute('aria-label','Terrain map. Select a numbered location. Arrow keys pan, plus and minus zoom, Enter opens the historical city replay.');
    el('replay').textContent = 'Flood warning replay';
    el('coverage').after(el('replay'));
    for (const selector of ['.reg-observations','.reg-tabs','.reg-queue','#reg-evidence','#reg-embed']) {
      board.querySelector(selector).hidden = true;
    }
    window.HydroShieldRegionalResults(el,selected);
    return {filed:()=>null,show(_bookmark,open) {
      save();
      if (open) el('replay').click();
    }};
  }

  function summary(el,data) {
    const result = window.HydroShieldValidation.cities[data.region].rust;
    el('coverage').textContent = 'No station readings. Historical results cover the city.';
    const lead = result.median_minutes;
    const time = lead == null ? '—' : [Math.floor(lead/60)+'h',lead%60+'m'].join(' ');
    const metric = (name,value) => {
      const cell = document.createElement('span');
      cell.append(Object.assign(document.createElement('b'),{textContent:value}),name);
      return cell;
    };
    el('values').replaceChildren(metric('Floods warned',result.hits+' / '+(result.hits+result.misses)),
      metric('Median lead',time));
  }

  function start(overview,intro,install) {
    const address = document.querySelector('meta[name="hs-atlas"]')?.content;
    if (!address) return window.HydroShieldReplayOnly();
    const observer = new MutationObserver(look);
    function look() {
      if (overview.hidden) return;
      observer.disconnect();
      const status = Object.assign(document.createElement('span'),{className:'muted',textContent:'Loading regional map…'});
      status.setAttribute('role','status');
      intro.append(status);
      Promise.resolve().then(()=>read(address,'public-atlas')).then(({regions,world}) => {
        for (const key of ['br','th','bkk']) {
          const r = regions[key];
          if (r.region !== key || !r.sites.length || !r.bases.length || r.sites.some(s=>s.measures)) {
            throw new Error('Invalid public atlas');
          }
        }
        status.remove();
        install(regions,world);
      }).catch(() => {
        status.textContent = 'Regional map unavailable';
        if (!document.getElementById('reg-replay')) window.HydroShieldReplayOnly();
      });
    }
    observer.observe(overview,{attributes:true,attributeFilter:['hidden']});
    look();
  }
  return {start,draw,controls,summary};
})();

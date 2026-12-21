'use strict';

// Cartographic overlays are independent of sensor values and case state.
window.HydroShieldAtlasLayers = (() => {
  const pixel=([lon,lat],origin)=>[
    (lon+180)/360*1048576-origin[0],
    (1-Math.asinh(Math.tan(lat*Math.PI/180))/Math.PI)*524288-origin[1]];
  const degrees=(x,y,origin)=>[(x+origin[0])*360/1048576-180,
    Math.atan(Math.sinh(Math.PI*(1-(y+origin[1])/524288)))*180/Math.PI];
  const gulf=[100.59,13.541];

  function graticule(c,w,h,zoom,cx,cy,origin,screen) {
    const [west,north]=degrees(cx-w/2/zoom,cy-h/2/zoom,origin);
    const [east,south]=degrees(cx+w/2/zoom,cy+h/2/zoom,origin);
    const step=[.005,.01,.025,.05,.1,.2,.5,1].find(v=>v*2912*zoom>=98)||1;
    c.save();
    c.setLineDash([4,5]);c.lineWidth=.85;
    c.strokeStyle='#c6efdf58';
    c.fillStyle='#dcf5eb';c.font='10px system-ui';
    c.shadowColor='#00171d';c.shadowBlur=3;
    c.textAlign='center';c.textBaseline='middle';
    for(let lon=Math.ceil(west/step)*step;lon<east;lon+=step) {
      const [x]=screen(pixel([lon,north],origin));
      c.beginPath();c.moveTo(x,0);c.lineTo(x,h);c.stroke();
      if (x>50&&x<w-60) c.fillText(Math.abs(lon).toFixed(3)+'°'+(lon<0?'W':'E'),x,h-73);
    }
    for(let lat=Math.ceil(south/step)*step;lat<north;lat+=step) {
      const [,y]=screen(pixel([west,lat],origin));
      c.beginPath();c.moveTo(0,y);c.lineTo(w,y);c.stroke();
      if (y>72&&y<h-60) c.fillText(Math.abs(lat).toFixed(3)+'°'+(lat<0?'S':'N'),44,y-8);
    }
    c.restore();
  }

  function water(c,layers,stroke,enabled) {
    if (layers.ocean) {
      c.fillStyle='#0b526a';c.fill(layers.ocean);
      stroke('coast','#0f6e81',11);
      stroke('coast','#86dbd2',2.3);
    }
    // Retain the base hydrography when the detailed outlines are off.
    if (enabled) {
      stroke('creek','#65d7d17d',.85);
      if (layers.canal) stroke('canal','#55ccd5c9',1.12);
    }
    stroke('river','#10373d',3.3);
    stroke('river','#5ecbc5',1.65);
    c.fillStyle='#248497';c.fill(layers.water);
    if (enabled) stroke('water','#82e3d8',.9);
    stroke('main','#102c32',8.6);
    if (enabled) stroke('main','#89ede0',6.7);
    stroke('main','#2094aa',4.4);
    if (enabled) stroke('main','#a3f6ec',.9);
  }

  function waterLabels(c,region,screen,clear,occupied,w,h,zoom) {
    c.save();c.textAlign='center';c.textBaseline='middle';c.lineJoin='round';
    c.strokeStyle='#05242ef0';c.lineWidth=4;c.fillStyle='#b2fcff';
    const written=new Set();
    const entries=region.region==='bkk'?[['Gulf of Thailand',...pixel([100.59,13.497],region.origin),'sea'],
      ...region.waterways]:region.waterways||[];
    for(const [name,u,v,kind] of entries) {
      if(written.has(name)||written.size>=(w<520?3:6)) continue;
      const major=kind==='main'||kind==='sea';
      if(!major&&zoom<.82) continue;
      const [x,y]=screen([u,v]);
      if(y<64||y>h-53) continue;
      c.font=kind==='sea'?'italic bold 17px Georgia,serif':major?'italic bold 14px Georgia,serif':'italic 12px Georgia,serif';
      const pad=c.measureText(name).width/2+4;
      if(x<pad+16||x>w-pad-16||!clear(x,y,pad,10)) continue;
      c.strokeText(name,x,y);c.fillText(name,x,y);
      occupied.push([x,y,pad,13]);written.add(name);
    }
    c.restore();
  }

  function world(c,project,layers,sites) {
    c.save();
    c.lineJoin='round';
    for(const [kind,ink,width] of [['coast','#a6e2ee8f',.7],['lake','#91dce0aa',.8],['river','#61d6ffb8',1]]) {
      c.beginPath();
      for(const line of layers[kind]||[]) {
        let started=false;
        for(let i=0;i<line.length;i+=2) {
          const p=project(line[i+1],line[i]);
          if(!p){started=false;continue;}
          if(started)c.lineTo(...p);
          else c.moveTo(...p);
          started=true;
        }
      }
      c.strokeStyle=ink;c.lineWidth=width;c.stroke();
    }
    // This thin gold connection is geographic context, never a routing instruction.
    const a=sites.th,b=sites.bkk;
    if (a&&b) {
      const p=project(a.lat,a.lon),q=project(b.lat,b.lon);
      if(p&&q) {
        c.beginPath();c.moveTo(...p);c.lineTo(...q);c.setLineDash([3,3]);
        c.strokeStyle='#ffe197';c.lineWidth=1.6;c.stroke();
      }
    }
    c.restore();
  }

  function controls(el,terrain,atlas) {
    const update=()=>{
      const options={water:el('waterlines').checked,grid:el('grid').checked};
      terrain.overlays(options);atlas.overlays(options);
    };
    el('waterlines').onchange=el('grid').onchange=update;
    el('coast').onclick=()=>{
      el('waterlines').checked=true;update();terrain.coast();
      el('layers').open=false;el('terrain').focus({preventScroll:true});
    };
    const panel=el('layers');
    document.addEventListener('pointerdown',event=>{if (!panel.contains(event.target)) panel.open=false;});
    panel.addEventListener('keydown',e=>{
      if (e.key==='Escape'){panel.open=false;panel.querySelector('summary').focus();}
    });
    return (mode,region)=>{
      panel.open=false;
      panel.hidden=mode==='google';
      el('coast').hidden=mode!=='map'||region!=='bkk';
      el('layer-note').textContent=mode==='globe'?'Rivers, lakes and coasts':'Rivers, canals and shorelines';
    };
  }

  // Share public city and layer choices. Never carry credentials or review IDs.
  function links(el,query,mode) {
    function viewURL() {
      const url=new URL(location.pathname,location.origin);
      const params=url.searchParams;
      url.hash='indicators';
      params.set('region',el('country').value);
      if (el('country').value==='th') params.set('city',el('city').value==='bkk'?'bangkok':'chiang-mai');
      params.set('base',el('base').value);
      params.set('site',el('site').value);
      if (!el('case').hidden) params.set('exercise',el('scenario').value);
      const extent=el('terrain').dataset.extent;
      if (mode()==='globe') params.set('view','globe');
      else if (extent==='gulf'||extent==='all') params.set('view',extent);
      for (const key of ['grid','waterlines']) if (!el(key).checked) params.set(key,'off');
      return url;
    }
    function save() {
      const url=new URL(location.href);
      for (const k of ['region','city','base','site','exercise','view','grid','waterlines']) url.searchParams.delete(k);
      for (const [k,v] of viewURL().searchParams) url.searchParams.set(k,v);
      history.replaceState(history.state,'',url);
    }
    function restore() {
      const view=query.get('view');
      if (view==='globe') el('globe-btn').click();
      else if (view==='gulf'&&!el('coast').hidden) el('coast').click();
      else if (view==='all') el('fit').click();
      for (const key of ['grid','waterlines']) if (query.get(key)==='off'&&el(key).checked) el(key).click();
    }
    for (const key of ['waterlines','grid']) el(key).addEventListener('change',save);
    el('coast').addEventListener('click',save);
    return {save,viewURL,restore};
  }

  return {pixel,gulf,water,waterLabels,graticule,world,controls,links};
})();

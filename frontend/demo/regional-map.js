'use strict';

// All coordinates are world pixels at z12, relative to a shared terrain origin.
window.HydroShieldTerrain = (canvas, choose, scaleLabel) => {
  const c = canvas.getContext('2d');
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const art = new WeakMap(), geo=window.HydroShieldAtlasLayers;
  let overlays={water:true,grid:true};
  let region, base, site, layers, land, w, h, cx, cy, zoom, frame, drag, anchor, hits = [];
  const screen = ([x,y]) => [(x-cx)*zoom+w/2,(y-cy)*zoom+h/2];
  const redraw = () => { if (!frame) frame = requestAnimationFrame(draw); };
  const metres = () => 38.218514 * Math.cos(base.ll[1]*Math.PI/180);

  function paths(data) {
    if (!art.has(data)) {
      const result = {};
      for (const [kind, lines] of Object.entries(data.vectors)) {
        const path = new Path2D();
        for (const line of lines) {
          path.moveTo(line[0],line[1]);
          for (let i=2; i<line.length; i+=2) path.lineTo(line[i],line[i+1]);
        }
        result[kind] = path;
      }
      art.set(data,result);
    }
    return art.get(data);
  }

  function ground() {
    c.save();
    c.translate(w/2-cx*zoom,h/2-cy*zoom);
    c.scale(zoom,zoom);
    // Dark grid marks the edge of the local extract when fitting distant points.
    const grid = new Path2D();
    for (let i=-4096;i<=6144;i+=160) {
      grid.moveTo(i,-4096);grid.lineTo(i,6144);
      grid.moveTo(-4096,i);grid.lineTo(6144,i);
    }
    c.lineWidth=1/zoom;c.strokeStyle='#8bb7b72b';c.stroke(grid);
    c.drawImage(land,0,0);
    c.lineJoin = c.lineCap = 'round';
    function stroke(layer, color, width) {
      c.lineWidth = width/Math.sqrt(zoom);
      c.strokeStyle = color;
      c.stroke(layers[layer]);
    }
    if (zoom>.65) stroke('track','#e8c98d52',.82);
    stroke('road','#16282ec7',2.7);
    stroke('road','#f2cf8aa6',1.16);
    geo.water(c,layers,stroke,overlays.water);
    c.restore();
    if (overlays.grid) geo.graticule(c,w,h,zoom,cx,cy,region.origin,screen);
    const shade=c.createRadialGradient(w/2,h/2,h*.21,w/2,h/2,Math.hypot(w,h)*.52);
    shade.addColorStop(0,'#051a2000');
    shade.addColorStop(1,'#03131eca');
    c.fillStyle = shade;c.fillRect(0,0,w,h);
    c.strokeStyle='#cfb17280';
    c.lineWidth=1;c.strokeRect(7.5,7.5,w-15,h-15);
    for (const x of [0,w]) for (const y of [0,h]) {
      c.save();c.translate(x,y);c.scale(x?-1:1,y?-1:1);
      c.strokeStyle='#dec693';c.lineWidth=1.4;
      c.stroke(new Path2D('M7 39V22L22 7H39M12 12L18 12L12 18Z'));
      c.restore();
    }
  }

  function disc(x,y,r,ink,edge,width) {
    c.beginPath();c.arc(x,y,r,0,2*Math.PI);
    c.fillStyle=ink;c.fill();c.strokeStyle=edge;c.lineWidth=width;c.stroke();
  }

  function flag(x,y) {
    c.save();
    c.translate(x,y);
    c.shadowColor='#011016';c.shadowBlur=6;
    disc(0,0,5,'#e8be6b','#112632',2);
    c.fillStyle='#083639';c.strokeStyle='#f6d394';c.lineWidth=1.6;
    const shield=new Path2D('M0 0V-13M-14-40H14V-25Q14-18 0-11Q-14-18-14-25ZM-16-43H16');
    c.fill(shield);c.stroke(shield);
    c.fillStyle='#f8d494';
    c.fill(new Path2D('M0-36C-3-31-6-28-5-25A5.2 5.2 0 0 0 5-25C6-28 3-31 0-36'));
    c.restore();
  }

  function title(text,x,y,primary) {
    c.save();
    c.textBaseline='middle';c.textAlign='center';
    c.font=primary?'bold 16px Georgia,serif':'bold 12px Georgia,serif';
    c.letterSpacing=primary?'1.6px':'1px';
    const label=text.toUpperCase();
    const pad=c.measureText(label).width/2+5;
    const xx=clamp(x,pad+12,w-pad-12);
    c.lineJoin='round';c.lineWidth=primary?4:3;c.strokeStyle='#071d22dc';
    c.strokeText(label,xx,y);
    c.fillStyle=primary?'#ffe5aa':'#e2d9be';c.fillText(label,xx,y);
    c.restore();
    return pad;
  }

  function markers() {
    hits=[];
    const [bx,by]=screen(base.xy);
    const [sx,sy]=screen(site.xy);
    if (Math.hypot(bx-sx,by-sy)>40) {
      c.save();c.beginPath();c.moveTo(bx,by);c.lineTo(sx,sy);c.setLineDash([4,5]);
      c.strokeStyle='#ffe2a3';c.lineWidth=1.7;c.stroke();c.restore();
    }
    const occupied=[[bx,by-24,18,22],[115,31,126,28],[w-46,53,42,45],[w-35,h-108,38,110]];
    const clear=(x,y,a,b) => !occupied.some(([u,v,rx,ry])=>Math.abs(x-u)<rx+a && Math.abs(y-v)<ry+b);
    if (overlays.grid) occupied.push([w/2,h-73,w/2,7]);
    for (const point of [site,...region.sites.filter(p=>p!==site)]) {
      const [x,y]=screen(point.xy);
      if (x<0||y<0||x>w||y>h) continue;
      occupied.push([x,y,16,18]);
      hits.push({x,y,point});
    }
    const showBase = bx>0 && bx<w && by>0 && by<h;
    if (showBase) {
      const pad=base.name.length*6.6+8;
      const options=[[bx,by-59],[bx,by-84],[bx,by+43],[bx-pad-24,by-22],[bx+pad+24,by-22],[bx,by+70]];
      const spot=options.find(([x,y])=>x>pad&&x<w-pad&&y>22&&y<h-23&&clear(x,y,pad,11));
      if (spot) occupied.push([...spot,title(base.name,...spot,true),14]);
    }
    canvas.gaugePoint=canvas.station?.(c,region,screen,clear,occupied,w,h);
    if (overlays.water) geo.waterLabels(c,region,screen,clear,occupied,w,h,zoom);
    for (const loc of [...region.bases,...region.labels]) {
      if (loc===base) continue;
      const [x,y]=screen(loc.xy || geo.pixel(loc.ll,region.origin));
      if (x<70 || x>w-70 || y<46 || y>h-55 || !clear(x,y,loc.name.length*4.4,12)) continue;
      occupied.push([x,y,title(loc.name,x,y,false),18]);
    }
    if (showBase) flag(bx,by);
    const painted=[];
    for (const {x,y,point} of hits) {
      const active=point===site;
      if (!active && painted.some(([u,v])=>Math.hypot(u-x,v-y)<19)) {
        if (painted.every(([u,v])=>Math.hypot(u-x,v-y)>11)) disc(x,y,3,'#8ce7d1','#071d22',1);
        continue;
      }
      painted.push([x,y]);
      if (active) disc(x,y,19,'#ffda7735','#ffdc89bd',1.3);
      disc(x,y,active?13:10,active?'#f8cf7a':'#0d3038',active?'#fff4c9':'#83d9c7',1.7);
      c.font='bold '+(active?13:11)+'px system-ui';c.textBaseline='middle';c.textAlign='center';
      c.fillStyle=active?'#132325':'#e1faf2';c.fillText(point.id,x,y+.5);
    }
    for (const {point,x,y} of hits) if (point.filed) {
      c.save();c.translate(x+10,y-10);c.rotate(Math.PI/4);
      c.fillStyle='#fce8a4';c.strokeStyle='#162029';c.lineWidth=1.5;
      c.fillRect(-4,-4,8,8);c.strokeRect(-4,-4,8,8);c.restore();
    }
    canvas.dataset.selected=site.id;
    canvas.dataset.zoom=zoom.toFixed(2);
  }

  function draw() {
    frame=0;
    if (!region || !canvas.clientWidth || !canvas.clientHeight) return;
    w=canvas.clientWidth; h=canvas.clientHeight;
    const dpr=Math.min(2,devicePixelRatio||1);
    if (canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)) {
      canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
    }
    c.setTransform(dpr,0,0,dpr,0,0);
    c.clearRect(0,0,w,h);
    cx=clamp(cx,0,land.width);cy=clamp(cy,0,land.height);
    ground();markers();
    const km=[.1,.2,.5,1,2,5,10,20].filter(v=>v*1000*zoom/metres()<99).at(-1)||.1;
    scaleLabel.textContent=km<1?Math.round(km*1000)+' m':km+' km';
    scaleLabel.style.width=(km*1000*zoom/metres())+'px';
  }

  function focus(point) {
    canvas.dataset.extent="city";
    anchor=point;[cx,cy]=point.xy;
    zoom=({br:1.28,th:.76,bkk:1.04}[region.region])*Math.min(1,(canvas.clientWidth||700)/500);
    cy-=(region.region==='bkk'&&point===base&&base===region.bases[0]?-30:13)/zoom;
    redraw();
  }

  function fit() {
    anchor=null;canvas.dataset.extent="all";
    const xs=region.sites.map(s=>s.xy[0]),ys=region.sites.map(s=>s.xy[1]);
    cx=(Math.min(...xs)+Math.max(...xs))/2;cy=(Math.min(...ys)+Math.max(...ys))/2;
    zoom=Math.min((canvas.clientWidth-108)/(Math.max(...xs)-Math.min(...xs)),
      (canvas.clientHeight-110)/(Math.max(...ys)-Math.min(...ys)));
    redraw();
  }

  function magnify(factor,x=w/2,y=h/2) {
    anchor=null;const next=clamp(zoom*factor,.2,7);
    cx+=(x-w/2)*(1/zoom-1/next);cy+=(y-h/2)*(1/zoom-1/next);zoom=next;redraw();
  }

  canvas.addEventListener('pointerdown',e=>{
    if (e.button || drag) return;
    drag={x:e.clientX,y:e.clientY,cx,cy,id:e.pointerId,moved:false};
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove',e=>{
    if (drag?.id!==e.pointerId) return;
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if (Math.hypot(dx,dy)>4) drag.moved=true;
    if (drag.moved) {anchor=null;cx=drag.cx-dx/zoom;cy=drag.cy-dy/zoom;redraw();}
  });
  canvas.addEventListener('pointerup',e=>{
    if (drag?.id!==e.pointerId) return;
    const click=!drag.moved;drag=null;
    if (!click) return;
    const d=p=>Math.hypot(p.x-e.offsetX,p.y-e.offsetY);
    const hit=hits.filter(p=>d(p)<18).sort((a,b)=>d(a)-d(b))[0];
    if (hit) choose(hit.point);
    else if (canvas.gaugePoint && d(canvas.gaugePoint)<15) canvas.gaugePoint.open();
    else if (d({x:screen(base.xy)[0],y:screen(base.xy)[1]-30})<19) focus(base);
  });
  canvas.addEventListener('lostpointercapture',()=>{drag=null;});
  canvas.addEventListener('wheel',e=>{
    if (e.ctrlKey || e.metaKey) return;
    e.preventDefault();magnify(e.deltaY<0?1.15:1/1.15,e.offsetX,e.offsetY);
  },{passive:false});
  canvas.addEventListener('keydown',e=>{
    if (e.key==='Enter') choose(site);
    else if (e.key==='Home') focus(base);
    else if (e.key==='+'||e.key==='=') magnify(1.3);
    else if (e.key==='-') magnify(1/1.3);
    else if (e.key==='ArrowLeft') cx-=40/zoom;
    else if (e.key==='ArrowRight') cx+=40/zoom;
    else if (e.key==='ArrowUp') cy-=40/zoom;
    else if (e.key==='ArrowDown') cy+=40/zoom;
    else return;
    if (e.key.startsWith("Arrow")) anchor=null;
    e.preventDefault();redraw();
  });
  new ResizeObserver(()=>anchor&&canvas.clientWidth?focus(anchor):redraw()).observe(canvas);
  return {redraw,magnify,fit,home:()=>focus(base),
    locate(ll) {focus({xy:geo.pixel(ll,region.origin)});},
    overlays(options) {overlays=options;redraw();},
    coast() {
      if (region.region!=='bkk') return;
      anchor=null;canvas.dataset.extent='gulf';
      [cx,cy]=geo.pixel(geo.gulf,region.origin);zoom=.78;redraw();
    },
    set(data,anchor,point,move) {
    region=data;base=anchor;site=point;land=data.image;layers=paths(data);
    if (move==='site') focus(site);
    else if (move==='base') focus(base);
    else {anchor=null;redraw();}
  }};
};

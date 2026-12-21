'use strict';

// Keep the station on its measured coordinates. Move only the label when other pins overlap.
window.HydroShieldRegionalStation = (() => {
  function pin(button,record,color) {
    return (c,region,screen,clear,occupied,w,h)=>{
      button.hidden=true;
      if (!record || record.key!==region.region) return;
      const [x,y]=screen(window.HydroShieldAtlasLayers.pixel(record.station.ll,region.origin));
      if (x<6 || x>w-6 || y<6 || y>h-6) return;
      const spots=[];
      for (const r of [74,110,150,194]) {
        for (const a of [-.55,.55,-2.59,2.59,0,Math.PI,-1.57,1.57]) {
          const u=Math.min(w-75,Math.max(75,x+r*Math.cos(a)));
          const v=Math.min(h-77,Math.max(82,y+r*Math.sin(a)));
          if (Math.abs(u-x)>64||Math.abs(v-y)>30) spots.push([u,v]);
        }
      }
      const spot=spots.find(([u,v])=>clear(u,v,61,20))||
        spots.find(([u,v])=>clear(u,v,48,12))||spots[0];
      if (!spot) return;
      const [u,v]=spot;
      occupied.push([u,v,60,18]);
      c.save();
      c.strokeStyle=color;c.fillStyle=color;c.lineWidth=1.4;
      c.beginPath();c.moveTo(x,y);c.lineTo(u,v);c.stroke();
      c.beginPath();c.arc(x,y,8,0,Math.PI*2);c.stroke();
      c.beginPath();c.arc(x,y,4,0,Math.PI*2);c.fill();
      c.restore();
      button.style.left=u+'px';button.style.top=v+'px';
      button.hidden=false;
      return {x,y,open:()=>button.click()};
    };
  }

  function history(canvas,record) {
    const points=record.trace;
    canvas.hidden=points.length<2;
    if (canvas.hidden) return;
    const c=canvas.getContext('2d'), w=canvas.width, h=canvas.height;
    const end=points.at(-1)[0], values=points.map(p=>p[1]);
    const hi=Math.max(...values),lo=Math.min(...values);
    const span=Math.max(100,hi-lo);
    const period=[1800,3600,10800,21600,43200].find(p=>end-points[0][0]<=p)||43200;
    const duration=period<3600?'30 min':(period/3600)+' h';
    canvas.setAttribute('aria-label','Observed river levels over '+duration+'. Breaks indicate gaps.');
    const x=t=>12+(t-end+period)*(w-24)/period;
    const y=v=>h/2-12-((v-(hi+lo)/2)/span)*(h-48);
    const step={br:300,th:3600,bkk:600}[record.key];
    c.clearRect(0,0,w,h);
    c.lineWidth=3;c.strokeStyle='#81d5ec';c.fillStyle='#81d5ec';
    let last;
    for (const [t,v] of points) {
      if (last && t-last[0]<=step*1.5) {
        c.beginPath();c.moveTo(x(last[0]),y(last[1]));c.lineTo(x(t),y(v));c.stroke();
      }
      c.beginPath();c.arc(x(t),y(v),4,0,Math.PI*2);c.fill();
      last=[t,v];
    }
    c.fillStyle='#a0baca';c.font='25px system-ui';
    c.fillText('−'+duration,10,h-4);c.textAlign='right';c.fillText('Latest',w-10,h-4);
    c.textAlign='center';c.fillText('Range '+(lo/1000).toFixed(2)+' – '+(hi/1000).toFixed(2)+' '+record.station.datum,w/2,h-4);
  }
  return {pin,history};
})();

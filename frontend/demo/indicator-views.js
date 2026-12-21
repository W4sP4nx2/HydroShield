'use strict';

(() => {
  const byId = id => document.getElementById(id);
  const top = (id, panel) => document.querySelector('#' + id + ' .page-intro').after(panel);
  top('water', byId('drinking-monitor'));
  const residual = waterEvidence.find(layer => layer.title === 'Drinking water')?.indicators
    .find(([name]) => name === 'Free chlorine residual');
  if (residual?.[2] === 'Current' && /^\d+(\.\d+)? mg\/L$/.test(residual[1])) {
    byId('water-residual').textContent = residual[1].split(' ')[0];
  }

  // This local service reads the two existing, worker-verified scenes. No live map tiles.
  if (!document.querySelector('meta[name="hs-cluster"][content="local"]')) return;
  const viewer = byId('scene-viewer');
  const choice = byId('scene-choice');
  const pair = byId('scene-pair');
  const note = byId('scene-note');
  const retry = byId('scene-retry');
  top('evidence', viewer);
  viewer.hidden = false;
  let current;
  let displayed;
  async function show() {
    current?.abort();
    if (location.hash !== '#evidence' || document.hidden || displayed === choice.value) return;
    const controller = new AbortController();
    current = controller;
    const id = choice.value;
    displayed = null;
    pair.replaceChildren();
    retry.hidden = true;
    note.textContent = 'Loading the saved scene…';
    try {
      const response = await fetch('/agents/api/satellite', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({scene_id:id}), cache:'no-store', redirect:'error',
        signal:AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
      });
      if (!response.ok) throw new Error('Scene unavailable');
      const scene = await response.json();
      if (scene.scene_id !== id || scene.status !== 'RESEARCH_ONLY') throw new Error('Unverified scene');
      const images = await Promise.all(['Satellite image','MNDWI water index','Expert label'].map(async label => {
        const source = scene.images.find(item => item.label === label)?.src;
        if (!source?.startsWith('data:image/png;base64,')) throw new Error('View missing');
        const image = Object.assign(new Image(), {src:source, alt:label + ' · ' + id});
        await image.decode();
        const figure = document.createElement('figure');
        figure.append(image, Object.assign(document.createElement('figcaption'), {textContent:label}));
        return figure;
      }));
      if (controller.signal.aborted) return;
      pair.replaceChildren(...images);
      note.textContent = 'USA · ' + scene.observed + ' · Blue marks water · Modified Copernicus Sentinel data 2019 and Sen1Floods11 labels.';
      displayed = id;
    } catch {
      if (controller.signal.aborted) return;
      note.textContent = 'Saved imagery unavailable.';
      retry.hidden = false;
    }
  }
  for (const [node, event] of [[window,'hashchange'],[document,'visibilitychange'],[choice,'change'],[retry,'click']]) {
    node.addEventListener(event, () => { void show(); });
  }
  void show();
})();

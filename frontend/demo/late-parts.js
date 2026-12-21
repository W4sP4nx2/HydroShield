'use strict';

// On the hosted site, the large research data loads when its page first opens. The one-file local page holds everything already.
(() => {
  const plan = JSON.parse(document.getElementById('late-parts').textContent);
  const done = new Map();

  const add = (address) => new Promise((resolve, reject) => {
    const script = Object.assign(document.createElement('script'), {src: address, async: false});
    script.addEventListener('load', resolve);
    script.addEventListener('error', () => { script.remove(); reject(new Error(address)); });
    document.head.append(script);
  });

  // One after the other, because the data comes before the code that reads it. A second try skips a stored failure.
  async function part(address) {
    if (!done.has(address)) done.set(address, add(address).catch(() => add(`${address}?again=${Date.now()}`)));
    try {
      await done.get(address);
    } catch (error) {
      done.delete(address);
      throw error;
    }
  }

  async function open(view, addresses) {
    if (view.dataset.late) return;
    view.dataset.late = 'loading';
    const note = Object.assign(document.createElement('p'), {className: 'muted', textContent: 'Loading the data for this page…'});
    note.setAttribute('role', 'status');
    view.querySelector('h1').closest('.page-intro, .page-heading, h1').after(note);
    try {
      for (const address of addresses) await part(address);
      view.dataset.late = 'ready';
      note.remove();
      window.dispatchEvent(new Event('hydroshield-part'));
    } catch {
      delete view.dataset.late;
      note.textContent = 'The data for this page did not load. Check your connection, then reload the page.';
    }
  }

  window.addEventListener('hydroshield-globe', () => {
    Promise.all(plan.evidence.map(part))
      .then(() => window.dispatchEvent(new Event('hydroshield-part')))
      .catch(() => {}); // Vector boundaries and waterlines still work offline.
  });
  for (const [id, addresses] of Object.entries(plan)) {
    const view = document.getElementById(id);
    const look = () => { if (!view.hidden) void open(view, addresses); };
    new MutationObserver(look).observe(view, {attributes: true, attributeFilter: ['hidden']});
    look();
  }
})();

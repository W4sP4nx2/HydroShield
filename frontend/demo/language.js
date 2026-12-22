'use strict';

// English, Brazilian Portuguese or Thai. The page is written in English, and this script swaps the visible text from a small catalog.
// It never touches a value, a request or a stored record, so a language can't change a case, a hold or a decision.
window.HydroShieldLang = (() => {
  const CHOICES = [['en', 'EN', 'English'], ['pt-BR', 'PT-BR', 'Português (Brasil)'], ['th', 'ไทย', 'ไทย']];
  const SAVED = 'hydroshield_language';
  const NAMES = ['aria-label', 'placeholder', 'title'];
  // Research pages and developer detail stay in English.
  const ENGLISH = ['pilot', 'flood', 'evidence', 'turbidity', 'timing', 'capacity', 'duplicate-review', 'playground', 'controls'].map((id) => `#${id}`)
    .concat('.overview-research > :not(summary)', '.dev-details > :not(summary)').join(',');
  const SKIP = `script,style,code,pre,textarea,[data-keep],${ENGLISH}`;
  const ALWAYS = 'script,style,code,pre,textarea,[data-keep]';
  // The three steps, the title and the limits line of a research page are translated all the same.
  const skipped = (element) => Boolean(element.closest(element.closest('[data-translate]') ? ALWAYS : SKIP));
  const NOTES = {
    'pt-BR': 'Texto em português traduzido por máquina. Falta a revisão de um falante nativo. Páginas de pesquisa, cenários, políticas e fontes ficam em inglês.',
    th: 'ข้อความภาษาไทยแปลด้วยเครื่อง ยังไม่ได้ตรวจโดยเจ้าของภาษา หน้าวิจัย สถานการณ์ นโยบาย และแหล่งที่มาเป็นภาษาอังกฤษ',
  };
  const OR = {'pt-BR': ' ou ', th: ' หรือ '};
  const listeners = [];
  const originals = new WeakMap(); // Text node or element: what the page wrote and what is shown instead.
  const marked = new WeakSet(); // Elements that this script marked as English.
  let language = 'en';
  let exact = new Map();
  let patterns = [];
  let cache = new Map();

  const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

  function use(english, other) {
    exact = new Map();
    patterns = [];
    cache = new Map();
    for (const [key, text] of Object.entries(english)) {
      if (!other[key]) continue; // A missing entry stays in English.
      if (!/\{\d\}/.test(text)) {
        exact.set(text, other[key]);
        continue;
      }
      const order = [...text.matchAll(/\{(\d)\}/g)].map((match) => match[1]);
      const fixed = text.split(/\{\d\}/);
      const loose = !fixed[0] && fixed.join('').length < 12; // Such as "{0} of {1}". Only numbers may fill it.
      const source = fixed.map(escape).join(loose ? '([\\d.,:]+)' : '(.+?)');
      patterns.push({test: new RegExp(`^${source}$`, 's'), order, text: other[key], size: text.length});
    }
    patterns.sort((a, b) => b.size - a.size);
  }

  // Dates and decimal numbers that stand alone follow the language.
  function local(text) {
    if (language === 'th' && /^[-+]?\d+ min$/.test(text)) return text.replace('min', 'นาที');
    const day = text.match(/^(\d{4})-(\d\d)-(\d\d)([\d :]*(?:UTC)?)$/);
    if (day) return `${day[3]}/${day[2]}/${day[1]}${day[4]}`;
    return /^[-+]?\d+\.\d+(%| \S{1,5})?$/.test(text) ? (language === 'pt-BR' ? text.replace('.', ',') : text) : /^[-+]?[\d:]+ \S{1,5}$/.test(text) ? text : null;
  }

  // Return the text in the chosen language, or null when the catalog does not cover it.
  function find(text) {
    if (exact.has(text)) return exact.get(text);
    if (!/\p{L}{2}/u.test(text)) return local(text) ?? text;
    if (/^[A-Z\d-]*\d[A-Z\d-]*$/.test(text)) return text; // A name such as INTAKE-01.
    const named = text.match(/^([A-Z\d-]*\d): (.+)$/s);
    if (named && lookup(named[2]) !== null) return `${named[1]}: ${lookup(named[2])}`;
    if (text.includes(' · ')) { // Parts that are each known come first, so a pattern can't swallow its neighbour.
      const parts = text.split(' · ').map(lookup);
      if (parts.every((part) => part !== null)) return parts.join(' · ');
    }
    for (const {test, order, text: wanted} of patterns) {
      const match = text.match(test);
      if (match) return wanted.replace(/\{(\d)\}/g, (_, number) => t(match[order.indexOf(number) + 1]));
    }
    for (const joint of [' → ', ' · ']) {
      if (text.includes(joint)) return text.split(joint).map(t).join(joint);
    }
    const names = text.split(' or ');
    if (names.length > 1 && names.every((name) => exact.has(name))) return names.map(t).join(OR[language]);
    const sentences = text.split(/(?<=[.?!…]) (?=\p{Lu})/u);
    if (sentences.length > 1) {
      const found = sentences.map(find);
      if (found.every((item) => item !== null)) return found.join(' ');
    }
    return local(text);
  }

  function lookup(text) {
    if (!cache.has(text)) {
      if (cache.size > 4000) cache.clear();
      cache.set(text, find(text));
    }
    return cache.get(text);
  }

  // Translate one text. English is the fallback.
  function t(text) {
    return language === 'en' ? text : lookup(text) ?? text;
  }

  function swap(text) {
    const body = text.trim();
    if (!body) return {shown: text, known: true};
    const found = lookup(body.replace(/\s+/g, ' '));
    return found === null ? {shown: text, known: false}
      : {shown: text.slice(0, text.indexOf(body)) + found + text.slice(text.indexOf(body) + body.length), known: true};
  }

  // Text that stays English says so, for screen readers.
  function mark(element, known) {
    if (!known && !element.hasAttribute('lang')) {
      element.setAttribute('lang', 'en');
      marked.add(element);
    } else if (known && marked.has(element)) {
      element.removeAttribute('lang');
      marked.delete(element);
    }
  }

  function showText(node) {
    const parent = node.parentElement;
    if (!parent || skipped(parent)) return;
    const before = originals.get(node);
    const english = before && node.data === before.shown ? before.english : node.data;
    const {shown, known} = language === 'en' ? {shown: english, known: true} : swap(english);
    originals.set(node, {english, shown});
    if (node.data !== shown) node.data = shown;
    if (english.trim()) mark(parent, known);
  }

  function showNames(element) {
    if (skipped(element.matches('textarea') ? element.parentElement : element)) return; // A text box keeps what was typed, not its label.
    const before = originals.get(element) ?? {};
    const after = {};
    for (const name of NAMES) {
      const value = element.getAttribute(name);
      if (value === null) continue;
      const english = before[name] && value === before[name].shown ? before[name].english : value;
      const shown = language === 'en' ? english : swap(english).shown;
      after[name] = {english, shown};
      if (value !== shown) element.setAttribute(name, shown);
    }
    originals.set(element, after);
  }

  function show(root) {
    if (root.nodeType === Node.TEXT_NODE) {
      showText(root);
      return;
    }
    if (root.nodeType !== Node.ELEMENT_NODE) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) showText(walker.currentNode);
    const named = NAMES.map((name) => `[${name}]`).join(',');
    for (const element of [...(root.matches(named) ? [root] : []), ...root.querySelectorAll(named)]) showNames(element);
  }

  // Runs before the browser paints, so new text never flashes in English.
  const watcher = new MutationObserver((changes) => {
    for (const change of changes) {
      if (change.type === 'childList') change.addedNodes.forEach(show);
      else if (change.type === 'characterData') showText(change.target);
      else showNames(change.target);
    }
    watcher.takeRecords(); // Our own changes.
  });

  // The hosted page lists catalog files that the browser may keep. The local demo serves them at a fixed address.
  const kept = JSON.parse(document.querySelector('meta[name="hydroshield-catalogs"]')?.content ?? '{}');

  async function catalog(name) {
    const response = await fetch(kept[name] ?? `/i18n/${name}.json`);
    if (!response.ok) throw new Error('The language could not be loaded.');
    return response.json();
  }

  let choice = 0;

  async function choose(name) {
    const turn = ++choice;
    const words = name === 'en' ? null : await Promise.all([catalog('en'), catalog(name)]);
    if (turn !== choice) return; // A newer choice was made while this one loaded.
    if (words) use(...words);
    watcher.disconnect();
    language = name;
    document.documentElement.lang = name;
    for (const part of document.querySelectorAll(ENGLISH)) part.lang = 'en';
    for (const part of document.querySelectorAll('[data-translate]')) part.lang = name;
    show(document.body);
    if (name !== 'en') {
      watcher.observe(document.body, {childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: NAMES});
    }
    note.hidden = name === 'en';
    note.lang = name;
    note.textContent = NOTES[name] ?? '';
    for (const listener of listeners) listener(name);
  }

  function remember(name) {
    try {
      localStorage.setItem(SAVED, name); // Only the language. Never a key or a role.
    } catch {
      // Private windows may refuse. The choice then lasts until the page closes.
    }
  }

  function saved() {
    try {
      return localStorage.getItem(SAVED);
    } catch {
      return null;
    }
  }

  const note = Object.assign(document.createElement('span'), {id: 'language-note', hidden: true});
  note.dataset.keep = '';

  function build(place) {
    document.querySelector('.workspace-footer')?.append(note);
    const select = Object.assign(document.createElement('select'), {id: 'language', className: 'language'});
    select.dataset.keep = '';
    select.setAttribute('aria-label', 'Language / Idioma / ภาษา');
    for (const [name, short, full] of CHOICES) {
      const option = Object.assign(new Option(short, name), {lang: name, title: full});
      select.append(option);
    }
    select.addEventListener('change', async () => {
      const before = language;
      try {
        await choose(select.value);
        remember(select.value);
      } catch {
        select.value = before;
      }
    });
    place.append(select);
    const start = CHOICES.some(([name]) => name === saved()) ? saved() : 'en';
    if (start !== 'en') choose(start).then(() => { select.value = start; }).catch(() => {});
  }

  const place = document.getElementById('language-switcher');
  if (place && ['http:', 'https:'].includes(location.protocol)) build(place);
  // The Account page offers the same choice as the menu at the top.
  function set(name) {
    const select = document.getElementById('language');
    if (!select || select.value === name || !CHOICES.some(([known]) => known === name)) return;
    select.value = name;
    select.dispatchEvent(new Event('change'));
  }

  return {t, set, current: () => language, watch: (listener) => listeners.push(listener)};
})();

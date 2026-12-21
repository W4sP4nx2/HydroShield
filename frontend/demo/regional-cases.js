'use strict';

// A location is a planning bookmark. Only fixed, checked exercise IDs enter the
// workflow. Hold, decision and identity always come from the existing service.
window.HydroShieldRegionalCases = (el, save, refreshPins) => {
  const {call,available} = window.HydroShieldSupport;
  const roles = window.HydroShieldRoles;
  const inFlight = new Set();
  const receipts = new Map();
  let locationId, version=0, evidence, trace, key, detachable=false;
  const scenario = () => el('scenario').value;
  const engine = () => el('engine').value;
  const note = text => {el('receipt').textContent=text;};
  function controls() {
    el('review').disabled = !evidence || !roles.can('view') || !evidence.engines[engine()] ||
      inFlight.has(key) || Boolean(trace);
    el('new').hidden=!detachable||inFlight.has(key);
    el('decision').hidden = !trace || trace==='pending';
    el('review').textContent = inFlight.has(key)?'Running…':trace?'Filed':'Run review';
  }
  roles.watch(controls);

  async function check(id) {
    const state=await available();
    if (id.startsWith('SAT-')) {
      if (!state.satellite.scenes.includes(id)) throw new Error();
      const s=await call('satellite',{scene_id:id});
      if (s.scene_id!==id || s.status!=='RESEARCH_ONLY' || !s.evidence_sha256) throw new Error();
      return {digest:s.evidence_sha256,engines:state.engines,
        text:'US research image · SegFormer water '+(s.model_water*100).toFixed(1)+'% · Index '+(s.index_water*100).toFixed(1)+'%'};
    }
    const record=state.cases.find(c=>c.case_id===id);
    if (record?.data_class!=='SYNTHETIC' || record.state!=='HELD' || !record.evidence_sha256) throw new Error();
    return {digest:record.evidence_sha256,engines:state.engines,
      text:'Synthetic · '+(record.facts.R3||record.facts.R2||'Held for human review')};
  }

  function remember(id,value) {
    receipts.set(id,value);
    try {localStorage.setItem(id,value);} catch { /* Memory only in a private tab. */ }
  }
  function saved(id) {
    let value=receipts.get(id);
    try {value=localStorage.getItem(id)||value;} catch { /* Restore from memory only. */ }
    return value==='pending'||/^[a-f0-9]{32}$/.test(value||'')?value:null;
  }

  function filed(bookmark) {
    return Array.from(el('scenario').options).find(opt=>{
      const receipt=saved('hs.board.v1.'+bookmark+'.'+opt.value);
      return receipt && receipt!=='pending';
    })?.value;
  }

  async function load() {
    const revision=++version, id=scenario();
    key='hs.board.v1.'+locationId+'.'+id;
    evidence=trace=null;
    detachable=false;
    el('findings').textContent='Checking local evidence…';
    el('file-id').textContent=locationId+' · Exercise only';
    el('model').textContent=id.startsWith('SAT-')?'View scene →':id==='FLOOD-01'?'Rust wave →':id==='WATER-01'?'Water case →':'Intake case →';
    note('');controls();
    try {
      const found=await check(id);
      if (revision!==version) return;
      evidence=found;
      el('findings').textContent=found.text;
      trace=saved(key);
      if (trace==='pending') {
        detachable=!inFlight.has(key);
        note('Check run history before retrying.');
      } else if (trace) {
        const result=await call('runs/'+trace);
        if (revision!==version) return;
        if (result.run.trace_id!==trace||result.run.case_id!==id||result.run.mode!=='RULES_ONLY') throw new Error();
        detachable=Boolean(result.decision);
        note((result.decision||'Held for a person')+' · '+trace.slice(0,8));
      } else {
        note(found.engines[engine()]?'Local rules · No regional readings sent.':'Engine unavailable');
      }
    } catch {
      if (revision!==version) return;
      detachable=Boolean(trace);
      evidence=trace=null;
      el('findings').textContent='Exercise unavailable. Check local service and run history.';
      note('No new review sent.');
    }
    controls();
  }

  async function review() {
    if (el('review').disabled) return;
    const slot=key, id=scenario(), selected=engine(), digest=evidence.digest;
    inFlight.add(slot);controls();
    let sent=false;
    try {
      const fresh=await check(id);
      if (slot!==key || el('case').hidden || !roles.can('view') || !fresh.engines[selected] ||
          digest!==fresh.digest || saved(slot)) throw new Error();
      sent=true;
      remember(slot,'pending');
      const result=await call('review',{case_id:id,engine:selected,question:'Which evidence still needs review?'});
      if (result.case_id!==id || result.evidence_sha256!==digest || !/^[a-f0-9]{32}$/.test(result.review_id) ||
          !result.hold || result.mode!=='RULES_ONLY' || result.human_decision!=='AWAITING') throw new Error();
      remember(slot,result.review_id);
      refreshPins();
      window.HydroShieldAgentActivity.record(result);
      void window.HydroShieldRuns.load();
      void window.HydroShieldCards.load();
      window.HydroShieldOverviewCards.load();
      if (slot===key) {
        trace=result.review_id;
        note('Held for a person · '+trace.slice(0,8));
      }
    } catch {
      if (slot===key) {
        evidence=null;
        if (sent) {trace='pending';detachable=true;}
        note(sent?'Unconfirmed. Check run history.':'Reopen this file to verify evidence.');
      }
    } finally {
      inFlight.delete(slot);
      controls();
    }
  }

  function toggle(open) {
    el('data').hidden=open;
    el('case').hidden=!open;
    el('file').setAttribute('aria-pressed',String(open));
    el('info').setAttribute('aria-pressed',String(!open));
    if (open) void load();
    else {version++;key=null;}
    save();
  }
  el('new').onclick=()=>{
    if (!detachable || inFlight.has(key)) return;
    if (!window.confirm('Keep the old run in history and clear this browser’s shortcut? No review will run until requested.')) return;
    receipts.delete(key);
    try { localStorage.removeItem(key); } catch { /* Private tab */ }
    refreshPins();
    void load();
  };
  el('decision').onclick=()=>{
    const run=trace;
    window.addEventListener('hashchange',async ()=>{
      if (location.hash!=='#agent-contract') return;
      await window.HydroShieldTeam.open(run);
      document.getElementById('duty-person').focus();
    },{once:true});
    location.hash='agent-contract';
  };
  el('ask').onclick=()=>window.HydroShieldSupport.explain(scenario());
  el('model').onclick=()=>{
    const id=scenario();
    if (id.startsWith('SAT-')) {
      const scene=document.getElementById('scene-choice');
      scene.value=id;
      scene.dispatchEvent(new Event('change'));
      location.hash='evidence';
    } else if (id==='FLOOD-01') document.getElementById('city-wave').click();
    else location.hash=id==='WATER-01'?'water':'operations';
  };
  el('file').onclick=()=>toggle(true);
  el('info').onclick=()=>toggle(false);
  el('scenario').onchange=()=>{save();void load();};
  el('engine').onchange=()=>void load();
  el('review').onclick=()=>void review();
  window.addEventListener('hashchange',()=>{
    if (location.hash==='#indicators'&&!el('case').hidden) void load();
  });
  return {filed, show(bookmark,open){
    locationId=bookmark;
    toggle(open);
  }};
};

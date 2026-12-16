'use strict';

// Download receipts and handoffs, and check that no earlier record was changed.
(() => {
  const byId = (id) => document.getElementById(id);
  const say = (text) => { byId('records-status').textContent = text; };

  byId('records-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const {name, format, from, to} = Object.fromEntries(new FormData(event.currentTarget));
    const query = new URLSearchParams({format, ...(from && {from}), ...(to && {to})});
    try {
      const response = await fetch(`/agents/api/exports/${name}?${query}`, {cache: 'no-store'});
      if (!response.ok) throw new Error((await response.json()).error ?? 'The export failed.');
      const link = Object.assign(document.createElement('a'), {
        href: URL.createObjectURL(await response.blob()), download: `hydroshield-${name}.${format}`});
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      say(`Downloaded ${link.download}.`);
    } catch (error) {
      say(error.message);
    }
  });

  window.HydroShieldRoles.watch((role) => {
    const may = window.HydroShieldRoles.can('export_records');
    byId('records-export').disabled = !may;
    byId('records-role').textContent = may ? '' : `Only this role can download records: ${window.HydroShieldRoles.who('export_records')}. Your role is ${role.name}.`;
  });

  byId('records-verify').addEventListener('click', async () => {
    try {
      const check = await window.HydroShieldAgentReview.call('exports/verify');
      say(check.status === 'INTACT'
        ? `No change found in ${check.rows} records (${check.store}). Last hash ${check.head_sha256.slice(0, 16)}.`
        : `Record ${check.first_broken_row} was changed, removed or moved. Do not rely on this log.`);
    } catch (error) {
      say(error.message);
    }
  });
})();

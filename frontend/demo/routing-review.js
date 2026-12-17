'use strict';

window.HydroShieldRoutingReview = (() => {
  const root = '/demo/routing-review';

  function node(tag, text, className) {
    const item = document.createElement(tag);
    if (text !== undefined) item.textContent = text;
    if (className) item.className = className;
    return item;
  }

  async function request(path, options) {
    const response = await fetch(path, {cache: 'no-store', ...options});
    const payload = await response.json();
    if (!response.ok) {
      throw new Error(typeof payload.detail === 'string' ? payload.detail : 'The routing request was rejected.');
    }
    return payload;
  }

  function jsonPost(data) {
    return {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(data),
    };
  }

  async function sendHandoff(caseTrace) {
    const card = await request(root + '/a2a/.well-known/agent-card.json');
    const binding = card.supportedInterfaces.find((entry) =>
      entry.protocolBinding === 'HTTP+JSON' && entry.protocolVersion === '1.0');
    if (!binding) throw new Error('The routing reviewer has no matching A2A interface.');
    const endpoint = new URL(binding.url);
    if (endpoint.origin !== location.origin || endpoint.pathname !== root + '/a2a') {
      throw new Error('The routing reviewer must use this demo’s local endpoint.');
    }
    return request(endpoint.pathname + '/message:send', {
      method: 'POST',
      headers: {'A2A-Version': '1.0', 'Content-Type': 'application/a2a+json'},
      body: JSON.stringify({
        message: {
          messageId: crypto.randomUUID(),
          role: 'ROLE_USER',
          parts: [{data: {
            schema_version: 1,
            purpose: 'REVIEW_MISSED_ROUTE',
            case_id: caseTrace.case_id,
            matched_cohort_sha256: caseTrace.matched_cohort_sha256,
            case_evidence_sha256: caseTrace.case_evidence_sha256,
          }}],
        },
      }),
    });
  }

  function panel(caseTrace) {
    const section = node('section', undefined, 'routing-review');
    section.setAttribute('aria-label', 'Routing review handoff');
    const status = node('p');
    status.setAttribute('role', 'status');
    const content = node('div');
    section.append(node('h4', 'Routing review handoff'), status, content);
    if (location.protocol === 'file:') {
      status.textContent = 'Open the local demo server to rehearse routing review and approval.';
      return section;
    }

    const path = root + '/cases/' + encodeURIComponent(caseTrace.case_id);
    let busy = false;

    function action(label, run, className = 'button subtle') {
      const button = node('button', label, className);
      button.type = 'button';
      button.addEventListener('click', async () => {
        if (busy) return;
        busy = true;
        button.disabled = true;
        status.textContent = 'Processing ' + caseTrace.case_id + '…';
        try {
          await run();
          await refresh();
        } catch (error) {
          status.textContent = error.message;
          button.disabled = false;
        } finally {
          busy = false;
        }
      });
      return button;
    }

    function fields(entries) {
      const list = node('dl', undefined, 'setting-list');
      for (const [label, value] of entries) {
        const row = node('div');
        row.append(node('dt', label), node('dd', value));
        list.append(row);
      }
      return list;
    }

    function render(result) {
      if (result.state === 'NOT_SENT') {
        status.textContent = 'Send this case and its evidence digest to the synthetic routing reviewer.';
        const send = action('Send A2A handoff', () => sendHandoff(caseTrace));
        content.replaceChildren(send);
        return;
      }
      const task = result.task;
      const finding = task.artifacts[0].parts[0].data;
      if (finding.ticket.case_id !== caseTrace.case_id ||
          finding.ticket.case_evidence_sha256 !== caseTrace.case_evidence_sha256) {
        throw new Error('The routing finding belongs to different case evidence.');
      }
      content.replaceChildren(
        fields([
          ['A2A task', task.id],
          ['Routing reviewer finding', finding.summary],
          ['Proposal SHA-256', result.proposal_sha256],
          ['Audit record', result.audit_record?.record_hash || 'No audit record'],
        ]),
      );
      if (result.state === 'AUDIT_RECORDED') {
        status.textContent = 'Audit record committed after duty supervisor approval.';
        content.append(fields([
          ['Approved by', result.approval.approved_by],
          ['Recorded by', result.audit_record.committed_by],
        ]));
        return;
      }

      const proposal = {proposal_sha256: result.proposal_sha256};
      const controls = node('div', undefined, 'routing-review-actions');
      if (result.state === 'APPROVED') {
        status.textContent = 'Approved by the demo duty supervisor. The recorder can now commit.';
      } else if (!window.HydroShieldRoles.can('approve')) {
        status.textContent = `Routing task complete. Waiting for: ${window.HydroShieldRoles.who('approve')}. Sign in with that demo account at the top of the page to approve.`;
      } else {
        status.textContent = 'Routing task complete. Human approval required before the audit write.';
        const label = node('label', undefined, 'confirm-review');
        const confirmation = node('input');
        confirmation.type = 'checkbox';
        label.append(confirmation, document.createTextNode('I reviewed this exact proposal'));
        const approval = action('Approve as duty supervisor',
          () => request(path + '/approve', jsonPost({...proposal, confirmed: confirmation.checked})),
          'button primary');
        approval.disabled = true;
        confirmation.addEventListener('change', () => { approval.disabled = !confirmation.checked; });
        controls.append(label, approval);
      }
      controls.append(action('Record audit entry', () => request(path + '/commit', jsonPost(proposal))));
      content.append(controls);
    }

    async function refresh() {
      render(await request(path));
    }

    status.textContent = 'Loading routing review…';
    const load = () => { refresh().catch((error) => { status.textContent = error.message; }); };
    load();
    const follow = () => { if (section.isConnected) load(); };
    window.HydroShieldRoles.watch(follow);
    return section;
  }

  return {panel};
})();

    if (panel.interface.id === 'agent-contract-interface') {
      const shared = card.skills.filter(s => s.id === 'shared-review');
      const tags = shared.length === 1 && Array.isArray(shared[0].tags) ? shared[0].tags : [];
      const hashes = tags.filter(t => typeof t === 'string' && t.startsWith('summary_sha256:'));
      const matched = hashes.length === 1 && hashes[0] === 'summary_sha256:__SHARED__';
      const status = !shared.length ? 'Shared comparison disabled'
        : tags.includes('summary_unavailable') ? 'Unavailable at startup · check the study and restart'
        : matched ? 'Matches shared study · ' + hashes[0].split(':')[1].slice(0,12)
        : 'Revision mismatch · check the shared study and restart';
      rows.push(['Daily review limit at startup', status]);
    }

    if (panel.interface.id === 'agent-contract-interface') {
      const indicator = card.skills.filter(s => s.id === 'public-indicators');
      const tags = indicator.length === 1 && Array.isArray(indicator[0].tags) ? indicator[0].tags : [];
      function pick(key) {
        const values = tags.filter(t => typeof t === 'string' && t.startsWith(key + ':'));
        return values.length === 1 ? values[0].slice(key.length + 1) : '';
      }
      const version = pick('schema_version');
      const evidence = pick('evidence_sha256');
      const receipt = pick('receipt_sha256');
      const matched = version === '__VERSION__' && evidence === '__EVIDENCE__' && receipt === '__RECEIPT__';
      const status = !indicator.length ? 'Indicator service disabled'
        : tags.includes('receipt_unavailable') ? 'Unavailable at startup · check the study and restart'
        : matched ? 'Matches dashboard v__VERSION__ · ' + receipt.slice(0,12)
        : 'Revision mismatch · verify the configured study and restart';
      rows.push(['Indicator study at startup',status]);
    }

(() => {
  const button = document.getElementById('ts-check');
  const message = document.getElementById('ts-latest-value');
  const fmt = iso => new Date(iso).toISOString().slice(0,16).replace('T',' ') + ' UTC';
  if (!['http:', 'https:'].includes(location.protocol) || !['localhost','127.0.0.1'].includes(location.hostname)) {
    button.hidden = true;
    message.textContent = 'Open the local demo server to check USGS. The replay works offline.';
    return;
  }
  let timer;
  button.addEventListener('click',async () => {
    clearInterval(timer);
    message.textContent = 'Checking the public USGS series…';
    button.disabled = true;
    try {
      const response = await fetch('/demo/research/hackberry-bay', {
        cache:'no-store', signal:AbortSignal.timeout(15000)
      });
      if (!response.ok) throw new Error('Check failed');
      const reading = await response.json();
      const {value_fnu:value, approval_status:status, observed_at_utc:time, checked_at_utc:checked} = reading;
      if (reading.status !== 'available' || !Number.isFinite(value) || value < 0 ||
          !['Provisional','Approved'].includes(status) || !Number.isFinite(Date.parse(time)) ||
          !Number.isFinite(Date.parse(checked)) || !Number.isInteger(reading.age_seconds) ||
          reading.age_seconds < 0) throw new Error('Observation unavailable');
      const received = Date.now();
      function update() {
        const minutes = Math.floor((reading.age_seconds + Math.max(0, Date.now()-received)/1000) / 60);
        const delay = minutes >= 120 ? 'Delayed · ' : '';
        message.textContent = delay + value.toFixed(2) + ' FNU · ' + status + ' · observed ' + fmt(time)
          + ' · ' + minutes.toLocaleString('en-US') + ' min old · checked ' + fmt(checked);
      }
      update();
      timer = setInterval(update,15000);
    } catch {
      message.textContent = 'No verified reading available. USGS checks are shared for 30 minutes.';
    } finally {
      button.disabled = false;
    }
  });
})();

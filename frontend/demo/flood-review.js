(() => {
  const cameraFixture = [
    'xxggggggggxx',
    'xggggggggggx',
    'bbbbggggbbbb',
    'bwwwwwwwwwbb',
    'wwwwwwwwwwbb',
    'wwwwwwwwpppp',
    'wwwwwwpppppp',
    'xwwwwwpppppx',
  ];
  const pixels = cameraFixture.join('').split('');
  const wet = pixels.filter((pixel) => pixel === 'w').length;
  const valid = pixels.filter((pixel) => pixel !== 'x').length;
  const dryReference = 18;
  const cameraFreshnessMinutes = 2;
  const modelCheckIntervalMs = 60_000;
  const scenarios = {
    current: {ageMinutes: 1},
    stale: {ageMinutes: 7},
    abstained: {ageMinutes: 1, abstained: true},
  };

  function init(gauge) {
    const byId = (id) => document.getElementById(id);
    const level = gauge.samples.at(-1);
    const levelTime = new Date(level.time);
    const replayCutoff = new Date(levelTime.getTime() + 60_000);
    const scenario = byId('flood-scenario');
    const overlay = byId('flood-mask');
    const image = byId('flood-image');
    const disposition = byId('flood-disposition');
    const recorded = new Set();
    const refresh = byId('flood-model-refresh');
    const badge = byId('flood-service-status');
    const status = byId('flood-api-status');
    const summary = byId('summary-model-status');
    const detail = byId('summary-model-detail');
    const overviewRelease = byId('summary-model-release');
    const overviewTraining = byId('summary-model-training');
    const checkedAt = byId('summary-model-checked-at');
    const overviewRefresh = byId('summary-model-refresh');
    const docs = byId('flood-api-docs');
    const metricList = byId('flood-release-metrics');
    const targetMetricList = byId('flood-target-metrics');
    const unavailable = byId('flood-metrics-unavailable');
    let activeView;
    let statusRequest;
    let statusTimer;
    let nextModelCheck = 0;
    const metricFields = [
      'flood-training-receipt', 'flood-model-score', 'flood-model-boundary',
      'flood-model-threshold',
    ];
    const percent = (value) =>
      Number.isFinite(value) && value >= 0 && value <= 1 ? (value * 100).toFixed(1) + '%' : null;
    const utcMinute = (date) => date.toISOString().replace('T', ' ').slice(0, 16) + ' UTC';

    async function fetchReleaseMetrics(path, releaseId, releaseManifestHash, signal) {
      try {
        const response = await fetch(path, {
          cache: 'no-store', signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
        });
        if (!response.ok) return null;
        const result = await response.json();
        if (result?.release_id !== releaseId ||
            result.release_manifest_sha256 !== releaseManifestHash) return null;
        return result;
      } catch {
        return null;
      }
    }

    async function loadModelMetrics(releaseId, releaseManifestHash, synthetic, signal) {
      const result = await fetchReleaseMetrics('/edge/v1/vision/metrics', releaseId, releaseManifestHash, signal);
      const metrics = result?.metrics;
      if (signal.aborted || !metrics) return;
      const scores = {
        public_camera_grouped_checkpoint_test: 'checkpoint',
        public_camera_grouped_onnx_test: 'ONNX export',
      };
      const {evaluation_scope: scope, test_samples: samples, test_groups: groups} = metrics;
      if (!Object.hasOwn(scores, scope) || !Number.isInteger(samples) ||
          !Number.isInteger(groups) || groups < 1 || samples < groups) return;

      const timestamp = metrics.training_receipt_generated_at_utc;
      const receiptDate = typeof timestamp === 'string' && /(?:Z|[+-]\d{2}:\d{2})$/.test(timestamp)
        ? new Date(timestamp) : null;
      const hasReceiptDate = receiptDate !== null && Number.isFinite(receiptDate.getTime());
      if (hasReceiptDate) {
        byId('flood-training-receipt').textContent =
          utcMinute(receiptDate) + (synthetic ? ' · Fixture time' : '');
      }
      const frameLabel = samples === 1 ? 'frame' : 'frames';
      const groupLabel = groups === 1 ? 'group' : 'groups';
      const scoreSource = synthetic ? 'Synthetic fixture' : `Public ${scores[scope]}`;
      const cohort = `${scoreSource} · ${samples} ${frameLabel}, ${groups} ${groupLabel}`;
      const iou = percent(metrics.water_iou);
      const boundary = percent(metrics.mean_boundary_f1);
      const threshold = percent(metrics.mask_threshold);
      if (iou !== null) byId('flood-model-score').textContent = `${iou} · ${cohort}`;
      if (boundary !== null) byId('flood-model-boundary').textContent = `${boundary} · ${cohort}`;
      if (threshold !== null) byId('flood-model-threshold').textContent = `${threshold} water probability`;
      metricList.hidden = !hasReceiptDate && iou === null && boundary === null && threshold === null;
      return hasReceiptDate ? receiptDate : null;
    }

    async function loadTargetMetrics(releaseId, releaseManifestHash, signal) {
      const result = await fetchReleaseMetrics('/edge/v1/vision/target-metrics', releaseId, releaseManifestHash, signal);
      const measured = result?.measurements;
      const limits = result?.limits;
      if (signal.aborted || !measured || !limits) return;
      const {
        evaluated_frames: frames, evaluated_groups: groups, boundary_f1: f1,
        boundary_tolerance_px: tolerance, evaluated_dry_frames: dry,
        dry_false_positive_frames: falseDry, p95_ms: p95,
      } = measured;
      const {
        min_boundary_f1: minF1, min_dry_frames: minDry,
        max_dry_frame_false_positive_rate: maxDryRate, max_p95_ms: maxP95,
      } = limits;
      const dryRate = falseDry / dry;
      const integerCounts = [frames, groups, tolerance, dry, falseDry, minDry].every(Number.isSafeInteger);
      if (!integerCounts || groups < 1 || groups > frames || tolerance < 1 ||
          tolerance !== limits.boundary_tolerance_px || minDry < 1 || dry < minDry || dry > frames ||
          percent(f1) === null || percent(minF1) === null || f1 < minF1 ||
          percent(dryRate) === null || percent(maxDryRate) === null || dryRate > maxDryRate ||
          !Number.isFinite(p95) || !Number.isFinite(maxP95) || p95 <= 0 || p95 > maxP95) return;

      const fmtCount = (count, noun) => count.toLocaleString('en-US') + ' ' + noun + (count === 1 ? '' : 's');
      byId('flood-target-cohort').textContent = fmtCount(frames, 'frame') + ' · ' + fmtCount(groups, 'event group');
      byId('flood-target-boundary').textContent =
        `${percent(f1)} · ${percent(minF1)} minimum · ${tolerance} px tolerance`;
      byId('flood-target-dry').textContent =
        `${falseDry.toLocaleString('en-US')}/${dry.toLocaleString('en-US')} (${percent(dryRate)}) · ${percent(maxDryRate)} maximum`;
      byId('flood-target-p95').textContent = `${p95.toFixed(2)} ms · ${maxP95.toFixed(2)} ms maximum`;
      targetMetricList.hidden = false;
    }

    function showStatus({summaryLabel, badgeLabel, state, message, badgeTone, summaryDetail}) {
      summary.textContent = summaryLabel;
      summary.dataset.status = state;
      detail.textContent = summaryDetail;
      badge.textContent = badgeLabel;
      badge.className = 'pill ' + badgeTone;
      status.textContent = message;
    }

    const cameraViewActive = () => activeView === 'indicators' || activeView === 'flood';
    const localApiAvailable = () => ['http:', 'https:'].includes(window.location.protocol);

    function scheduleModelCheck() {
      clearTimeout(statusTimer);
      if (!cameraViewActive() || document.hidden || statusRequest || !localApiAvailable()) return;
      statusTimer = setTimeout(loadModelStatus, Math.max(0, nextModelCheck - Date.now()));
    }

    function show(view) {
      if (view === activeView) return;
      activeView = view;
      if (cameraViewActive()) loadModelStatus();
      else {
        statusRequest?.abort();
        clearTimeout(statusTimer);
      }
    }

    async function loadModelStatus() {
      if (!cameraViewActive() || document.hidden) return;
      clearTimeout(statusTimer);
      statusRequest?.abort();
      checkedAt.hidden = true;
      checkedAt.removeAttribute('datetime');
      checkedAt.textContent = '';
      overviewRelease.hidden = true;
      overviewRelease.textContent = '';
      overviewRelease.removeAttribute('title');
      overviewTraining.textContent = 'Training receipt unavailable';
      for (const field of metricFields) byId(field).textContent = 'Unavailable';
      metricList.hidden = true;
      targetMetricList.hidden = true;
      for (const value of targetMetricList.querySelectorAll('dd')) value.textContent = '';
      unavailable.textContent = 'Release metrics unavailable.';
      unavailable.hidden = false;
      docs.hidden = true;
      if (!localApiAvailable()) {
        refresh.hidden = true;
        showStatus({
          summaryLabel: 'Offline', badgeLabel: 'Model service offline', state: 'offline',
          message: 'Open the local integrated server to inspect model readiness.',
          badgeTone: 'neutral', summaryDetail: 'Local model API unavailable',
        });
        return;
      }
      overviewRefresh.hidden = false;
      const request = new AbortController();
      statusRequest = request;
      const {signal} = request;
      refresh.disabled = overviewRefresh.disabled = true;
      showStatus({
        summaryLabel: 'Checking', badgeLabel: 'Checking model service', state: 'checking',
        message: 'Checking the local model service.',
        badgeTone: 'neutral', summaryDetail: 'Checking the local model API',
      });
      try {
        const response = await fetch('/edge/v1/vision/readiness', {
          cache: 'no-store', signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
        });
        if (!response.ok) throw new Error('Model service unavailable');
        const model = await response.json();
        if (signal.aborted) return;
        if (typeof model.analysis_enabled !== 'boolean' ||
            typeof model.model_configured !== 'boolean' ||
            !Array.isArray(model.blockers) ||
            !model.blockers.every((blocker) => typeof blocker === 'string')) {
          throw new Error('Invalid model status');
        }
        const ready = model.analysis_enabled;
        const synthetic = model.evidence_basis === 'synthetic_fixture';
        const manifestHash = model.release_manifest_sha256;
        if (ready && (!model.model_configured || model.blockers.length ||
            typeof model.release_id !== 'string' || !model.release_id.trim() ||
            model.service_status !== 'READY' ||
            (!synthetic && model.evidence_basis !== 'target_site') ||
            typeof manifestHash !== 'string' || !/^[0-9a-f]{64}$/.test(manifestHash))) {
          throw new Error('Inconsistent model readiness');
        }
        const restartBlocked = Array.isArray(model.restart_blockers) &&
          model.restart_blockers.includes('ARTIFACT_MISSING:vision_model');
        const restartDetail = restartBlocked ? ' · Model file missing for restart' : '';
        const restartMessage = restartBlocked ? ' Restore the signed model file before restarting.' : '';
        const checkTime = new Date();
        const checkLabel = 'Checked ' + utcMinute(checkTime);
        checkedAt.dateTime = checkTime.toISOString();
        checkedAt.textContent = checkLabel;
        checkedAt.hidden = false;
        const checked = ' ' + checkLabel + '.';
        if (ready && synthetic) {
          showStatus({
            summaryLabel: 'Rehearsal ready', badgeLabel: 'Synthetic rehearsal ready', state: 'ready',
            message: 'The generated fixture passed the ONNX startup check.' + checked + restartMessage,
            badgeTone: 'neutral', summaryDetail: 'Generated fixture passed startup' + restartDetail,
          });
        } else if (ready) {
          showStatus({
            summaryLabel: 'Ready at last check', badgeLabel: 'Model service ready', state: 'ready',
            message: `FastAPI connected · Release ${model.release_id} passed the ONNX startup check.` + checked + restartMessage,
            badgeTone: 'teal', summaryDetail: 'Approved release passed startup' + restartDetail,
          });
        } else {
          const holdReasons = {
            RELEASE_BUNDLE_MISSING: ['Release bundle pending', 'An approved camera release is pending.'],
            VISION_RUNTIME_NOT_READY: ['Model startup failed', 'The approved ONNX model failed its startup check.'],
            VISION_TARGET_VALIDATION_MISSING: ['Target validation pending', 'The camera release needs target-site validation.'],
            VISION_TARGET_SOURCE_EVIDENCE_MISSING: ['Camera evidence missing', 'Add the approved camera evaluation, parity and device reports.'],
            VISION_TARGET_SOURCE_EVIDENCE_MISMATCH: ['Camera evidence differs', 'The camera summary differs from the signed source reports.'],
            VISION_TARGET_SOURCE_EVIDENCE_INVALID: ['Camera evidence invalid', 'The signed camera sources failed validation.'],
            VISION_TARGET_ACCEPTANCE_FAILED: ['Target validation failed', 'The camera did not meet its target acceptance limits.'],
            VISION_TARGET_RUNTIME_MISMATCH: ['Runtime settings differ', 'The camera runtime settings differ from the signed benchmark.'],
            VISION_TARGET_DEVICE_MISMATCH: ['Benchmark device differs', 'The running device differs from the camera benchmark.'],
            VISION_TARGET_RUNTIME_IDENTITY_MISMATCH: ['Runtime version differs', 'The running camera software differs from the signed benchmark.'],
            VISION_TARGET_RUNTIME_IDENTITY_UNAVAILABLE: ['Runtime identity unavailable', 'The camera service could not verify its benchmark runtime.'],
            SYNTHETIC_VISION_DISABLED: ['Rehearsal disabled', 'The signed fixture needs a local rehearsal session.'],
          };
          const reason = model.blockers.find((blocker) => Object.hasOwn(holdReasons, blocker));
          const [holdDetail, holdMessage] = reason ? holdReasons[reason] : [
            'See Flood review for status',
            'FastAPI connected · ' + (model.blockers.join(', ') || 'Analysis disabled') + '.',
          ];
          showStatus({
            summaryLabel: 'On hold', badgeLabel: 'Model service on hold', state: 'hold',
            message: holdMessage + checked,
            badgeTone: 'amber', summaryDetail: holdDetail,
          });
        }
        docs.hidden = false;
        if (ready) {
          const releaseLabel = synthetic ? 'Fixture release' : 'Release';
          overviewRelease.textContent = `${releaseLabel} ${model.release_id} · ${manifestHash.slice(0, 12)}`;
          overviewRelease.title = 'Release manifest SHA-256 ' + manifestHash;
          overviewRelease.hidden = false;
          overviewTraining.textContent = 'Checking training receipt…';
          const publicMetrics = loadModelMetrics(model.release_id, manifestHash, synthetic, signal);
          const targetMetrics = synthetic ? null : loadTargetMetrics(model.release_id, manifestHash, signal);
          const [receiptDate] = await Promise.all([publicMetrics, targetMetrics]);
          if (signal.aborted) return;
          if (receiptDate) {
            const time = document.createElement('time');
            time.dateTime = receiptDate.toISOString();
            time.textContent = utcMinute(receiptDate);
            overviewTraining.replaceChildren(
              'Training receipt generated · ', time, synthetic ? ' · Fixture time' : '',
            );
          } else {
            overviewTraining.textContent = 'Training receipt unavailable';
          }
          if (!synthetic) unavailable.textContent = 'Target-site validation metrics unavailable.';
          unavailable.hidden = synthetic ? !metricList.hidden : !targetMetricList.hidden;
        }
      } catch {
        if (signal.aborted) return;
        showStatus({
          summaryLabel: 'Offline', badgeLabel: 'Model service offline', state: 'offline',
          message: 'Could not verify model readiness. Start the local server with --edge-api or check again.',
          badgeTone: 'neutral', summaryDetail: 'Local model API unavailable',
        });
      } finally {
        if (statusRequest === request) {
          statusRequest = null;
          refresh.disabled = overviewRefresh.disabled = false;
          nextModelCheck = Date.now() + modelCheckIntervalMs;
          scheduleModelCheck();
        }
      }
    }
    const cells = pixels.map((pixel) => {
      const cell = document.createElement('span');
      cell.dataset.terrain = pixel;
      return cell;
    });
    image.replaceChildren(...cells);

    function render() {
      const frame = scenarios[scenario.value];
      const current = frame.ageMinutes <= cameraFreshnessMinutes;
      const canShowMask = current && !frame.abstained;
      if (!canShowMask) overlay.setAttribute('aria-pressed', 'false');
      overlay.disabled = !canShowMask;
      const showMask = overlay.getAttribute('aria-pressed') === 'true';
      image.classList.toggle('flood-mask-active', showMask);
      image.setAttribute('aria-label', showMask
        ? `Hand-labeled mask with ${wet} water cells and ${pixels.length - valid} excluded cells.`
        : 'Schematic intake camera view showing water, bank, access path and excluded edges.');
      byId('flood-legend').textContent = showMask
        ? 'Blue · Water. Slate · Background. Hatched · Excluded.'
        : 'Schematic camera region · Bank, access path and water.';
      const cameraTime = new Date(replayCutoff.getTime() - frame.ageMinutes * 60_000);
      byId('flood-gauge-evidence').textContent =
        `${gauge.source} · ${level.value.toFixed(2)} ${gauge.unit} at ${utcMinute(levelTime)} · ${gauge.threshold.toFixed(2)} ${gauge.unit} review limit`;
      byId('flood-camera-evidence').textContent =
        `Fixture cutoff ${utcMinute(replayCutoff)} · Camera ${utcMinute(cameraTime)} (${frame.ageMinutes} min old, limit ${cameraFreshnessMinutes} min)`;
      const inputStatus = byId('flood-input-status');
      inputStatus.className = 'pill ' + (current ? 'teal' : 'rose');
      inputStatus.textContent = current ? 'Inputs current' : 'Camera stale';
      byId('flood-mask-result').textContent = canShowMask
        ? `${wet} of ${valid} valid cells are water (${Math.round(wet / valid * 100)}%). Dry-reference scene: ${dryReference}% water in the same region. This is image coverage.`
        : frame.abstained
        ? 'Mask withheld after a simulated model abstention. The operator can review the level reading and request a manual check.'
        : 'Mask withheld because the camera frame is stale. Check the camera feed and confirm conditions manually.';
      byId('flood-model-evidence').textContent = frame.abstained
        ? 'Abstention simulation · The app keeps the current frame and level reading available and withholds the water outline.'
        : canShowMask
        ? 'Illustrative camera evidence · The hand-labeled outline and water fraction preview what the released model can support.'
        : 'Frame quality hold · The stale frame is excluded from mask display.';
      const decision = byId('flood-decision');
      decision.className = 'pill ' + (canShowMask ? 'amber' : 'rose');
      decision.textContent = canShowMask ? 'Review suspected inundation' : 'Evidence HOLD';
      byId('flood-action').textContent = canShowMask
        ? 'Compare the water outline with the visible access path, rising level and the approved site procedure. Send the evidence to the duty operator for verification and acknowledgement.'
        : frame.abstained
        ? 'Ask the duty operator for a manual check using the current level reading and site procedure.'
        : 'The level reading still needs review. Ask the duty operator for a manual check or a fresh frame before using camera evidence.';
      disposition.textContent = canShowMask ? 'Simulate operator acknowledgement' : 'Simulate manual check request';
      const recordedText = canShowMask
        ? 'Simulated acknowledgement recorded for the current packet in this browser session.'
        : 'Simulated manual check requested in this browser session. Camera evidence stays on HOLD.';
      disposition.disabled = recorded.has(scenario.value);
      byId('flood-disposition-status').textContent = disposition.disabled ? recordedText : '';
    }

    scenario.addEventListener('change', render);
    overlay.addEventListener('click', () => {
      overlay.setAttribute('aria-pressed', String(overlay.getAttribute('aria-pressed') !== 'true'));
      render();
    });
    disposition.addEventListener('click', () => {
      recorded.add(scenario.value);
      render();
    });
    refresh.addEventListener('click', loadModelStatus);
    overviewRefresh.addEventListener('click', loadModelStatus);
    document.addEventListener('visibilitychange', scheduleModelCheck);
    render();
    return {show, refresh: loadModelStatus};
  }

  window.HydroShieldFloodReview = {init};
})();

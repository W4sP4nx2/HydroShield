"""Render a self-contained, read-only comparison from the native public replay."""

from datetime import datetime, time, timedelta
from html import escape
from math import ceil, isfinite
from zoneinfo import ZoneInfo


STYLES = """
#replay-charts { margin-block: 1rem; font-variant-numeric: tabular-nums; }
#replay-charts summary { cursor: pointer; color: var(--accent); }
#replay-charts summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
#replay-charts .studies, #replay-charts .events {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 360px), 1fr));
  column-gap: 2rem; row-gap: 1rem;
}
#replay-charts figure { margin: 1rem 0 0; min-width: 0; }
#replay-charts figcaption { font-weight: 650; margin-bottom: .5rem; }
#replay-charts p, #replay-charts .hours {
  margin: .4rem 0 0; color: var(--muted); font-size: .85rem;
}
#replay-charts .scores { display: grid; gap: .4rem; }
#replay-charts .score {
  display: grid; grid-template-columns: 7rem minmax(0, 1fr) 3.8rem; gap: .4rem;
  align-items: center; font-size: .85rem;
}
#replay-charts .score > :last-child { text-align: right; }
#replay-charts .track { background: var(--border); height: .52rem; }
#replay-charts .track i { display: block; height: 100%; background: var(--muted); }
#replay-charts .track i.compare { background: var(--accent); }
#replay-charts .rain {
  display: grid; grid-template-columns: repeat(48, minmax(0, 1fr)); align-items: end;
  height: 6rem; gap: 1px; margin-top: .75rem; border-bottom: 1px solid var(--muted);
}
#replay-charts .rain i { background: var(--accent); }
#replay-charts .hours {
  display: grid; grid-template-columns: 1fr 2fr 2fr 2fr 1fr;
  font-size: .75rem; text-align: center;
}
#replay-charts .hours :first-child { text-align: left; }
#replay-charts .hours :last-child { text-align: right; }
#replay-charts .event-name { font-size: .875rem; margin-bottom: .25rem; }
#field-study { border-block: 1px solid var(--border); padding-block: .9rem; }
#field-study p { font-size: .9rem; margin: .5rem 0; }
#field-study .outcomes {
  display: grid; gap: 1rem; grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr));
  font-size: .9rem; margin: .8rem 0; font-variant-numeric: tabular-nums;
}
#field-study strong { font-size: 1.3rem; display: block; margin-top: .25rem; }
#field-study summary { color: var(--accent); cursor: pointer; }
"""


def _percentage(value: float) -> str:
    if not 0 <= value <= 1:
        raise ValueError("Indicator comparison requires a fraction from 0 to 1")
    return "&lt;0.1%" if 0 < value < .001 else f"{value:.1%}"


def _score(label: str, value: float, *, compare: bool = False) -> str:
    color = ' class="compare"' if compare else ""
    return (
        f'<div class="score"><span>{escape(label)}</span>'
        f'<span class="track" aria-hidden="true"><i{color} style="width:{value:.6%}"></i></span>'
        f'<span>{_percentage(value)}</span></div>'
    )


def _rainfall(rain: dict) -> str:
    rates = rain["half_hour_rates_mm_h"]
    window = rain["window_utc"]
    start = datetime.fromisoformat(window["start"]).astimezone(ZoneInfo("America/Sao_Paulo"))
    if (
        len(rates) != 48
        or start.date().isoformat() != rain["local_day"]
        or start.time() != time.min
        or datetime.fromisoformat(window["end"]) - start != timedelta(hours=24)
        or any(not isfinite(rate) or rate < 0 for rate in rates)
    ):
        raise ValueError("Expected a full local day of valid half-hour rainfall rates")
    peak = max(rates)
    ceiling = max(1, ceil(peak))
    peak_start = start + timedelta(minutes=30 * rates.index(peak))
    bars = []
    for step, rate in enumerate(rates):
        at = start + timedelta(minutes=30 * step)
        bars.append(f'<i title="{at:%H:%M} · {rate:.2f} mm/h" style="height:{rate / ceiling:.6%}"></i>')
    return f"""
      <figure>
        <figcaption>Blumenau · NASA rainfall on {start.date().isoformat()}</figcaption>
        <p>Peak {peak:.2f} mm/h at {peak_start:%H:%M} local time. Scale 0–{ceiling} mm/h.</p>
        <div class="rain" aria-hidden="true">{''.join(bars)}</div>
        <div class="hours" aria-hidden="true">
          <span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span>
        </div>
        <p>{rain['accumulation_mm']:.3f} mm across 48 half-hours in one IMERG cell.</p>
      </figure>"""


def _water(quality: dict) -> str:
    metrics = quality["metrics"]
    return f"""
      <figure>
        <figcaption>Lake Erie · average precision</figcaption>
        <div class="scores">
          {_score("Field only", metrics['field_only']['average_precision'])}
          {_score("Field + imagery", metrics['field_and_imagery']['average_precision'], compare=True)}
          {_score("Constant score", quality['constant_score_ap'])}
        </div>
        <p>For {quality['images_acquired_after_sampling']:d} of {quality['holdout_count']:d} samples,
        the satellite image was acquired after collection, by up to
        {quality['maximum_acquisition_lag_minutes']:.1f} minutes. Delivery times are unverified.</p>
      </figure>"""


def _flood(flood: dict) -> str:
    groups = []
    for event in flood["events"]:
        groups.append(f"""
          <div>
            <div class="event-name">{escape(event['countries'])} · {escape(event['date'])}</div>
            {_score("Post only", event['iou']['fixed_post'])}
            {_score("Transition", event['iou']['fixed_transition'], compare=True)}
          </div>""")
    return f"""
      <figure>
        <figcaption>GEOID-Flood · floodwater intersection over union (IoU)</figcaption>
        <div class="events">{''.join(groups)}</div>
        <p>Each event receives equal weight. Mean IoU was
        {_percentage(flood['event_mean_iou']['fixed_post'])} for post-event radar alone and
        {_percentage(flood['event_mean_iou']['fixed_transition'])} for the pre/post transition rule.</p>
      </figure>"""


def render_buoy_transfer(model: dict) -> str:
    cutoff = model["audit"]["cutoff_fnu"]
    splits = model["audit"]["splits"]
    results = model["forecasts_minutes"]
    example = results["30"]["example"]
    observed = datetime.fromisoformat(example["observed_at"])
    distance = example["current_fnu"] - cutoff
    direction = "above" if distance > 0 else "below" if distance < 0 else "at"
    gap = f"{abs(distance):.3f} FNU {direction}" if distance else direction
    cards = []
    for key, title in (("30", "30 minutes"), ("120", "2 hours")):
        run = results[key]
        trained = datetime.fromisoformat(run["training_completed_at_utc"])
        lora = run["metrics"]["lora"]
        persistence = run["metrics"]["persistence"]
        counts = [splits[part]["horizons"][key]["samples"] for part in ("base", "adapt", "forward")]
        cards.append(f"""
            <article class="stat">
              <span class="stat-name">{title} ahead · average precision</span>
              <strong>{lora['average_precision']:.2%} LoRA</strong>
              <span>{persistence['average_precision']:.2%} using the current reading</span>
              <span>New rises detected · {lora['rises_detected']:,} of {lora['rises_from_below_or_equal']:,}</span>
              <details>
                <summary>Forecast and sample counts</summary>
                <p>Model score {run['example']['lora_score']:.3f} at a {model['score_threshold']:.2f} cutoff.
                The later reading was {run['example']['observed_later_fnu']:.3f} FNU.</p>
                <p>{counts[0]:,} base windows · {counts[1]:,} for adaptation · {counts[2]:,} for testing.</p>
                <p>LoRA missed {lora['false_negative']:,} high readings. It predicted high for
                {lora['false_positive']:,} windows that ended at or below the threshold.</p>
                <p>Trained {trained:%Y-%m-%d} UTC. The last training window ended before
                {datetime.fromisoformat(splits['adapt']['end_exclusive']):%Y-%m-%d} on the source clock.</p>
              </details>
            </article>""")
    return f"""
        <section aria-labelledby="buoy-study-heading" id="buoy-study">
          <div class="panel-heading">
            <h2 id="buoy-study-heading">Queensland buoy · turbidity forecast</h2>
            <span class="pill amber">Site unconfirmed</span>
          </div>
          <p>Archive example · {observed:%Y-%m-%d %H:%M} source time · {example['current_fnu']:.3f} FNU
          · {gap} the {cutoff:.5f} FNU research threshold.</p>
          <div class="metrics" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr))">
            {''.join(cards)}
          </div>
          <p class="muted">The two forecasts share one archive. Test windows overlap across
          {splits['forward']['horizons']['30']['unique_days']} days. A new rise starts at or below
          the threshold and ends above it. Multiple windows can count the same episode.</p>
        </section>"""


def render_field_transfer(model: dict) -> str:
    test = model["cohorts"]["forward"]
    metrics = model["metrics"]
    names = {"base": "Frozen network", "lora": "Rank-2 LoRA", "logistic": "Logistic regression"}
    scores = []
    for method, name in names.items():
        result = metrics[method]
        scores.append(f"""<div>{name}<strong>{result['average_precision']:.1%}</strong>
            {result['true_positive']} of {test['higher_samples']} higher samples found
            in {result['selected']} reviews</div>""")
    intervals = model["lora_ap_gain_intervals"]["logistic"]["interval"]
    workloads = []
    for row in model["matched_workloads"]:
        captures = row["higher_samples_captured"]
        workloads.append(
            f"<p>At {row['review_count']} reviews, LoRA found {captures['lora']} higher samples "
            f"and logistic regression found {captures['logistic']}.</p>"
        )
    trained = datetime.fromisoformat(model["training_completed_at_utc"])
    return f"""
    <section id="field-study" aria-labelledby="field-study-heading">
      <div class="panel-heading">
        <h2 id="field-study-heading">Lake Erie · field-only average precision</h2>
        <span class="pill neutral">Research only</span>
      </div>
      <p class="muted">{test['samples']} samples at WE6 and WE9 · {test['visit_days']} dates in 2021–22 ·
      review score ≥ {model['score_threshold']:.2f}</p>
      <div class="outcomes">{''.join(scores)}</div>
      <details>
        <summary>Compare equal workloads and check training</summary>
        {''.join(workloads)}
        <p>The 95% interval for LoRA’s change in average precision versus logistic regression
        spans {100 * intervals[0]:+.1f} to {100 * intervals[1]:+.1f} percentage points.</p>
        <p>Higher means chlorophyll-a above {model['target_cutoff_ug_per_l']:.3f} µg/L in this study.
        The model used turbidity, temperature and dissolved oxygen. Samples from the earlier
        imagery comparison dates were excluded.</p>
        <p>Trained {trained:%Y-%m-%d} UTC on {model['cohorts']['base']['samples']} readings from 2018–19,
        then adapted on {model['cohorts']['adapt']['samples']} from 2020.
        ONNX matched all {model['onnx']['samples']} test classifications.</p>
      </details>
    </section>"""


def render_charts(result: dict) -> str:
    """Label the data directly, with identical zero-to-one scales on all score bars."""
    return f"""
    <style>{STYLES}</style>
    <details id="replay-charts">
      <summary>Inspect rainfall, imagery and flood results</summary>
      <div class="studies">
        {_rainfall(result['nasa_rainfall'])}
        {_water(result['water_quality'])}
      </div>
      {_flood(result['flood_model'])}
    </details>
    """

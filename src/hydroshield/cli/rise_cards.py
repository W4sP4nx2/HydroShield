"""Present historical sensor crossing forecasts from the fixed Empire Waterway study."""

from datetime import UTC, datetime
from math import isfinite


METHOD_NAMES = {
    "lora": "LoRA",
    "current": "Current FNU",
    "base": "Base model",
    "logistic": "Logistic regression",
    "slope": "Recent slope",
}

STYLES = """
#rise-study { margin-block: 1rem; font-variant-numeric: tabular-nums; }
#rise-study .metrics {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 310px), 1fr));
  align-items: start; margin-block: .85rem;
}
#rise-study p, #rise-study figure { margin: 0; }
#rise-study .study-note { color: var(--muted); font-size: .875rem; margin-top: .35rem; }
#rise-study h3 { margin-bottom: .25rem; font-size: 1rem; }
#rise-study .result, #rise-study .method {
  display: flex; align-items: baseline; justify-content: space-between;
  gap: .15rem .5rem; flex-wrap: wrap;
}
#rise-study .result + p { color: var(--muted); font-size: .85rem; }
#rise-study .comparison + .comparison { margin-top: .3rem; }
#rise-study details { border-top: 1px solid var(--border); padding-top: .6rem; }
#rise-study summary { color: var(--accent); cursor: pointer; font-weight: 600; }
#rise-study summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
#rise-study figcaption { margin-top: .8rem; font-size: .875rem; }
#rise-study .method { font-size: .875rem; margin-top: .65rem; }
#rise-study .track { height: .4rem; margin-top: .18rem; background: var(--border); }
#rise-study .track i { display: block; height: 100%; background: var(--muted); }
#rise-study .track i.lora { background: var(--accent); }
#rise-study .example { margin-top: 1rem; font-size: .875rem; }
"""


def _utc(value: str) -> datetime:
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError("The rise study requires timestamps with UTC offsets")
    return instant.astimezone(UTC)


def _comparison(key: str, result: dict, eligible: int) -> str:
    return f"""
      <div class="comparison">
        <div class="result">
          <b>{METHOD_NAMES[key]}</b>
          <strong>{result['detected']:,d} of {eligible:,d}</strong>
        </div>
        <p>{result['reviews']:,d} reviews · {result['false']:,d} false · {result['unknown']:,d} unknown</p>
      </div>"""


def _chart(methods: dict, eligible: int, observed: int) -> str:
    if not 0 <= eligible <= observed:
        raise ValueError("Eligible crossings must be a subset of observed crossings")
    rows = []
    for key, name in METHOD_NAMES.items():
        result = methods[key]
        detected = result["detected"]
        if not 0 <= detected <= eligible:
            raise ValueError("Detections must be a subset of eligible crossings")
        width = detected / observed if observed else 0
        rows.append(f"""
          <div class="method"><b>{name}</b>{detected:,d} detected</div>
          <div class="track" aria-hidden="true"><i class="{key}" style="width:{width:.6%}"></i></div>
          <p class="study-note">{result['reviews']:,d} reviews · {result['false']:,d} false · {result['unknown']:,d} unknown</p>""")
    return f"""
        <figure>
          <figcaption>Distinct crossings detected · scale 0–{observed:,d}</figcaption>
          {''.join(rows)}
        </figure>"""


def _matched(run: dict) -> str:
    methods = run["methods"]
    if "equal_budget" not in methods["lora"]:
        return ""
    matched = [methods[key]["equal_budget"] for key in ("lora", "current", "logistic")]
    if len({item["reviews"] for item in matched}) != 1:
        raise ValueError("Ranking requires equal review counts")
    lora, current, logistic = matched
    return f"""
        <p class="study-note">Ranking the whole archive at {lora['reviews']} reviews each,
        LoRA found {lora['detected']} crossings, current FNU {current['detected']}
        and logistic regression {logistic['detected']}. This comparison uses later scores.</p>"""


def _card(minutes: str, label: str, run: dict, cutoff: float, observed: int) -> str:
    eligible = run["eligible_crossings"]
    methods = run["methods"]
    trained = _utc(run["trained_at_utc"])
    example = run["example"]
    at = _utc(example["at"])
    reading = example["current_fnu"]
    score = example["score"]
    trigger = methods["lora"]["trigger"]
    if at.year != 2025 or not 0 <= reading <= cutoff or not all(map(isfinite, (score, trigger))):
        raise ValueError("Expected a valid historical example at or below the cutoff in 2025")
    gap = f"{cutoff - reading:.3f} FNU below cutoff" if reading < cutoff else "at cutoff"
    return f"""
    <article class="stat" id="rise-{minutes}" aria-labelledby="rise-{minutes}-title">
      <h3 id="rise-{minutes}-title">Within {label}</h3>
      <span class="stat-name">Distinct crossings detected / eligible</span>
      {_comparison('lora', methods['lora'], eligible)}
      {_comparison('current', methods['current'], eligible)}
      <details>
        <summary>Compare five methods and see an example</summary>
        {_chart(methods, eligible, observed)}
        {_matched(run)}
        <div class="example">
          <b>Archive example · <time datetime="{at.isoformat()}">{at:%Y-%m-%d %H:%M} UTC</time></b>
          <p>{reading:.3f} FNU · {gap}</p>
          <p>LoRA score {score:.4f} · review trigger {trigger:.4f}</p>
          <p class="study-note">LoRA trained <time datetime="{trained.isoformat()}">{trained:%Y-%m-%d} UTC</time></p>
        </div>
      </details>
    </article>"""


def render_rise_cards(study: dict) -> str:
    """Show the same daily review cap with actual workload and distinct crossings per horizon."""
    external = study.get("station_id") == "USGS-073802512"
    site = "Hackberry Bay" if external else "Empire Waterway"
    cutoff = study["cutoff_fnu"]
    if not isfinite(cutoff) or cutoff <= 0:
        raise ValueError("The turbidity cutoff must be finite and positive")
    observed = study["observed_crossings"]
    first = _utc(study["first_utc"])
    last = _utc(study["last_utc"])
    if first.year != 2025 or last.year != 2025 or first > last:
        raise ValueError("Expected a chronological 2025 study window")
    runs = study["forecasts"]
    conclusion = ""
    if all(row.get("meets_additional_trial_criteria") is False for row in runs.values()):
        conclusion = (
            f'<p><b>Keep the current reading as the benchmark.</b> LoRA missed the study targets '
            f'at both horizons. There were {runs["30"]["eligible_days"]} days with eligible readings.</p>'
        )
    return f"""
  <style>{STYLES}</style>
  <section id="rise-study" aria-labelledby="rise-study-title">
    <h2 id="rise-study-title">{site}, Louisiana · turbidity rises</h2>
    <p class="study-note">USGS · historical holdout · {first:%Y-%m-%d} to {last:%Y-%m-%d} UTC
    · {study['approved']:,d} approved readings · {observed:,d} observed crossings above {cutoff:g} FNU.</p>
    {conclusion}
    <p class="study-note">Each method can flag up to one simulated review per UTC day for each forecast horizon.</p>
    <div class="metrics">
      {_card('30', '30 minutes', runs['30'], cutoff, observed)}
      {_card('120', '2 hours', runs['120'], cutoff, observed)}
    </div>
    <p class="study-note">A crossing is eligible when it is the first rise above the cutoff in a forecast window
    with complete readings through the rise. Each crossing counts once. A false review had no crossing in time.
    Missing readings can leave the outcome unknown.</p>
  </section>"""

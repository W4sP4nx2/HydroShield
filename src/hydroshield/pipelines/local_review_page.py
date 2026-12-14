"""Render a local research handoff. No service, telemetry or automatic approval."""

from html import escape
from hashlib import sha256
from base64 import b64encode

STYLE = """
*{box-sizing:border-box} body{background:#f5f7f7;color:#152f36;margin:0;font:16px/1.55 system-ui,sans-serif}
main{max-width:1020px;margin:auto;padding:36px 22px} header{border-top:5px solid #016856;padding-top:20px}
.top{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px}
.eyebrow{font-size:13px;letter-spacing:.095em;font-weight:700;color:#006459;text-transform:uppercase}
.badge{background:#fff1ce;padding:5px 12px;color:#744310;border-radius:4px;font-size:14px;font-weight:650}
h1{font-size:clamp(28px,5vw,41px);line-height:1.14;letter-spacing:-.035em;margin:20px 0 12px}
h2{font-size:23px;line-height:1.25;letter-spacing:-.02em;margin:0 0 12px}
p{margin:8px 0 14px} section{background:white;border:1px solid #d4dfe0;border-radius:10px;padding:24px;margin:16px 0}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}.grid>*{min-width:0}
small,figcaption,footer{font-size:14px;color:#486068}
blockquote{margin:14px 0;padding:15px;background:#e4f4ef;border-left:4px solid #127966}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:15px}
td,th{border-bottom:1px solid #d4dfe0;text-align:right;padding:9px 5px;white-space:nowrap}
td:first-child,th:first-child{text-align:left}th{color:#43636c;font-weight:600}
.scroll{overflow:auto}summary{cursor:pointer;font-weight:650;color:#005f58}
figure{margin:15px 0}img{max-width:100%;height:auto;display:block;border-radius:4px;margin-bottom:7px}
#site{max-height:430px;object-fit:contain;background:#f3f6f7}
a{color:#005e70}code{font-size:13px;overflow-wrap:anywhere}
select,input,textarea,button{font:inherit;color:inherit;padding:10px;width:100%;background:white;border:1px solid #9bb1b5;border-radius:6px}
label{display:block;font-weight:600;margin:12px 0 5px}
button{background:#005f56;color:white;border:none;width:auto;padding:12px 18px;cursor:pointer;font-weight:650}
@media(max-width:720px){.grid{grid-template-columns:1fr}section{padding:16px}main{padding:20px 12px}}
"""

SCRIPT = """
document.getElementById('review').addEventListener('submit', function(e){
 e.preventDefault()
 const fields=Object.fromEntries(new FormData(this))
 const note={...fields, evidence_sha256:this.dataset.digest, recorded_utc:new Date().toISOString(),
             purpose:'local research feedback', release_authorized:false, external_action:false}
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([JSON.stringify(note,null,2)],{type:'application/json'}))
 a.download='hydroshield-feedback-'+this.dataset.digest.slice(0,12)+'.json'
 a.click()
 setTimeout(()=>URL.revokeObjectURL(a.href),1000)
 document.getElementById('status').textContent='Download requested. The evidence is unchanged.'
})
"""


def _benchmark(study):
    rows = []
    for group, result in [*study["events"].items(), ("Pooled", study["overall"])]:
        for name, metrics in result["methods"].items():
            cells = "".join(
                f"<td>{metrics[key]:.3f}</td>"
                if metrics[key] is not None
                else "<td>—</td>"
                for key in (
                    "water_iou",
                    "water_recall",
                    "mean_boundary_f1",
                    "low_contrast_recall",
                )
            )
            rows.append(
                f"<tr><td>{escape(group)} · {result['scored']}/{result['attempted']}</td><td>{escape(name)}</td>{cells}</tr>"
            )
    figures = []
    for chip in study["chips"]:
        if "preview" in chip:
            name = escape(chip["chip"])
            figures.append(f"""<figure><img src="{escape(chip["preview"])}" alt="RGB, reference water mask and four predictions for {name}">
            <figcaption>{name} · Left to right, RGB, reference, SegFormer-B0, OmniWaterMask v2, NDWI, MNDWI.</figcaption></figure>""")
    return f"""<section><h2>04 &nbsp; How well did the model transfer?</h2>
    <p>FloodPlanet pairs Sentinel-2 with independent water labels. All methods use the same pixels.
    OmniWaterMask v2 uses its RGB and near-infrared network alone. Its training overlap is unknown.
    The comparison includes existing surface water. Two chips fell below 50% coverage.</p>
    <div class="scroll"><table><thead><tr><th>Region · eligible</th><th>Method</th>
    <th>Water IoU</th><th>Recall</th><th>Boundary F1</th><th>Faint edge recall</th></tr></thead>
    <tbody>{"".join(rows)}</tbody></table></div>
    <p><small>Water IoU measures overlap. Boundary F1 averages chip scores at a three-pixel tolerance.
    Faint edges are reference boundaries with a local 8-bit intensity range of 15 or less.
    Higher scores are better. Scores here cannot establish accuracy in Brazil.</small></p>
    {"".join(figures)}
    <small>{escape(study["attribution"])} · CC BY-SA 4.0 · DOI 10.5281/zenodo.15238572</small></section>"""


def render(packet, digest):
    optical = packet["optical"]
    camera, sat = optical["camera"], optical["satellite"]
    run = packet["runs"]["trigger"]
    rag = run["rag"]
    answer = rag["response"]
    if answer:
        quote = f"""<blockquote>{escape(answer["text"])}</blockquote>
        <small>Validated excerpt · <code>{escape(answer["cited_chunk_ids"][0])}</code></small>"""
    else:
        quote = """<p role="alert">No validated model answer. Review eligible excerpts manually.</p>"""
    excerpts = "".join(
        f"<li><code>{escape(x['chunk_id'])}</code><br>{escape(x['text'])}</li>"
        for x in rag["excerpts"]
    )
    triggered = set(run["case"]["trigger_record_ids"])
    rows = "".join(
        f"""<tr><td>{escape(obs["time"][:16].replace("T", " "))}</td>
        <td>{obs["value"]:.1f}</td><td>{"Flagged" if f"trigger-sensor-{i + 1}" in triggered else "Within range"}</td></tr>"""
        for i, obs in enumerate(run["source_observations"])
    )
    control = ", ".join(
        str(x["value"]) for x in packet["runs"]["normal"]["source_observations"]
    )
    policy = packet["sensor"]
    script_hash = b64encode(sha256(SCRIPT.encode()).digest()).decode()
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'sha256-{script_hash}'; connect-src 'none'; form-action 'none'; base-uri 'none'">
<title>HydroShield · Local review</title><style>{STYLE}</style></head>
<body><main><header><div class="top"><span class="eyebrow">HydroShield &nbsp; / &nbsp; Local research replay</span>
<span class="badge">Pending human review</span></div>
<h1>Two turbidity readings crossed the sample threshold</h1>
<p>Only the sensor triggered this exercise. The camera and satellite examples come from different sites and dates.
They cannot confirm the same event or establish water safety.</p></header>
<section><div class="grid"><div><h2>01 &nbsp; Sensor evidence</h2>
<p>Empire Waterway, Louisiana · USGS 07380260</p>
<div class="scroll"><table><thead><tr><th>Observed UTC</th><th>FNU</th><th>Sample rule</th></tr></thead><tbody>{rows}</tbody></table></div>
<p><small>Research rule only. At least two of three readings with an absolute robust z score of 4 or more.
The 10–16 May 2023 baseline contains {policy["baseline_count"]} readings with a median of {policy["median"]} FNU and
a median absolute deviation of {policy["mad"]} FNU. Sensor calibration history is unavailable.</small></p>
<details><summary>Normal control</summary><p>{control} FNU. No trigger. Retrieval and generation were skipped.</p></details></div>
<div><h2>02 &nbsp; Procedure to check</h2><p>Embedded Qdrant · MiniLM · local Qwen 3.5 4B</p>
{quote}<p><small>All procedures are synthetic. Review the source wording before recording feedback.</small></p>
<details><summary>Inspect {len(rag["excerpts"])} retrieved sources</summary><ol>{excerpts}</ol></details></div></div></section>
<section><h2>03 &nbsp; Independent image checks</h2><div class="grid">
<div><h3>Sugar Creek · 30 September 2021</h3><p>ROSEBUD SD · camera frame {escape(camera["frame"])}</p>
<figure><img src="camera.png" alt="Original river photograph, reference and SegFormer prediction">
<figcaption>Original, hand label and predicted water in blue.</figcaption></figure>
<p>Water IoU <b>{camera["water_iou"]:.3f}</b> · Boundary F1 <b>{camera["boundary_f1"]:.3f}</b></p>
<p>One frame tests the image path. It cannot estimate site performance.</p>
<p><small>The published NVIDIA SegFormer-B0 checkpoint uses general scene labels.
The local model has no new water training. Blue shows water, cream shows other pixels and charcoal marks excluded pixels.</small></p></div>
<div><h3>Blumenau · 7 October 2026</h3>
<p>Copernicus Sentinel-2 · <strong>{sat["coverage"]:.1%} usable</strong></p>
<figure><img id="site" src="blumenau.png" alt="Cloudy optical scene next to a water prediction with most pixels excluded">
<figcaption>RGB and quality-masked prediction. The 5 October acquisition had no usable pixels.</figcaption></figure>
<p>Coverage falls below 50%. The whole-scene estimate is withheld. No independent local labels or paired near-infrared band are available here.</p></div>
</div></section>
{_benchmark(optical["benchmark"])}
<section><h2>05 &nbsp; Record your review</h2>
<p>Check the sensor rule, the cited instruction and the separation of sites.
Save a research note locally. This form has no release or operational authority.</p>
<form id="review" data-digest="{escape(digest)}"><div class="grid">
<div><label for="person">Reviewer initials or alias</label><input required id="person" name="reviewer" maxlength="50" pattern=".*[^ ]+.*"></div>
<div><label for="choice">Finding</label><select required id="choice" name="finding">
<option value="">Select a finding</option><option>Evidence matches the replay</option>
<option>Request correction</option><option>Insufficient evidence</option></select></div></div>
<label for="reason">Reason for the finding</label><textarea required id="reason" name="reason" rows="3" maxlength="1000"></textarea>
<button type="submit">Download local review note</button><p id="status" aria-live="polite"></p></form></section>
<footer><a href="evidence.json">Evidence and file hashes</a> · SHA-256 <code>{escape(digest)}</code>
<br>Noncommercial research · Modified Copernicus Sentinel data (2026) · ROSEBUD SD · USGS · Synthetic policies</footer>
</main><script>{SCRIPT}</script></body></html>"""

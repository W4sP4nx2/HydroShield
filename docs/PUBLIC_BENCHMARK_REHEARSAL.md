# Public benchmark rehearsal

Status: Mendeley V1 archive verified and audited. The ANA export awaits selection.  
Study class: `PUBLIC_DATA_REHEARSAL`  
Claim level: pipeline rehearsal only

## Decision

HydroShield will use two public sources to rehearse different parts of the
data-engineering lifecycle. It will not merge them into one contamination
dataset, infer missing labels, or treat public results as utility evidence.

The first source is Mendeley Data V1,
[`10.17632/wwy39n8p7z.1`](https://data.mendeley.com/datasets/wwy39n8p7z/1).
Its publisher record identifies five time-series datasets, YSI and ATI sensor
maintenance logs, five-minute measurements, version 1 and a CC BY 4.0 licence.
It is a distribution-system sensor dataset, not a laboratory-confirmed
contamination benchmark.

The second source is the official
[ANA Open Data Portal](https://dadosabertos.ana.gov.br/), which exposes water-
quantity, hydrological-monitoring and water-quality categories. The portal is
only a catalogue entry at present. A bounded station-level export, its terms,
revision, station/basin dictionary and checksum must be selected before an ANA
experiment becomes reproducible. The RNQA biochemical oxygen demand map
identifies Blumenau point `SC-7754-I-4` with 19 observations between
4 March 2019 and 15 September 2023. The published popup provides the
period and mean. HidroWeb also returned the certified Blumenau (PCD) station
`83800003`. A station-specific sample export remains pending. The separate
[municipal campaign audit](DATA_MODEL_SERVICE_READINESS.md#blumenau-river-campaign-and-satellite-coverage)
is dated October 2026 and uses the municipality's point identifiers.
[ANA DBO indicators](https://qualidadedaagua.ana.gov.br/dbo.html) ·
[HidroWeb historical stations](https://www.snirh.gov.br/hidroweb/serieshistoricas)

## Architecture

**Short alternative:** Public sources rehearse the contracts; only an
authorized utility study can measure operator or climate benefit.

```mermaid
flowchart LR
    accTitle: HydroShield public benchmark rehearsal boundary
   accDescr: Mendeley distribution-system telemetry and maintenance logs enter a source-specific ingestion contract from a verified archive. An ANA station export awaits selection and will enter its own basin and station contract. Each source is hashed, parsed and quarantined independently. Expected-observation registries produce completeness and validity counts. Chronological, location, station or basin groups are assigned before splitting, and zero group leakage is mandatory. Population stability index is diagnostic only. Conformal abstention requires a pre-registered endpoint plus a calibration split. Runtime profiling uses a frozen payload on the named 8 GB Mac. Public outputs may establish pipeline rehearsal only. Operator acknowledgement time and false reviews per eligible station-day remain reserved for an authorized future utility study.

    M["Mendeley V1<br/>telemetry + maintenance"] --> MC["Distribution-system<br/>source contract"]
    A["ANA exact export<br/>not yet selected"] --> AC["Station/basin<br/>source contract"]
    MC --> H["Immutable archive<br/>revision + SHA-256"]
    AC --> H
    H --> Q["Expected observations<br/>Cj + Vj + quarantine"]
    Q --> G["Groups before split<br/>L = 0"]
    G --> D["Diagnostics<br/>PSI + slices"]
    D --> C["Endpoint + calibration<br/>conformal abstention"]
    C --> R["Frozen local payload<br/>latency + peak RSS"]
    R --> P["Public rehearsal receipt"]
    P -. "cannot establish" .-> U["Utility pilot outcomes<br/>R_time + F_review"]
```

### Long description

1. The Mendeley and ANA sources remain separate and retain their own authority,
   units, methods, clocks and quality semantics.
2. The archive, exact revision and SHA-256 are recorded before parsing.
3. An expected-observation registry is defined independently of received rows.
   This supports completeness \(C_j\) and contract validity \(V_j\) without
   hiding missing records.
4. Dependency groups are defined before partitioning. Mendeley uses monitoring
   location, sensor system and chronological blocks. ANA requires basin,
   station and chronological blocks. Release requires \(L=0\).
5. PSI uses reference-frozen bins and remains a diagnostic; it cannot authorize
   training or delete difficult periods.
6. Conformal coverage and abstention are executable only after one endpoint,
   label meaning and calibration split are pre-registered. Maintenance windows
   may rehearse routing, but they are not contamination labels.
7. A named payload is profiled on the target Mac. The proposed 450 MB RSS and
   120 ms p95 values remain budgets until measured.
8. The resulting receipt is public-data pipeline evidence only. It does not
   support claims about potability, operator time, service continuity or
   climate impact.

## Contract-to-source mapping

| Contract | Mendeley rehearsal | ANA rehearsal | Current status |
| --- | --- | --- | --- |
| \(C_j\), completeness | Five-minute coverage around printed log times | Expected station/parameter observations from the selected export | Historical context checked. The source-wide denominator needs an independent schedule. |
| \(V_j\), source validity | Recorded units, finite values, duplicate timestamps and log-window coverage | Parameter, unit, qualifier, method and time rules | Archive audit complete. Clock and quality dictionaries remain open. |
| \(L=0\), zero group leakage | Location/sensor/chronological block | Basin/station/chronological block | Implemented guard; groups not audited |
| PSI | Reference period versus held-out period/location | Reference basins/seasons versus held-out group | Diagnostic implementation exists |
| Conformal abstention | Only for a pre-registered proxy endpoint | Only for a pre-registered station-level endpoint | Endpoint and calibration split missing |
| Edge runtime | Frozen multi-source payload | Frozen multi-station payload | Target-Mac benchmark not run |

## Outcome boundary

| Measure | Public rehearsal | Authorized utility study |
| --- | --- | --- |
| False review cases per eligible station-day | Not measurable: no independent utility denominator or adjudicated operator disposition | Headline operational-burden outcome |
| Median acknowledgement time and reduction | Not measurable: no comparable baseline or authenticated acknowledgement | Headline operator-time outcome |
| Contamination detection | Not supported by either public source as currently defined | Would require certified laboratory/sensor truth and a separate protocol |
| Climate benefit | Not demonstrated | May be estimated only after attributable operator action and service evidence |

## Mendeley archive and maintenance-log replay

The published file ID, relative archive path and SHA-256 are pinned in the
[source contract](../configs/public_benchmark_rehearsal.yaml). The audit
verified the publisher's 1,629,422-byte archive and read five sensor CSVs
and two workbooks (YSI `EXO` and `ATI`). It read the publisher's data without
running the bundled plotting script. The publisher's **Download All** ZIP
contains the inner `Codes & Datasets.zip` file that the pinned hash covers.
[Sela et al., Mendeley Data V1](https://data.mendeley.com/datasets/wwy39n8p7z/1)

| Turbidity series | Rows | Blank turbidity | Cadence finding |
| --- | ---: | ---: | --- |
| YSI datasets 1–3 (FNU) | 21,625 | 17 | All adjacent timestamps were five minutes apart |
| YSI dataset 4 (FNU) | 88,757 | 14,831 | One 4,045-minute gap |
| ATI dataset 5 (NTU) | 68,325 | 0 | 76 steps differed from five minutes, including two repeated timestamps |

The audit matches entries to candidate sensor series by instrument convention
and the printed source clock. Each context window contains the readings before
the log time. A complete 30-minute or two-hour window needs six or 24 finite,
nonnegative readings at five-minute spacing, with unique timestamps. Report
missing timestamps, irregular spacing and blank readings as distinct evidence
gaps. Keep FNU and NTU tied to their source instruments.

| Maintenance log | Entries | Within a candidate telemetry span | Both prior windows complete |
| --- | ---: | ---: | ---: |
| YSI | 42 | 30 | 25 |
| ATI | 45 | 30 | 26 |
| Total | 87 | 60 | 51 |

Twenty-five entries were outside their sensor series and two YSI entries
lacked a usable date or time. These are historical matches on an unverified
source clock. The data package needs a confirmed timezone rule, a deployment
registry and source quality semantics before utility-style joins or study-wide
completeness. Log entries record visits and observations and may include
maintenance notes. A contamination endpoint needs separate qualified labels.

From Desktop HydroShield, run the replay against the exact archive staged
in HydroShield-data. The pinned reader is installed in uv's temporary
environment. Once cached, add `--offline` for a network-free rerun.

```sh
uv run --no-sync --with openpyxl==3.1.5 hydroshield-public-benchmark \
  --config configs/public_benchmark_rehearsal.yaml \
  --data-root "$HOME/Desktop/HydroShield-data" \
  --audit-mendeley --output /tmp/mendeley-telemetry-rerun.json
```

The original receipt sits beside the source archive at
`public-benchmarks/mendeley-wwy39n8p7z-v1/mendeley-telemetry-audit-2026-12-11.json`
in HydroShield-data. With `--data-root` and without `--audit-mendeley`, the
readiness command verifies the archive from disk and reports the remaining
programme holds. Select a bounded ANA export and bind its source terms and
dictionary separately. The project still requires grouped splits, a defined
outcome and calibration evidence before fitting.

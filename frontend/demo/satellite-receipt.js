// Generated from the public satellite receipt.
const HYDROSHIELD_DEMO_EVIDENCE = {
  "schema_version": 1,
  "scope": "HISTORICAL_PUBLIC_CONTEXT",
  "case_id": "itajai_blumenau_research_aoi_v1.public-satellite-walkthrough",
  "manifest_sha256": "50c8a8f486364c6124e9b64eda45ee2038ba84c1d1a17f9613cf04d7f1a1bfe4",
  "cleaning_receipt_sha256": "98d2ec2b35b9274a43fe35ca3dd9d0690270069ec420e3ff5e543d12e5fc3bb5",
  "basin_id": "itajai_acu_research",
  "jurisdiction": "BR-SC",
  "bounds_wgs84": [
    -49.09,
    -26.95,
    -49.04,
    -26.9
  ],
  "observation_window_utc": [
    "2023-09-01T00:00:00Z",
    "2023-09-30T23:59:59Z"
  ],
  "sentinel_1": {
    "item": "S1A_IW_GRDH_1SDV_20230909T084035_20230909T084100_050248_060C75_rtc",
    "collection": "sentinel-1-rtc",
    "acquired_utc": "2023-09-09T08:40:47.532555Z",
    "valid_pixels": 283810,
    "input_pixels": 283810
  },
  "sentinel_2": {
    "item": "S2B_22JFR_20230916_0_L2A",
    "collection": "sentinel-2-l2a",
    "acquired_utc": "2023-09-16T13:29:49.249000Z",
    "valid_pixels": 283305,
    "input_pixels": 283810
  },
  "imerg": {
    "window_utc": [
      "2023-09-09T00:00:00Z",
      "2023-09-10T00:00:00Z"
    ],
    "accumulation_mm": 1.675,
    "native_grid_degrees": 0.1,
    "source_doi": "10.5067/GPM/IMERG/3B-HH/07",
    "valid_intervals": 48,
    "expected_intervals": 48,
    "cell_bounds_wgs84": [
      -49.1,
      -27.0,
      -49.0,
      -26.9
    ],
    "sample_point_wgs84": [
      -49.05,
      -26.95
    ]
  },
  "next_decision": "REQUEST_INDEPENDENT_REVIEW",
  "human_review": "NOT_REVIEWED",
  "event_validated": false,
  "operator_outcomes_measured": false,
  "claim_ceiling": "The run can prove that traceable public satellite pixels pass through the declared cleaning and equation code. It cannot prove contamination, potability, utility benefit, event causation, or target-site model performance.",
  "unresolved_assumptions": [
    "Sentinel scene, alignment, quality policy and thresholds require independent review.",
    "Event ground truth and executive decision value have not been established."
  ]
};

import json
import os
import re
from pathlib import Path
import socket
from threading import Thread
from time import monotonic, sleep

import pytest
import uvicorn

from backend.intake_demo import create_app
from hydroshield.duplicate_review import validate_duplicate_review_decision
from hydroshield.release_bundle import sign_bundle
from run_signed_vision_rehearsal import write_revision
from test_duplicate_review import _review_fixture
from test_readiness import _sha256


@pytest.fixture
def intake_url(tmp_path, request, monkeypatch):
    review_dir = None
    mode = getattr(request, "param", False)
    if mode is True:
        pytest.importorskip("playwright.sync_api")
        review_csv, _ = _review_fixture(tmp_path)
        review_dir = review_csv.parent
    if mode == "signed_vision":
        pytest.importorskip("playwright.sync_api")
        release_dir = tmp_path / "vision-release"
        receipt, signing_key = write_revision(release_dir, "synthetic-vision")
        bundle_path = release_dir / "release_bundle.json"
        bundle = json.loads(bundle_path.read_bytes())
        metrics = release_dir / "vision_metrics.json"
        metrics.write_text(json.dumps({
            "schema_version": 1,
            "evaluation_scope": "public_camera_grouped_onnx_test",
            "model_sha256": receipt["model_sha256"],
            "checkpoint_sha256": "a" * 64,
            "source_manifest_sha256": "b" * 64,
            "locked_report_sha256": "c" * 64,
            "training_receipt_generated_at_utc": "2026-11-26T04:23:00Z",
            "mask_threshold": 0.5,
            "test_samples": 10,
            "test_groups": 2,
            "water_iou": 0.84,
            "water_dice": None,
            "water_precision": None,
            "water_recall": None,
            "mean_boundary_f1": 0.79,
            "mean_expected_calibration_error": None,
            "mean_brier_score": None,
        }))
        bundle["artifacts"].append({
            "role": "vision_metrics", "path": metrics.name, "sha256": _sha256(metrics),
        })
        bundle_path.write_text(json.dumps(sign_bundle(bundle, signing_key)))
        monkeypatch.setenv("HYDROSHIELD_RELEASE_BUNDLE_PATH", str(bundle_path))
        monkeypatch.setenv("HYDROSHIELD_RELEASE_HMAC_KEY", signing_key.decode())
        monkeypatch.setenv("HYDROSHIELD_ALLOW_SYNTHETIC_VISION", "1")
        monkeypatch.setenv("HYDROSHIELD_QDRANT_PATH", str(tmp_path / "qdrant"))
        monkeypatch.delenv("HYDROSHIELD_API_TOKEN", raising=False)
        monkeypatch.delenv("HYDROSHIELD_TOKEN_REGISTRY_PATH", raising=False)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(
                    tmp_path / "browser.sqlite3",
                    duplicate_review_dir=review_dir,
                    edge_api=mode in ("integrated", "signed_vision"),
                ),
                log_level="warning",
            )
        )
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 5
            while thread.is_alive() and not server.started and monotonic() < deadline:
                sleep(0.02)
            assert server.started
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=5)


@pytest.mark.parametrize("intake_url", ["integrated"], indirect=True)
@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_compact_workspace_keeps_sections_and_readiness_in_sync(intake_url, width, height):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path
        )
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={"width": width, "height": height})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            def use_legacy_reading_payload(route):
                response = route.fetch()
                payload = response.json()
                for record in payload["cases"]:
                    record.pop("usable_reading_ids_by_time")
                route.fulfill(response=response, json=payload)

            page.route("**/demo/intake/state", use_legacy_reading_payload)
            source_requests = []

            def serve_public_gauge(route):
                source_requests.append(route.request.url)
                if len(source_requests) > 1:
                    route.fulfill(json={"status": "unavailable"})
                    return
                route.fulfill(json={
                    "status": "available", "checked_at_utc": "2026-12-11T00:39:47+00:00",
                    "delay_after_seconds": 7200,
                    "gauge_height": {
                        "value": 1.429, "source_time": "2026-12-11 10:00", "quality_code": 130,
                        "observed_at_utc": "2026-12-11T00:00:00+00:00",
                        "age_seconds": 2387, "delayed": False,
                    },
                    "turbidity": None,
                })

            page.route("**/demo/research/savages-crossing", serve_public_gauge)
            assert page.goto(intake_url + "/#indicators").status == 200
            navigation = page.get_by_role("navigation", name="Workspace", exact=True)
            indicators = navigation.get_by_role("group", name="Indicators sections")
            settings = navigation.get_by_role("group", name="Technical settings sections")
            sync.expect(indicators.get_by_role("button", name="Overview")).to_have_attribute(
                "aria-current", "page"
            )
            sync.expect(settings).to_be_hidden()
            sync.expect(page.get_by_role("heading", name="Municipal review queue")).to_be_visible()
            page.locator("#pipeline-tour > summary").press("Enter")
            pipeline = page.get_by_role("list", name="Data pipeline")
            sync.expect(pipeline.get_by_role("listitem")).to_have_count(3)
            sync.expect(pipeline.get_by_text("Human decision", exact=True)).to_be_visible()
            for summary in page.locator("#summary-intake summary").all():
                summary.click()
            qualified = page.get_by_role("region", name="INTAKE-01")
            held = page.get_by_role("region", name="INTAKE-02")
            sync.expect(qualified.get_by_text("Duty operator reviews and acknowledges")).to_be_visible()
            sync.expect(qualified.get_by_text("2 scheduled readings above the intake limit.", exact=False)).to_be_visible()
            sync.expect(held.get_by_text("Duty supervisor reviews a referral to the OT lead")).to_be_visible()
            sync.expect(held.get_by_text("Missing reading at 10:05 UTC.", exact=False)).to_be_visible()
            sync.expect(page.locator("#summary-model-status")).to_be_hidden()
            sync.expect(page.get_by_role("region", name="Forecast comparison at equal workload")).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator("#overview-research > summary").press("Enter")
            sync.expect(page.get_by_role("region", name="Forecast comparison at equal workload")).to_be_visible()
            sync.expect(page.locator("#summary-intake-level")).to_have_text("2.62 m")
            sync.expect(page.locator("#summary-gauge-limit")).to_have_text("2.40 m limit · 0.22 m above")
            sync.expect(page.locator("#summary-gauge-time")).to_have_text(
                "Synthetic river gauge · 2026-12-05 02:20 UTC"
            )
            qualified = page.get_by_role("region", name="INTAKE-01")
            held = page.get_by_role("region", name="INTAKE-02")
            sync.expect(qualified.get_by_text("38 NTU", exact=True)).to_be_visible()
            sync.expect(qualified.get_by_text("30 NTU limit · 8 NTU above", exact=True)).to_be_visible()
            sync.expect(qualified.get_by_text("Review required", exact=True)).to_be_visible()
            sync.expect(held.get_by_text("36 NTU", exact=True)).to_be_visible()
            sync.expect(held.get_by_text("Evidence hold", exact=True)).to_be_visible()
            sync.expect(held.get_by_text("Stale at replay decision · 5 min old, 2 min limit")).to_be_visible()
            sync.expect(held.get_by_text("Missing reading at 10:05 UTC.", exact=False)).to_be_visible()
            sync.expect(held.get_by_text("Synthetic turbidity sensor · 2026-12-05 10:00 UTC")).to_be_visible()
            sync.expect(page.locator("#summary-model-status")).to_have_text("On hold")
            sync.expect(page.locator("#summary-model-detail")).to_have_text("Release bundle pending")
            sync.expect(page.locator("#summary-model-release")).to_be_hidden()
            sync.expect(page.locator("#summary-model-training")).to_have_text("Training receipt unavailable")
            checked_at = page.locator("time#summary-model-checked-at")
            sync.expect(checked_at).to_be_visible()
            sync.expect(checked_at).to_have_text(re.compile(r"^Checked .+ UTC$"))
            sync.expect(checked_at).to_have_attribute("datetime", re.compile(r"^\d{4}-\d{2}-\d{2}T"))

            formatter = page.get_by_role("article", name="Observation formatter")
            sync.expect(formatter.get_by_text("Research only", exact=True)).to_be_visible()
            sync.expect(formatter.get_by_text("8/16 supported prompts correct with valid JSON")).to_be_visible()
            sync.expect(formatter.get_by_text("6/8 out-of-scope prompts received a category")).to_be_visible()
            sync.expect(formatter.get_by_text("training date unrecorded", exact=False)).to_be_visible()

            gauge = page.get_by_role("article", name="Savages Crossing")
            sync.expect(gauge.get_by_text("Awaiting source check").first).to_be_visible()
            assert not source_requests
            gauge.get_by_role("button", name="Check public gauge").click()
            sync.expect(gauge.get_by_text("1.429 m gauge height", exact=False)).to_be_visible()
            sync.expect(gauge.get_by_text("Unvalidated (130)", exact=False)).to_be_visible()
            sync.expect(gauge.get_by_text("39 min old", exact=False)).to_be_visible()
            sync.expect(gauge.get_by_text("2026-12-11 10:00 AEST", exact=False)).to_be_visible()
            sync.expect(gauge.get_by_text("2026-12-11 00:00:00 UTC", exact=False)).to_be_visible()
            sync.expect(gauge.get_by_text("The publisher returned no turbidity reading")).to_be_visible()
            assert len(source_requests) == 1
            gauge.get_by_role("button", name="Check public gauge").click()
            sync.expect(gauge.get_by_text("Reading unavailable", exact=True)).to_have_count(2)
            sync.expect(gauge.get_by_text("1.429 m gauge height", exact=False)).to_have_count(0)

            replay = page.get_by_role("article", name="Turbidity checks")
            short = replay.get_by_role("article", name="30-minute reading")
            long = replay.get_by_role("article", name="Two-hour change")
            sync.expect(short.get_by_text("2.965 FNU", exact=True)).to_be_visible()
            sync.expect(short.get_by_text("5.734 FNU replay threshold · -2.769 FNU from threshold")).to_be_visible()
            sync.expect(long.get_by_text("-0.592 FNU", exact=True)).to_be_visible()
            sync.expect(long.get_by_text("Latest reading 2.965 FNU")).to_be_visible()
            day = replay.get_by_label("Replay day")
            time = replay.get_by_label("Check time")
            day.select_option("2024-01-29")
            time.select_option("2024-01-29T00:30:00")
            sync.expect(long.get_by_text("Awaiting first check")).to_be_visible()
            day.select_option("2024-01-31")
            time.select_option("2024-01-31T12:30:00")
            sync.expect(short.get_by_text("Reading unavailable")).to_be_visible()
            time.select_option("2024-01-31T18:30:00")
            sync.expect(short.get_by_text("7.067 FNU", exact=True)).to_be_visible()
            sync.expect(long.get_by_text("11/12 usable slots · checked 01-31 18:00")).to_be_visible()
            sync.expect(long.get_by_text("Change estimate unavailable")).to_be_visible()
            sync.expect(replay.get_by_text("Next two-hour replay check 01-31 20:00")).to_be_visible()

            settings_button = navigation.get_by_role("button", name="Technical settings")
            settings_button.focus()
            settings_button.press("Enter")
            sync.expect(page.get_by_role("heading", name="Technical settings")).to_be_focused()
            sync.expect(indicators).to_be_hidden()
            sync.expect(settings.get_by_role("button", name="Runtime")).to_have_attribute(
                "aria-current", "page"
            )
            settings.get_by_role("button", name="Agentic actions").click()
            sync.expect(page.locator("#agent-contract-state")).to_have_text("Published")
            page.locator("#agent-contract > .dev-details > summary").click()
            sync.expect(page.get_by_role("link", name="Open agent card JSON")).to_be_visible()
            assert page.locator("#agent-contract-skills li").count() >= 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            page.go_back()
            sync.expect(page.get_by_role("heading", name="Technical settings")).to_be_visible()
            navigation.get_by_role("button", name="Indicators", exact=True).click()
            indicators.get_by_role("button", name="Flood review").click()
            page.get_by_text("Try a stale or unsure camera", exact=True).click()
            gauge = page.locator("#flood-gauge-evidence")
            camera = page.locator("#flood-camera-evidence")
            gauge_context = "Synthetic river gauge · 2.62 m at 2026-12-05 02:20 UTC · 2.40 m review limit"
            sync.expect(gauge).to_have_text(gauge_context)
            sync.expect(camera).to_contain_text("2026-12-05 02:21 UTC")
            sync.expect(camera).to_contain_text("2026-12-05 02:20 UTC")
            page.locator("#flood-scenario").select_option("stale")
            sync.expect(camera).to_contain_text("2026-12-05 02:14 UTC")
            sync.expect(gauge).to_have_text(gauge_context)
            sync.expect(page.locator("#flood-service-status")).to_have_text("Model service on hold")
            sync.expect(page.locator("#flood-training-receipt")).to_have_text("Unavailable")
            sync.expect(page.locator("#flood-model-score")).to_have_text("Unavailable")
            sync.expect(indicators.get_by_role("button", name="Flood review")).to_have_attribute(
                "aria-current", "page"
            )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.unroute("**/demo/intake/state", use_legacy_reading_payload)

            def include_conflicting_reading(route):
                response = route.fetch()
                payload = response.json()
                first_case = next(record for record in payload["cases"] if record["case_id"] == "INTAKE-01")
                first_case["records"].append(first_case["records"][-1] | {"value": 999})
                route.fulfill(response=response, json=payload)

            page.route("**/demo/intake/state", include_conflicting_reading)
            page.goto(f"{intake_url}/#indicators")
            assert page.reload().status == 200
            sync.expect(qualified.get_by_text("Reading unavailable", exact=True)).to_be_visible()
            sync.expect(qualified.get_by_text("Check evidence", exact=True)).to_be_visible()
            sync.expect(qualified.get_by_role("link", name="View case evidence for INTAKE-01")).to_be_visible()
            sync.expect(qualified.get_by_text("999 NTU", exact=True)).to_have_count(0)
            sync.expect(qualified.get_by_text("38 NTU", exact=True)).to_have_count(0)
            page.unroute("**/demo/intake/state", include_conflicting_reading)

            page.route("**/demo/intake/state", lambda route: route.fulfill(status=503))
            page.goto(f"{intake_url}/#indicators")
            assert page.reload().status == 200
            sync.expect(page.locator("#intake-overview-status")).to_have_text(
                "Intake replay evidence unavailable."
            )
            sync.expect(page.get_by_role("region", name="INTAKE-01")).to_have_count(0)
            assert not errors
        finally:
            browser.close()


@pytest.mark.parametrize("intake_url", ["signed_vision"], indirect=True)
def test_flood_review_displays_signed_training_evidence(intake_url):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path
        )
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            assert page.goto(f"{intake_url}/#flood").status == 200
            page.get_by_text("Camera model status", exact=True).click()
            sync.expect(page.locator("#flood-service-status")).to_have_text("Synthetic rehearsal ready")
            sync.expect(page.locator("#flood-training-receipt")).to_have_text("2026-11-26 04:23 UTC · Fixture time")
            sync.expect(page.locator("#flood-model-score")).to_have_text(
                "84.0% · Synthetic fixture · 10 frames, 2 groups"
            )
            sync.expect(page.locator("#flood-model-boundary")).to_have_text(
                "79.0% · Synthetic fixture · 10 frames, 2 groups"
            )
            sync.expect(page.locator("#flood-model-threshold")).to_have_text(
                "50.0% water probability"
            )
            sync.expect(page.locator("#flood-api-status")).to_contain_text("Checked ")
            sync.expect(page.locator("#flood-release-metrics")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            check = page.get_by_role("button", name="Check model status")
            api = "**/edge/v1/vision/readiness"
            metrics_api = "**/edge/v1/vision/metrics"
            page.get_by_role("button", name="Overview", exact=True).click()
            sync.expect(page.get_by_role("heading", name="Municipal review queue")).to_be_visible()
            page.locator("#overview-research > summary").press("Enter")
            summary = page.locator("#summary-model-status")
            overview_release = page.locator("#summary-model-release")
            overview_training = page.locator("#summary-model-training")
            checked_at = page.locator("time#summary-model-checked-at")
            summary_check = page.get_by_role("button", name="Check camera status", exact=True)
            sync.expect(summary).to_have_text("Rehearsal ready")
            sync.expect(overview_release).to_have_text(re.compile(r"^Fixture release synthetic-vision · [0-9a-f]{12}$"))
            sync.expect(overview_training).to_have_text(
                "Training receipt generated · 2026-11-26 04:23 UTC · Fixture time"
            )
            sync.expect(overview_training.locator("time")).to_have_attribute(
                "datetime", "2026-11-26T04:23:00.000Z"
            )
            sync.expect(checked_at).to_be_visible()
            sync.expect(checked_at).to_have_text(re.compile(r"^Checked .+ UTC$"))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            page.route(api, lambda route: route.fulfill(status=503))
            with page.expect_response(
                lambda response: response.url.endswith("/edge/v1/vision/readiness")
            ) as attempt:
                summary_check.click()
            assert attempt.value.status == 503
            sync.expect(summary).to_have_text("Offline")
            sync.expect(overview_release).to_be_hidden()
            sync.expect(overview_training).to_have_text("Training receipt unavailable")
            sync.expect(overview_training.locator("time")).to_have_count(0)
            sync.expect(checked_at).to_be_hidden()
            sync.expect(summary_check).to_be_enabled()
            page.get_by_role("button", name="Flood review", exact=True).click()
            sync.expect(check).to_be_enabled()
            sync.expect(page.locator("#flood-service-status")).to_have_text("Model service offline")
            sync.expect(page.get_by_role("link", name="Open model API")).to_have_count(0)
            sync.expect(page.locator("#flood-release-metrics")).to_be_hidden()
            sync.expect(page.get_by_text("Release metrics unavailable.")).to_be_visible()
            for field in ("training-receipt", "model-score", "model-boundary", "model-threshold"):
                sync.expect(page.locator(f"#flood-{field}")).to_have_text("Unavailable")
            reference = page.locator("#flood-camera-reference")
            benchmark = reference.get_by_text("Published checkpoint benchmark", exact=True)
            sync.expect(reference.get_by_text("30.3%", exact=True)).to_be_hidden()
            benchmark.focus()
            benchmark.press("Enter")
            for text in ("30.3%", "41.0%", "611/1,288 (47.4%)"):
                sync.expect(reference.get_by_text(text, exact=True)).to_be_visible()
            sync.expect(reference.get_by_text(re.compile(r"2,096 frames on 2026-12-11"))).to_be_visible()
            sync.expect(page.locator("#flood-release-metrics")).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.unroute(api)

            for stale in (
                {"release_id": "old-release"},
                {"release_manifest_sha256": "0" * 64},
                {"release_manifest_sha256": None},
            ):
                def mismatched_metrics(route):
                    response = route.fetch()
                    route.fulfill(response=response, json={**response.json(), **stale})

                page.route(metrics_api, mismatched_metrics)
                with page.expect_response(
                    lambda response: response.url.endswith("/edge/v1/vision/metrics")
                ):
                    check.click()
                sync.expect(page.locator("#flood-service-status")).to_have_text("Synthetic rehearsal ready")
                sync.expect(check).to_be_enabled()
                sync.expect(page.locator("#flood-release-metrics")).to_be_hidden()
                sync.expect(page.locator("#flood-model-score")).to_have_text("Unavailable")
                sync.expect(overview_training).to_have_text("Training receipt unavailable")
                sync.expect(overview_training.locator("time")).to_have_count(0)
                page.unroute(metrics_api)

            def omit_receipt_timezone(route):
                response = route.fetch()
                payload = response.json()
                payload["metrics"]["training_receipt_generated_at_utc"] = "2026-11-26T04:23:00"
                route.fulfill(response=response, json=payload)

            page.route(metrics_api, omit_receipt_timezone)
            check.click()
            sync.expect(check).to_be_enabled()
            sync.expect(overview_training).to_have_text("Training receipt unavailable")
            sync.expect(page.locator("#flood-training-receipt")).to_have_text("Unavailable")
            page.unroute(metrics_api)

            check.click()
            sync.expect(page.locator("#flood-model-score")).to_have_text(
                "84.0% · Synthetic fixture · 10 frames, 2 groups"
            )
            sync.expect(page.get_by_role("link", name="Open model API")).to_be_visible()
            page.get_by_role("button", name="Overview", exact=True).click()
            sync.expect(summary).to_have_text("Rehearsal ready")
            sync.expect(checked_at).to_be_visible()
            sync.expect(checked_at).to_have_text(re.compile(r"^Checked .+ UTC$"))
            sync.expect(summary_check).to_be_enabled()

            def target_hold(route):
                route.fulfill(json={
                    "service_status": "NOT_READY", "analysis_enabled": False,
                    "release_id": "target-site", "model_configured": True,
                    "blockers": [blocker],
                })

            for blocker, detail in (
                ("VISION_TARGET_VALIDATION_MISSING", "Target validation pending"),
                ("VISION_TARGET_SOURCE_EVIDENCE_MISSING", "Camera evidence missing"),
                ("VISION_TARGET_DEVICE_MISMATCH", "Benchmark device differs"),
                ("VISION_TARGET_RUNTIME_IDENTITY_MISMATCH", "Runtime version differs"),
            ):
                page.route(api, target_hold)
                summary_check.click()
                sync.expect(summary).to_have_text("On hold")
                sync.expect(page.locator("#summary-model-detail")).to_have_text(detail)
                sync.expect(overview_release).to_be_hidden()
                sync.expect(overview_training).to_have_text("Training receipt unavailable")
                page.unroute(api, target_hold)
        finally:
            browser.close()


@pytest.mark.parametrize("intake_url", ["integrated"], indirect=True)
def test_flood_review_displays_only_target_metrics_bound_to_readiness(intake_url):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path
        )
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            binding = {"release_id": "target-fixture", "release_manifest_sha256": "1" * 64}
            readiness = {
                **binding, "service_status": "READY", "analysis_enabled": True,
                "model_configured": True, "blockers": [], "evidence_basis": "target_site",
            }
            evidence = {
                **binding,
                "measurements": {
                    "evaluated_frames": 40, "evaluated_groups": 6, "boundary_tolerance_px": 3,
                    "boundary_f1": 0.85, "evaluated_dry_frames": 4,
                    "dry_false_positive_frames": 1, "p95_ms": 50,
                },
                "limits": {
                    "min_boundary_f1": 0.8, "boundary_tolerance_px": 3, "min_dry_frames": 1,
                    "max_dry_frame_false_positive_rate": 0.25, "max_p95_ms": 60,
                },
            }
            target_requests = []

            def target_metrics(route):
                target_requests.append(route.request.url)
                route.fulfill(json=evidence)

            page.route("**/edge/v1/vision/readiness", lambda route: route.fulfill(json=readiness))
            page.route("**/edge/v1/vision/metrics", lambda route: route.fulfill(status=404))
            page.route("**/edge/v1/vision/target-metrics", target_metrics)
            assert page.goto(f"{intake_url}/#flood").status == 200
            target = page.locator("#flood-target-metrics")
            page.get_by_text("Camera model status", exact=True).click()
            sync.expect(target).to_be_visible()
            sync.expect(target.get_by_text("40 frames · 6 event groups", exact=True)).to_be_visible()
            sync.expect(target.get_by_text("85.0% · 80.0% minimum · 3 px tolerance")).to_be_visible()
            sync.expect(target.get_by_text("1/4 (25.0%) · 25.0% maximum")).to_be_visible()
            sync.expect(target.get_by_text("50.00 ms · 60.00 ms maximum")).to_be_visible()
            sync.expect(page.locator("#flood-release-metrics")).to_be_hidden()
            release = page.locator("#summary-model-release")
            sync.expect(release).to_have_text("Release target-fixture · 111111111111")
            sync.expect(page.locator("#summary-model-training")).to_have_text("Training receipt unavailable")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            # Same release name, different signed revision. Discard the old evidence.
            readiness["release_manifest_sha256"] = "2" * 64
            check = page.get_by_role("button", name="Check model status")
            check.click()
            sync.expect(check).to_be_enabled()
            sync.expect(target).to_be_hidden()
            sync.expect(page.get_by_text("Target-site validation metrics unavailable.")).to_be_visible()
            sync.expect(page.locator("#flood-target-boundary")).to_be_empty()
            sync.expect(release).to_have_text("Release target-fixture · 222222222222")
            assert len(target_requests) == 2

            for malformed in (
                {"evidence_basis": "unknown"},
                {"release_manifest_sha256": None},
            ):
                readiness.update(binding | {"evidence_basis": "target_site"} | malformed)
                check.click()
                sync.expect(page.locator("#flood-service-status")).to_have_text("Model service offline")
                sync.expect(check).to_be_enabled()
                sync.expect(target).to_be_hidden()
                assert len(target_requests) == 2
        finally:
            browser.close()


@pytest.mark.parametrize("intake_url", [True], indirect=True)
def test_dashboard_duplicate_review_restores_and_exports_bound_decision(intake_url, tmp_path):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path
        )
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(accept_downloads=True)
            assert page.goto(intake_url + "/#indicators").status == 200
            page.get_by_role("button", name="Technical settings", exact=True).click()
            page.get_by_role("button", name="Duplicate review", exact=True).click()
            sync.expect(page.get_by_role("heading", name="Duplicate review")).to_be_visible()
            worksheet = page.frame_locator("#duplicate-review-worksheet")
            progress = worksheet.locator("#review-progress")
            sync.expect(progress).to_have_text("0 of 2 group entries complete.")
            review_progress = worksheet.get_by_role("region", name="Review progress")
            next_group = review_progress.get_by_role("button", name="Go to next unfinished group")
            next_group.press("Enter")
            sync.expect(worksheet.get_by_role("heading", name="dhash-001", exact=True)).to_be_focused()
            sheets = worksheet.get_by_role("img")
            sync.expect(sheets).to_have_count(2)
            assert sheets.first.evaluate("(img) => img.decode().then(() => img.naturalWidth > 0)")
            for unavailable in ("DUPLICATE_REVIEW.csv", "contact_sheets/dhash-003.png"):
                assert page.request.get(f"{intake_url}/duplicate-review/{unavailable}").status == 404

            worksheet.get_by_label("Stable accountable reviewer identifier").fill("fixture.reviewer")
            group = worksheet.locator("#dhash-001")
            group.get_by_role("checkbox", name="I inspected this contact sheet and its overlays.").check()
            group.get_by_role("radio", name="Keep every sample together as one conservative dependency group").check()
            group.get_by_label("Human visual rationale").fill("Synthetic browser fixture retains both sample frames.")
            sync.expect(progress).to_have_text("1 of 2 group entries complete.")
            with page.expect_popup() as opened:
                group.get_by_role("link", name="Contact sheet", exact=False).click()
            popup = opened.value
            popup.wait_for_url("**/contact_sheets/dhash-001.png")
            popup.close()
            sync.expect(progress).to_have_text("1 of 2 group entries complete.")
            with page.expect_download() as saved:
                worksheet.get_by_role("button", name="Save draft", exact=True).click()
            draft = tmp_path / saved.value.suggested_filename
            saved.value.save_as(draft)
            assert draft.name == "MASTR1325_REVIEW_PROGRESS.json"
            page.reload()
            worksheet.get_by_label("Resume from a saved draft").set_input_files(draft)
            sync.expect(worksheet.locator("#draft-status")).to_contain_text("Draft restored.")
            sync.expect(progress).to_have_text("1 of 2 group entries complete.")
            sync.expect(worksheet.locator("#status-dhash-001")).to_contain_text("Complete")
            next_group.press("Enter")
            sync.expect(worksheet.get_by_role("heading", name="dhash-002", exact=True)).to_be_focused()

            group = worksheet.locator("#dhash-002")
            group.get_by_role("checkbox", name="I inspected this contact sheet and its overlays.").check()
            group.get_by_role("radio", name="Keep every sample together as one conservative dependency group").check()
            rationale = group.get_by_label("Human visual rationale")
            rationale.fill("AI_DRAFT commentary cannot count as the reviewer rationale.")
            sync.expect(progress).to_have_text("1 of 2 group entries complete.")
            attestations = worksheet.locator('input[id^="attest-"]')
            sync.expect(attestations).to_have_count(4)
            for control in attestations.all():
                sync.expect(control).not_to_be_checked()
                # Reveal the control in both scroll areas before the native click.
                control.evaluate("(control) => control.scrollIntoView({block: 'center'})")
                control.check()
            submit = worksheet.get_by_role("button", name="Validate fields and export bound JSON")
            submit.click()
            sync.expect(worksheet.locator("#validation-summary")).to_contain_text(
                "dhash-002: Replace the draft text with your own visual rationale."
            )
            rationale.fill("Synthetic browser fixture retains the single sample frame.")
            sync.expect(progress).to_have_text("2 of 2 group entries complete.")
            review_progress.get_by_role("button", name="Go to final attestations").press("Enter")
            sync.expect(worksheet.get_by_role("heading", name="Final attestations")).to_be_focused()
            reviewer = worksheet.get_by_label("Stable accountable reviewer identifier")
            reviewer.fill("unknown")
            submit.click()
            sync.expect(worksheet.locator("#validation-summary")).to_contain_text(
                "Enter your accountable reviewer identifier."
            )
            reviewer.fill("fixture.reviewer")
            with page.expect_download() as exported:
                submit.click()
            decision = tmp_path / exported.value.suggested_filename
            exported.value.save_as(decision)
            assert decision.name == "DUPLICATE_REVIEW_DECISION.json"
            pack = tmp_path / "review"
            checked = validate_duplicate_review_decision(
                review_csv=pack / "DUPLICATE_REVIEW.csv",
                summary_path=pack / "DUPLICATE_REVIEW_SUMMARY.json",
                decision_path=decision,
            )
            assert checked.valid and not checked.receipt_issued
        finally:
            browser.close()


def choose_role(page, name):
    """Use the switcher in the header, as a person would."""
    page.locator("#role-button").click()
    if page.locator("#role-switch").is_visible():
        page.locator("#role-switch").click()
    page.locator("#role-options").get_by_role("button", name=name).click()
    page.locator("#role-live").get_by_text(f"You are signed in with a demo account: {name}").wait_for(state="attached")


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_browser_intake_acknowledgement_refreshes_the_cohort(request, width, height):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path
        )
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        url = request.getfixturevalue("intake_url")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        context = browser.new_context(
            viewport={"width": width, "height": height},
            is_mobile=width < 500,
            has_touch=width < 500,
        )
        try:
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            def include_foreign_reading(route):
                response = route.fetch()
                payload = response.json()
                held = next(record for record in payload["cases"] if record["case_id"] == "INTAKE-02")
                reading = held["records"][0]
                held["records"].insert(0, reading | {
                    "record_id": "FOREIGN-1000", "station_id": "SYN-OTHER", "value": 999,
                })
                route.fulfill(response=response, json=payload)

            page.route("**/demo/intake/state", include_foreign_reading)
            assert page.goto(url + "/#indicators").status == 200
            held_overview = page.get_by_role("region", name="INTAKE-02")
            sync.expect(held_overview.get_by_text("36 NTU", exact=True)).to_be_visible()
            sync.expect(held_overview.get_by_text("999 NTU", exact=True)).to_have_count(0)
            feed_link = held_overview.get_by_role("link", name="Review feed issue for INTAKE-02")
            feed_link.focus()
            feed_link.press("Enter")
            page.wait_for_url("**/intake-rehearsal#intake-case-INTAKE-02")
            qualified = page.get_by_role("article", name="INTAKE-01")
            held = page.get_by_role("article", name="INTAKE-02")
            sync.expect(held.get_by_role("heading", name="INTAKE-02")).to_be_focused()
            sync.expect(held.get_by_role("heading", name="INTAKE-02")).to_be_in_viewport()
            sync.expect(held.get_by_text("36 NTU · READ-1000", exact=True)).to_be_visible()
            sync.expect(held.get_by_text("FOREIGN-1000", exact=False)).to_have_count(0)
            sync.expect(held.get_by_text("Missing reading", exact=True)).to_be_visible()
            sync.expect(
                held.get_by_text(
                    "STALE · last observed 10:00 UTC · 5 min old at the decision"
                )
            ).to_be_visible()
            sync.expect(held.get_by_text("LAST VALUE HELD", exact=True)).to_be_visible()
            sync.expect(held.get_by_text("18 NTU · NORMAL", exact=True)).to_be_visible()
            sync.expect(
                qualified.get_by_text("35 NTU · ABNORMAL", exact=True)
            ).to_be_visible()
            sync.expect(
                held.get_by_role("button", name="Acknowledge intake case")
            ).to_have_count(0)
            sync.expect(
                qualified.get_by_text("Awaiting duty operator acknowledgement.")
            ).to_be_visible()
            sync.expect(page.get_by_text("0 / 2", exact=True)).to_be_visible()
            sync.expect(held.get_by_text("Waiting for: Supervisor.", exact=False)).to_be_visible()
            sync.expect(held.get_by_role("checkbox")).to_have_count(0)
            choose_role(page, "Supervisor")
            held.get_by_role("checkbox").check()
            stale_handoff = held.get_by_role("button", name="Approve simulated handoff")
            stale_handoff.click()
            sync.expect(
                held.get_by_text(
                    "Simulated handoff approved by the Duty supervisor", exact=False
                )
            ).to_be_visible()
            sync.expect(held.get_by_text("Evidence hold", exact=True)).to_be_visible()
            sync.expect(held.get_by_role("heading", name="INTAKE-02")).to_be_focused()
            sync.expect(page.get_by_text("0 / 2", exact=True)).to_be_visible()
            page.get_by_role("link", name="Back to Indicators").click()
            sync.expect(
                held_overview.get_by_role("link", name="View feed referral for INTAKE-02")
            ).to_be_visible()
            qualified_overview = page.get_by_role("region", name="INTAKE-01")
            qualified_overview.get_by_role("link", name="Review and acknowledge for INTAKE-01").click()
            page.wait_for_url("**/intake-rehearsal#intake-case-INTAKE-01")
            sync.expect(qualified.get_by_role("heading", name="INTAKE-01")).to_be_focused()
            choose_role(page, "Operator")
            qualified.get_by_label("Duty operator demo alias").fill(
                "Synthetic browser reviewer"
            )
            submit = qualified.get_by_role("button", name="Acknowledge intake case")
            submit.click()
            sync.expect(qualified.get_by_role("checkbox")).to_be_focused()
            sync.expect(page.get_by_text("0 / 2", exact=True)).to_be_visible()
            qualified.get_by_role("checkbox").check()
            with page.expect_response(
                lambda response: response.url.endswith("/acknowledge")
            ) as posted:
                submit.click()
            assert posted.value.status == 200
            sync.expect(page.get_by_text("1 / 2", exact=True)).to_be_visible()
            sync.expect(page.get_by_text("12 min", exact=True)).to_be_visible()
            sync.expect(page.get_by_text("HOLD", exact=True)).to_be_visible()
            sync.expect(page.locator("#rehearsal-status")).to_contain_text(
                "Acknowledgement recorded"
            )
            sync.expect(qualified.get_by_role("heading", name="INTAKE-01")).to_be_focused()
            page.get_by_role("link", name="Back to Indicators").click()
            sync.expect(qualified_overview.get_by_text("Acknowledged", exact=True)).to_be_visible()
            qualified_overview.get_by_role("link", name="Review handoff for INTAKE-01").click()
            page.wait_for_url("**/intake-rehearsal#intake-case-INTAKE-01")
            sync.expect(qualified.get_by_role("heading", name="INTAKE-01")).to_be_focused()
            choose_role(page, "Supervisor")
            qualified.get_by_role("checkbox").check()
            qualified.get_by_role("button", name="Approve simulated handoff").click()
            sync.expect(
                qualified.get_by_text(
                    "Simulated handoff approved by the Duty supervisor", exact=False
                )
            ).to_be_visible()
            sync.expect(qualified.get_by_role("heading", name="INTAKE-01")).to_be_focused()
            page.reload()
            sync.expect(
                qualified.get_by_text("Acknowledged", exact=True)
            ).to_be_visible()
            sync.expect(
                qualified.get_by_text(
                    "Simulated handoff approved by the Duty supervisor", exact=False
                )
            ).to_be_visible()
            sync.expect(
                held.get_by_text(
                    "Simulated handoff approved by the Duty supervisor", exact=False
                )
            ).to_be_visible()
            sync.expect(held.get_by_text("Evidence hold", exact=True)).to_be_visible()
            sync.expect(page.get_by_text("1 / 2", exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.go_back()
            sync.expect(page.get_by_role("heading", name="Municipal review queue")).to_be_visible()
            qualified_overview = page.get_by_role("region", name="INTAKE-01")
            held_overview = page.get_by_role("region", name="INTAKE-02")
            sync.expect(qualified_overview.get_by_text("Handoff recorded", exact=True)).to_be_visible()
            sync.expect(
                qualified_overview.get_by_role("link", name="View handoff receipt for INTAKE-01")
            ).to_be_visible()
            sync.expect(held_overview.get_by_text("Evidence hold", exact=True)).to_be_visible()
            sync.expect(held_overview.get_by_text("OT lead verifies the sensor feed", exact=True)).to_be_visible()
            held_overview.get_by_text("Reason and source", exact=True).click()
            sync.expect(held_overview.get_by_text("The intake case remains on hold.", exact=False)).to_be_visible()
            sync.expect(qualified_overview.get_by_text("Water-quality analyst reviews the referred case")).to_be_visible()
            assert page.locator("#summary-intake > section").evaluate_all(
                "(cards) => cards.map((card) => card.getAttribute('aria-label'))"
            ) == ["INTAKE-02", "INTAKE-01"]
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert errors == []
        finally:
            browser.close()


@pytest.mark.parametrize("signed_in", [False, True])
def test_late_role_table_preserves_intake_heading_and_permission_labels(intake_url, signed_in):
    """Hold the initial role response until the linked case has taken focus."""
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path)
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True)
            if signed_in:
                reply = page.request.post(
                    intake_url + "/demo/session",
                    headers={"Origin": intake_url},
                    data={"account": "demo-operator"},
                )
                assert reply.status == 200
            pending = []
            page.route("**/demo/roles", lambda route: pending.append(route), times=1)
            page.goto(intake_url + "/intake-rehearsal#intake-case-INTAKE-02")
            linked = page.get_by_role("article", name="INTAKE-02")
            title = linked.get_by_role("heading", name="INTAKE-02")
            sync.expect(title).to_be_focused()
            assert len(pending) == 1
            pending[0].continue_()
            sync.expect(linked.get_by_text("Waiting for: Supervisor.", exact=False)).to_be_visible()
            if signed_in:
                sync.expect(page.get_by_label("Duty operator demo alias")).to_be_visible()
            sync.expect(title).to_be_focused()
            sync.expect(title).to_be_in_viewport()
        finally:
            browser.close()


@pytest.mark.parametrize("failure", ["refresh-unavailable", "post-response-lost"])
def test_rehearsal_recovers_a_saved_acknowledgement_without_resubmitting(intake_url, failure):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path)
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            blocked_state_reads = False
            statuses = []

            def submit_to_ledger(route):
                nonlocal blocked_state_reads
                response = route.fetch()
                statuses.append(response.status)
                if failure == "post-response-lost":
                    route.abort()
                else:
                    blocked_state_reads = True
                    route.fulfill(response=response)

            def temporary_state_failure(route):
                if blocked_state_reads:
                    route.fulfill(status=503, json={"detail": "Case state temporarily unavailable"})
                else:
                    route.continue_()

            page.route("**/demo/intake/cases/INTAKE-01/acknowledge", submit_to_ledger)
            page.route("**/demo/intake/state", temporary_state_failure)
            assert page.goto(f"{intake_url}/intake-rehearsal#intake-case-INTAKE-01").status == 200
            case = page.get_by_role("article", name="INTAKE-01")
            cohort = page.get_by_role("article", name="Pilot cohort")
            sync.expect(cohort.get_by_text("0 / 2", exact=True)).to_be_visible()
            choose_role(page, "Operator")
            case.get_by_label("Duty operator demo alias").fill("Recovery test reviewer")
            case.get_by_role("checkbox").check()
            submit = case.get_by_role("button", name="Acknowledge intake case")
            submit.press("Enter")

            refresh = page.get_by_role("button", name="Refresh case state")
            sync.expect(refresh).to_be_focused()
            sync.expect(submit).to_be_disabled()
            sync.expect(cohort).to_be_hidden()
            expected = ("Acknowledgement recorded for INTAKE-01." if failure == "refresh-unavailable"
                        else "The decision could not be confirmed.")
            sync.expect(page.locator("#rehearsal-status")).to_contain_text(expected)
            assert statuses == [200]
            saved = page.request.get(f"{intake_url}/demo/intake/state").json()
            assert saved["acknowledgements"]["INTAKE-01"]["reviewer"] == "Recovery test reviewer"

            blocked_state_reads = False
            refresh.press("Enter")
            sync.expect(case.get_by_role("heading", name="INTAKE-01")).to_be_focused()
            sync.expect(case.get_by_text("Acknowledged", exact=True)).to_be_visible()
            sync.expect(cohort.get_by_text("1 / 2", exact=True)).to_be_visible()
            sync.expect(submit).to_have_count(0)
            sync.expect(refresh).to_be_hidden()
            assert statuses == [200]
        finally:
            browser.close()


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_browser_pilot_blocks_mismatched_pair_and_explains_matched_hold(
    request, width, height
):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path
        )
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        url = request.getfixturevalue("intake_url")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(
                viewport={"width": width, "height": height},
                is_mobile=width < 500,
                has_touch=width < 500,
            )
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            assert page.goto(url + "/#pilot").status == 200
            page.wait_for_load_state("networkidle")
            sync.expect(
                page.get_by_role("heading", name="Pilot results")
            ).to_be_visible()
            pair = page.get_by_label("Synthetic report pair")
            export = page.get_by_role("button", name="Download pilot results (CSV)")
            sync.expect(page.get_by_text("Cohort matched", exact=True)).to_be_visible()

            pair.select_option("mismatched")
            sync.expect(
                page.get_by_text("Comparison blocked", exact=True)
            ).to_be_visible()
            sync.expect(
                page.get_by_text("Case roster differs.", exact=False)
            ).to_be_visible()
            sync.expect(
                page.get_by_text(
                    "The pilot substituted PILOT-1-replacement for PILOT-1.",
                    exact=False,
                )
            ).to_be_visible()
            roster = page.get_by_role("row").filter(
                has=page.get_by_role("cell", name="Case roster", exact=True)
            )
            sync.expect(
                roster.get_by_role("cell", name="Mismatch", exact=True)
            ).to_be_visible()
            digests = roster.locator("code").all_text_contents()
            assert len(digests) == 2 and digests[0] != digests[1]
            counts = page.get_by_role("row").filter(
                has=page.get_by_role("cell", name="Denominator counts", exact=True)
            )
            sync.expect(
                counts.get_by_role("cell", name="Match", exact=True)
            ).to_be_visible()
            sync.expect(
                page.get_by_role("heading", name="Baseline versus pilot")
            ).to_be_hidden()
            sync.expect(page.get_by_text("HOLD", exact=True)).to_be_hidden()
            sync.expect(page.locator("#pilot-decision")).to_be_empty()
            sync.expect(page.locator("#pilot-decision-guardrails li")).to_have_count(0)
            sync.expect(page.locator("#pilot-case-table")).to_be_empty()
            sync.expect(export).to_be_disabled()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            pair.select_option("matched")
            sync.expect(page.get_by_text("Cohort matched", exact=True)).to_be_visible()
            page.locator("#pilot-more > summary").click()
            sync.expect(page.get_by_text("HOLD", exact=True)).to_be_visible()
            sync.expect(
                page.get_by_text("25% hypothesis met", exact=False)
            ).to_be_visible()
            sync.expect(page.locator("#pilot-decision-guardrails li")).to_have_text(
                [
                    "Coverage fell · 8 / 8 → 4 / 8",
                    "p90 got slower · 48.3 min → 49.2 min",
                    "Missed events increased · 0 → 2",
                    "False reviews increased · 1 / 12 → 3 / 12",
                ]
            )
            comparison = page.get_by_role("table").filter(
                has=page.get_by_role("columnheader", name="Guardrail")
            )
            for label, baseline, pilot, failure in (
                ("Acknowledged / mature", "8 / 8", "4 / 8", "Coverage fell"),
                (
                    "p90 among acknowledged by horizon",
                    "48.3 min",
                    "49.2 min",
                    "p90 got slower",
                ),
                (
                    "Independently adjudicated missed events",
                    "0",
                    "2",
                    "Missed events increased",
                ),
                (
                    "False reviews / eligible station-days",
                    "1 / 12",
                    "3 / 12",
                    "False reviews increased",
                ),
            ):
                row = comparison.get_by_role("row").filter(
                    has=page.get_by_role("cell", name=label, exact=True)
                )
                sync.expect(row.get_by_role("cell")).to_have_text(
                    [label, baseline, pilot, failure]
                )

            drilldown = page.get_by_role("article", name="Case drill-down")
            page.get_by_role("button", name="Review cases", exact=True).click()
            sync.expect(
                drilldown.get_by_role("heading", name="Case drill-down")
            ).to_be_focused()
            cases = drilldown.get_by_role("table")
            case_filter = drilldown.get_by_label("Case filter")
            sync.expect(
                drilldown.get_by_text("4 of 9 registered cases shown")
            ).to_be_visible()
            case_filter.select_option("late")
            sync.expect(cases.get_by_role("button")).to_have_text(["PILOT-6"])
            cases.get_by_role("button", name="PILOT-6").click()
            detail = page.locator("#pilot-case-detail")
            sync.expect(
                detail.get_by_text("2026-10-06T01:06:00Z", exact=True)
            ).to_be_visible()
            sync.expect(
                detail.get_by_text("2026-10-06T01:00:00Z", exact=True)
            ).to_be_visible()
            sync.expect(
                detail.get_by_text("No adjudicated miss", exact=True)
            ).to_be_visible()
            detail.get_by_text("Case evidence receipt", exact=True).click()
            sync.expect(detail.get_by_text("Case SHA-256", exact=False)).to_be_visible()

            case_filter.select_option("unacknowledged")
            sync.expect(cases.get_by_role("button")).to_have_text(
                ["PILOT-5", "PILOT-7", "PILOT-8"]
            )
            cases.get_by_role("button", name="PILOT-5").click()
            sync.expect(detail.get_by_text("No record", exact=True)).to_be_visible()
            sync.expect(
                detail.get_by_text("No adjudicated miss", exact=True)
            ).to_be_visible()

            case_filter.select_option("missed")
            sync.expect(cases.get_by_role("button")).to_have_text(
                ["PILOT-7", "PILOT-8"]
            )
            cases.get_by_role("button", name="PILOT-7").click()
            sync.expect(
                detail.get_by_text("Adjudicated miss", exact=True)
            ).to_be_visible()

            case_filter.select_option("all")
            cases.get_by_role("button", name="PILOT-pending", exact=True).click()
            sync.expect(
                detail.get_by_text("Pending follow-up · 4 min", exact=True)
            ).to_have_count(2)
            sync.expect(
                detail.get_by_text("outside the mature denominator", exact=False)
            ).to_be_visible()
            pair.select_option("mismatched")
            sync.expect(drilldown).to_be_hidden()
            sync.expect(cases).to_have_count(0)
            pair.select_option("matched")

            sync.expect(export).to_be_enabled()
            with page.expect_download() as downloaded:
                export.click()
            csv = downloaded.value.path().read_text()
            assert '"Matched cohort SHA-256"' in csv and '"HOLD"' in csv

            pair.select_option("replay")
            sync.expect(page.get_by_text("Cohort matched", exact=True)).to_be_visible()
            sync.expect(page.get_by_text("HOLD", exact=True)).to_be_visible()
            sync.expect(
                page.locator("#pilot-decision-reason")
            ).to_contain_text("3 guardrails failed")
            sync.expect(
                page.get_by_text("30% · 25% hypothesis met", exact=False)
            ).to_be_visible()
            for pattern in (
                "Acknowledged / mature 8 / 8 4 / 8 6 / 8 Coverage fell Improved",
                "p90 among acknowledged by horizon 48.3 min 49.2 min 42 min Improved",
                "Independently adjudicated missed events 0 2 0 Improved",
                "False reviews / eligible station-days 1 / 12 3 / 12 3 / 12 False reviews increased Unchanged",
                "Total reviews / eligible station-days 9 / 12 9 / 12 11 / 12 Total reviews increased Worsened",
            ):
                sync.expect(
                    page.get_by_role("row", name=pattern, exact=True)
                ).to_be_visible()
            replay = page.get_by_role("article", name="Replayed cases")
            sync.expect(
                replay.get_by_role("row", name="PILOT-7", exact=False)
            ).to_contain_text("2026-10-07T00:20:00Z")
            sync.expect(
                replay.get_by_role("row", name="PILOT-8", exact=False)
            ).to_contain_text("2026-10-08T00:22:00Z")
            sync.expect(cases.get_by_role("button")).to_have_text(
                ["PILOT-7", "PILOT-8"]
            )
            cases.get_by_role("button", name="PILOT-7").click()
            sync.expect(
                detail.get_by_text("No adjudicated miss", exact=True)
            ).to_be_visible()
            sync.expect(
                detail.get_by_role("region", name="Routing review handoff")
            ).to_have_count(0)
            with page.expect_download() as downloaded:
                export.click()
            assert (
                '"Synthetic replay ID","","synthetic-routing-replay-v1"'
                in downloaded.value.path().read_text()
            )

            pair.select_option("ack_replay")
            sync.expect(page.get_by_text("HOLD", exact=True)).to_be_visible()
            sync.expect(
                page.locator("#pilot-decision-reason")
            ).to_contain_text("2 guardrails failed")
            sync.expect(
                page.get_by_text("8 of 8 mature cases", exact=True)
            ).to_be_visible()
            sync.expect(
                replay.get_by_role("row", name="PILOT-5", exact=False)
            ).to_contain_text("2026-10-05T00:16:00Z")
            sync.expect(
                replay.get_by_role("row", name="PILOT-6", exact=False)
            ).to_contain_text("Late acknowledgement · 66 min")

            pair.select_option("workload_replay")
            sync.expect(page.get_by_text("Cohort matched", exact=True)).to_be_visible()
            sync.expect(
                page.get_by_text("READY FOR HUMAN REVIEW", exact=True)
            ).to_be_visible()
            sync.expect(
                page.get_by_text("All five guardrails passed", exact=False)
            ).to_be_visible()
            assert not page.get_by_text("HOLD", exact=True).is_visible()
            for pattern in (
                "False reviews / eligible station-days 1 / 12 3 / 12 1 / 12 Pass Improved",
                "Total reviews / eligible station-days 9 / 12 11 / 12 9 / 12 Pass Improved",
            ):
                sync.expect(
                    page.get_by_role("row", name=pattern, exact=True)
                ).to_be_visible()
            workload = page.get_by_role("article", name="False review trace")
            for review_id, expected in (
                ("PILOT-false-1", "PILOT-1-review"),
                ("PILOT-false-2", "PILOT-2-review"),
                ("PILOT-false-3", "Keep distinct packet for review"),
            ):
                sync.expect(
                    workload.get_by_role("row", name=review_id, exact=False)
                ).to_contain_text(expected)
            workload.get_by_text("Kept warranted reviews", exact=True).click()
            sync.expect(workload.get_by_role("listitem")).to_have_count(8)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            with page.expect_download() as downloaded:
                export.click()
            csv = downloaded.value.path().read_text()
            assert '"Workflow decision","","READY FOR HUMAN REVIEW"' in csv
            assert '"PILOT-false-3","","KEEP_DISTINCT_PACKET"' in csv

            pair.select_option("fresh_matched")
            sync.expect(page.get_by_text("Cohort matched", exact=True)).to_be_visible()
            sync.expect(
                page.get_by_role(
                    "row",
                    name="False reviews / eligible station-days 1 / 8 4 / 8 False reviews increased",
                    exact=True,
                )
            ).to_be_visible()

            pair.select_option("fresh_workload")
            sync.expect(page.get_by_text("HOLD", exact=True)).to_be_visible()
            sync.expect(
                page.locator("#pilot-decision-reason")
            ).to_contain_text("2 guardrails failed")
            for pattern in (
                "False reviews / eligible station-days 1 / 8 4 / 8 2 / 8 False reviews increased Improved",
                "Total reviews / eligible station-days 9 / 8 12 / 8 10 / 8 Total reviews increased Improved",
                "FRESH-02-review FRESH-03-review Payload digest Both kept",
                "FRESH-04-review FRESH-05-review Packet ID Both kept",
            ):
                sync.expect(
                    page.get_by_role("row", name=pattern, exact=True)
                ).to_be_visible()
            chart = page.get_by_role(
                "article", name="Fit a line to daily review workload"
            )
            status = chart.get_by_role("status")
            sync.expect(status).to_contain_text("Current MSE 0.938")
            chart.get_by_role("slider").fill("50")
            sync.expect(status).to_contain_text("Current MSE 0.366")
            chart.get_by_role("button", name="Fit best line").click()
            sync.expect(status).to_contain_text("Current MSE 0.176")
            chart.get_by_role("slider").fill("150")
            sync.expect(status).to_contain_text("Current MSE 0.366")
            sync.expect(page.get_by_text("HOLD", exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            pair.select_option("fresh_review_gate")
            sync.expect(page.get_by_text("Cohort matched", exact=True)).to_be_visible()
            sync.expect(
                page.get_by_text("READY FOR HUMAN REVIEW", exact=True)
            ).to_be_visible()
            gate = page.get_by_role("article", name="Evidence review gate")
            for label, readings, disposition in (
                (
                    "FRESH-distinct-1",
                    "24 NTU (valid)",
                    "Two valid readings within threshold",
                ),
                (
                    "FRESH-distinct-2",
                    "2026-11-05 02:00 missing",
                    "Keep for manual review",
                ),
            ):
                row = gate.get_by_role("row", name=label, exact=False)
                sync.expect(row).to_contain_text(readings)
                sync.expect(row).to_contain_text(disposition)
            for metrics_row in (
                "False reviews / eligible station-days 1 / 8 2 / 8 1 / 8 Pass Improved",
                "Total reviews / eligible station-days 9 / 8 10 / 8 9 / 8 Pass Improved",
            ):
                sync.expect(
                    page.get_by_role("row", name=metrics_row, exact=True)
                ).to_be_visible()
            gate.get_by_text(
                "Warranted alerts and evidence provenance", exact=True
            ).click()
            sync.expect(
                gate.get_by_role("cell", name="Keep review · Sustained breach")
            ).to_have_count(8)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

            for branch, value, decision, gate_state in (
                (
                    "fresh_second_below",
                    26,
                    "Request manual verification",
                    "One elevated reading",
                ),
                (
                    "fresh_second_above",
                    34,
                    "Acknowledge sustained-breach review",
                    "Sustained breach",
                ),
            ):
                pair.select_option(branch)
                sync.expect(
                    page.get_by_text("Cohort matched", exact=True)
                ).to_be_visible()
                sync.expect(
                    page.get_by_text("READY FOR HUMAN REVIEW", exact=True)
                ).to_be_visible()
                sync.expect(page.get_by_text("HOLD", exact=True)).to_be_hidden()
                sync.expect(
                    gate.get_by_text("All 8 warranted alerts kept", exact=False)
                ).to_be_visible()
                branch_row = gate.get_by_role(
                    "row", name="FRESH-distinct-2", exact=False
                )
                sync.expect(branch_row).to_contain_text(f"{value} NTU (valid)")
                sync.expect(branch_row).to_contain_text(gate_state)
                audit = page.get_by_role(
                    "article", name="Operator decision and audit trail"
                )
                sync.expect(audit.get_by_role("status")).to_have_text(
                    f"FRESH-distinct-2 · {decision}"
                )
                sync.expect(
                    audit.get_by_role(
                        "row", name="Simulated operator decision", exact=False
                    )
                ).to_contain_text("demo-duty-operator")
                sync.expect(
                    audit.get_by_role(
                        "row", name="Second reading observed", exact=False
                    )
                ).to_contain_text("2026-11-05T02:00:00Z")
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
            audit.get_by_text("Audit digest chain", exact=True).click()
            sync.expect(
                audit.get_by_text("Final event SHA-256", exact=False)
            ).to_be_visible()
            with page.expect_download() as downloaded:
                export.click()
            csv = downloaded.value.path().read_text()
            assert (
                '"Simulated operator decision","FRESH-distinct-2","ACKNOWLEDGE_SUSTAINED_REVIEW"'
                in csv
            )
            assert '"OPERATOR_DISPOSITION","2026-11-05T02:04:00Z"' in csv

            gate.get_by_role(
                "button", name="See how camera evidence reaches the app"
            ).click()
            sync.expect(page.get_by_text("Inputs current", exact=True)).to_be_visible()
            page.get_by_text("Camera model status", exact=True).click()
            model = page.get_by_role("region", name="Camera model", exact=True)
            sync.expect(
                model.get_by_text("Model service offline", exact=True)
            ).to_be_visible()
            sync.expect(model.get_by_text("Release metrics unavailable.")).to_be_visible()
            endpoint = model.get_by_text("POST /v1/vision/analyze", exact=True)
            sync.expect(endpoint).to_be_hidden()
            model.get_by_text("Camera API requirements", exact=True).click()
            sync.expect(endpoint).to_be_visible()
            sync.expect(
                page.get_by_role("heading", name="Camera view, drawn example")
            ).to_be_visible()
            mask = page.get_by_role("button", name="Water mask", exact=True)
            mask.click()
            sync.expect(mask).to_have_attribute("aria-pressed", "true")
            sync.expect(
                page.get_by_role("img", name="Drawn mask", exact=False)
            ).to_be_visible()
            for step in ("1 · Reading", "2 · Rule", "3 · Human decision"):
                sync.expect(page.get_by_role("region", name=step)).to_be_visible()
            sync.expect(page.get_by_text("Invented river gauge, case FLOOD-01")).to_be_visible()
            page.get_by_text("Try a stale or unsure camera", exact=True).click()
            page.get_by_label("Evidence packet").select_option("stale")
            sync.expect(mask).to_be_disabled()
            sync.expect(mask).to_have_attribute("aria-pressed", "false")
            sync.expect(page.locator("#flood-input-status")).not_to_have_text("Inputs current")
            sync.expect(page.get_by_text("Mask withheld", exact=False)).to_be_visible()
            page.get_by_label("Evidence packet").select_option("abstained")
            sync.expect(page.get_by_text("Inputs current", exact=True)).to_be_visible()
            sync.expect(mask).to_be_disabled()
            sync.expect(
                model.get_by_text("Abstention simulation", exact=False)
            ).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors
        finally:
            browser.close()


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_browser_routing_handoff_requires_separate_human_approval(
    request, width, height
):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get(
            "HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path
        )
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        url = request.getfixturevalue("intake_url")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        try:
            page = browser.new_page(
                viewport={"width": width, "height": height},
                is_mobile=width < 500,
                has_touch=width < 500,
            )
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            assert page.goto(url + "/#pilot").status == 200
            page.wait_for_load_state("networkidle")
            page.locator("#pilot-more > summary").click()
            case_panel = page.get_by_role("article", name="Case drill-down")
            choose_role(page, "Supervisor")
            case_panel.get_by_label("Case filter").select_option("missed")
            handoff = case_panel.get_by_role("region", name="Routing review handoff")
            for case_id in ("PILOT-7", "PILOT-8"):
                case_panel.get_by_role("button", name=case_id, exact=True).click()
                with page.expect_response(
                    lambda response: response.url.endswith("/a2a/message:send")
                ) as sent:
                    handoff.get_by_role("button", name="Send A2A handoff").click()
                assert sent.value.status == 200
                assert (
                    sent.value.json()["task"]["status"]["state"]
                    == "TASK_STATE_COMPLETED"
                )
                sync.expect(
                    handoff.get_by_text("No audit record", exact=True)
                ).to_be_visible()
                with page.expect_response(
                    lambda response: response.url.endswith("/commit")
                ) as denied:
                    handoff.get_by_role("button", name="Record audit entry").click()
                assert denied.value.status == 409
                sync.expect(handoff.get_by_role("status")).to_contain_text(
                    "human approval is required"
                )
                if case_id == "PILOT-8":
                    break
                approve = handoff.get_by_role(
                    "button", name="Approve as duty supervisor"
                )
                sync.expect(approve).to_be_disabled()
                handoff.get_by_role(
                    "checkbox", name="I reviewed this exact proposal"
                ).check()
                approve.click()
                sync.expect(handoff.get_by_role("status")).to_contain_text(
                    "Approved by the demo duty supervisor"
                )
                sync.expect(
                    handoff.get_by_text("No audit record", exact=True)
                ).to_be_visible()
                handoff.get_by_role("button", name="Record audit entry").click()
                sync.expect(handoff.get_by_role("status")).to_contain_text(
                    "Audit record committed"
                )
                sync.expect(
                    handoff.get_by_text("demo-audit-recorder", exact=True)
                ).to_be_visible()
            sync.expect(page.get_by_text("HOLD", exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert errors == []
        finally:
            browser.close()


@pytest.mark.parametrize("intake_url", ["integrated"], indirect=True)
def test_station_replay_keeps_public_context_and_future_outcomes_separate(intake_url):
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as playwright:
        chromium = os.environ.get("HYDROSHIELD_CHROMIUM_PATH", playwright.chromium.executable_path)
        if not Path(chromium).is_file():
            pytest.skip("Chromium is required for the local browser test")
        browser = playwright.chromium.launch(executable_path=chromium, headless=True)
        page = browser.new_page()
        errors, requests = [], []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        def latest(route):
            requests.append(route.request.url)
            if len(requests) > 1:
                return route.fulfill(json={"status": "unavailable"})
            route.fulfill(json={
                "status": "available", "value_fnu": 81.9, "age_seconds": 7200,
                "approval_status": "Provisional", "observed_at_utc": "2026-12-13T06:00:00Z",
                "checked_at_utc": "2026-12-13T08:00:00Z",
            })

        page.route("**/demo/research/hackberry-bay", latest)
        page.set_default_timeout(6000)
        page.goto(intake_url + "/#indicators")
        page.get_by_role("button", name="Turbidity replay", exact=True).click()
        target = lambda key: page.locator("#ts-" + key)
        sync.expect(target("now")).to_have_text("49.7 FNU")
        sync.expect(target("plot")).to_be_visible()
        assert not requests and not target("outcome").is_visible()
        for width in (320, 390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert target("plot").is_visible()
        before = target("cards").text_content()
        assert "39 of 310" in before and "69 of 310" in before
        page.get_by_text("Latest reading, method and source", exact=True).click()
        page.get_by_text("Would the models have flagged a rise?", exact=True).click()
        target("check").click()
        sync.expect(target("latest-value")).to_contain_text("Delayed · 81.90 FNU · Provisional")
        target("check").click()
        sync.expect(target("latest-value")).to_contain_text("No verified reading")
        assert "81.90" not in target("latest-value").inner_text()
        assert target("cards").text_content() == before and len(requests) == 2
        target("reveal").click()
        sync.expect(target("outcome")).to_contain_text("Current reading false review")
        target("flag").click()
        assert target("time").input_value() != "55" and not target("outcome").is_visible()
        target("date").select_option("2025-01-03")
        target("time").select_option("101")
        target("reveal").click()
        sync.expect(target("outcome")).to_contain_text("unscored review")
        target("next").click()
        assert target("reveal").is_disabled() and not target("outcome").is_visible()
        assert target("now").inner_text() == "Missing reading"
        target("next").click()
        assert "Incomplete two-hour history" in target("cards").inner_text()
        target("date").select_option("2025-01-05")
        target("time").select_option("203")
        target("reveal").click()
        sync.expect(target("outcome")).to_contain_text("Crossed after 30 minutes · LoRA rise detected")
        target("station").select_option("1")
        assert not target("latest").is_visible() and not target("outcome").is_visible()
        assert "8 of 63" in target("cards").inner_text()
        target("date").select_option("2025-01-01")
        target("time").select_option("0")
        assert target("prev").is_disabled() and target("plot").locator("circle").count() == 1
        assert not errors
        browser.close()

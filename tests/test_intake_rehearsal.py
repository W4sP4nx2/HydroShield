import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

from fastapi.testclient import TestClient

from backend.intake_demo import COOKIE, create_app
from backend.intake_rehearsal import REFERENCE_EVENTS, evaluate_event, observed_readings
from hydroshield.research_runs import receipt_digest

ORIGIN = "http://127.0.0.1:8765"
ACK = "/demo/intake/cases/{case_id}/acknowledge"
HANDOFF = "/demo/intake/cases/{case_id}/handoff"


def act_as(client, role):
    assert client.post("/demo/session", headers={"Origin": ORIGIN}, json={"account": f"demo-{role}"}).json()["current"] == role


def test_dashboard_mounts_existing_model_api_with_release_gate(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDROSHIELD_MODEL_PATH", str(tmp_path / "missing.onnx"))
    monkeypatch.setenv("HYDROSHIELD_RELEASE_BUNDLE_PATH", str(tmp_path / "release.json"))
    monkeypatch.delenv("HYDROSHIELD_API_TOKEN", raising=False)
    monkeypatch.delenv("HYDROSHIELD_TOKEN_REGISTRY_PATH", raising=False)
    with TestClient(create_app(tmp_path / "demo.sqlite3", edge_api=True), base_url=ORIGIN) as client:
        assert client.get("/").status_code == 200
        status = client.get("/edge/health").json()
        assert status["service_status"] == "NOT_READY"
        assert status["analysis_enabled"] is False
        assert status["model_configured"] is False
        assert "RELEASE_BUNDLE_MISSING" in status["blockers"]
        assert "/v1/vision/analyze" in client.get("/edge/openapi.json").json()["paths"]
        assert client.get("/edge/docs").status_code == 200
        response = client.post("/edge/v1/vision/analyze", json={})
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "SERVICE_NOT_READY"


def test_intake_api_from_evidence_to_durable_ack_and_full_cohort(tmp_path):
    database = tmp_path / "rehearsal.sqlite3"
    with TestClient(create_app(database), base_url=ORIGIN) as client:
        assert client.get("/demo/research/hackberry-bay").status_code == 401  # No browser session yet.
        assert client.get("/intake-rehearsal").status_code == 200
        before = client.get("/demo/intake/state").json()
        qualified, held = before["cases"]
        assert qualified["state"] == "QUALIFIED"
        assert qualified["trigger_record_ids"] == ["READ-0900", "READ-0905"]
        assert qualified["qualified_at_utc"] == "2026-12-05T09:05:00Z"
        assert qualified["sensor_health"]["state"] == "CURRENT"
        assert qualified["laboratory_result"]["interpretation"] == "ABNORMAL"
        assert held["state"] == "HELD"
        assert held["missing_times"] == ["2026-12-05T10:05:00Z"]
        assert held["sensor_health"] == {
            "state": "STALE",
            "last_observed_at_utc": "2026-12-05T10:00:00Z",
            "age_minutes": 5,
            "max_age_minutes": 2,
        }
        assert [record["value"] for record in held["scada_records"]] == [
            "RUNNING",
            "LAST_VALUE_HELD",
        ]
        assert held["laboratory_result"]["interpretation"] == "NORMAL"
        assert before["pilot"]["acknowledged_cases"] == 0
        assert before["pilot"]["mature_cases"] == 2
        assert before["pilot"]["missed_event_ids"] == ["INTAKE-02"]

        headers = {"Origin": ORIGIN}
        payload = {
            "reviewer": "Synthetic reviewer",
            "confirmed": True,
            "evidence_sha256": qualified["evidence_sha256"],
        }
        active_path = ACK.format(case_id="INTAKE-01")
        held_path = ACK.format(case_id="INTAKE-02")
        assert client.post(active_path, headers=headers, json=payload).status_code == 401  # Nobody has signed in yet.
        act_as(client, "supervisor")
        assert client.post(active_path, headers=headers, json=payload).status_code == 403
        act_as(client, "operator")
        assert client.post(active_path, json=payload).status_code == 403
        assert (
            client.post(
                active_path, headers=headers, json={**payload, "confirmed": False}
            ).status_code
            == 422
        )
        assert (
            client.post(
                active_path,
                headers=headers,
                json={**payload, "evidence_sha256": "f" * 64},
            ).status_code
            == 409
        )
        assert (
            client.post(
                held_path,
                headers=headers,
                json={
                    **payload,
                    "evidence_sha256": held["evidence_sha256"],
                },
            ).status_code
            == 409
        )

        response = client.post(active_path, headers=headers, json=payload)
        assert response.status_code == 200
        ack = response.json()
        assert ack["simulated_acknowledged_at_utc"] == "2026-12-05T09:17:00+00:00"
        assert ack["evidence_sha256"] == qualified["evidence_sha256"]
        assert client.post(active_path, headers=headers, json=payload).json() == ack
        assert (
            client.post(
                active_path,
                headers=headers,
                json={
                    **payload,
                    "reviewer": "Different alias",
                },
            ).status_code
            == 409
        )
        ready = client.get("/ready")  # The page works, but no agent service is configured here.
        assert ready.status_code == 503
        assert {item["name"]: item["ready"] for item in ready.json()["checks"]} == {"dashboard": True, "agents": False}
        session = dict(client.cookies)

    with TestClient(create_app(database), base_url=ORIGIN, cookies=session) as reopened:
        after = reopened.get("/demo/intake/state").json()
        assert after["acknowledgements"] == {"INTAKE-01": ack}
        assert after["pilot"]["cohort_sha256"] == before["pilot"]["cohort_sha256"]
        assert after["pilot"]["acknowledged_cases"] == 1
        assert after["pilot"]["mature_cases"] == 2
        assert after["pilot"]["median_acknowledgement_minutes"] == 12
        assert after["pilot"]["unacknowledged_cases"] == 1
        assert after["pilot"]["missed_event_ids"] == ["INTAKE-02"]
        assert after["pilot"]["decision"] == "HOLD"
        assert after["model_calls"] == after["external_interventions"] == 0

    with TestClient(create_app(database), base_url=ORIGIN) as other_session:
        other_session.get("/intake-rehearsal")
        assert other_session.get("/demo/intake/state").json()["acknowledgements"] == {}


def test_unusable_or_duplicate_readings_do_not_satisfy_frozen_schedule():
    records = observed_readings()["INTAKE-01"]
    first, second = records
    stale = second.model_copy(update={"quality_status": "suspect"})
    duplicate_slot = first.model_copy(update={"record_id": "duplicate-slot"})
    for readings in [(first, stale), (first, duplicate_slot)]:
        result = evaluate_event(REFERENCE_EVENTS[0], readings)
        assert result["state"] == "HELD"
        assert result["qualified_at_utc"] is None
        assert result["missing_times"] == ["2026-12-05T09:05:00Z"]


def test_intake_state_uses_one_snapshot_during_ack_and_handoff(tmp_path, monkeypatch):
    database = tmp_path / "snapshot.sqlite3"
    app = create_app(database)
    connect = sqlite3.connect
    with closing(connect(database)) as db:
        db.execute("PRAGMA journal_mode=WAL")
    handoff_read = Event()
    writes_done = Event()

    def trace(sql):
        if (
            sql.startswith("SELECT case_id, evidence_sha256, receipt_json")
            and "FROM intake_handoff_receipts" in sql
            and not handoff_read.is_set()
        ):
            handoff_read.set()
            writes_done.wait(timeout=10)

    def traced_connect(path, *args, **kwargs):
        db = connect(path, *args, **kwargs)
        if path == database:
            db.set_trace_callback(trace)
        return db

    cookies = {COOKIE: "a" * 32}
    state_url = "/demo/intake/state"
    with (
        TestClient(app, base_url=ORIGIN, cookies=cookies) as reader,
        TestClient(app, base_url=ORIGIN, cookies=cookies) as writer,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        case = reader.get(state_url).json()["cases"][0]
        decision = {"confirmed": True, "evidence_sha256": case["evidence_sha256"]}
        headers = {"Origin": ORIGIN}
        monkeypatch.setattr(sqlite3, "connect", traced_connect)
        concurrent_read = pool.submit(reader.get, state_url)
        try:
            assert handoff_read.wait(timeout=10)
            act_as(writer, "operator")
            ack = writer.post(
                ACK.format(case_id=case["case_id"]),
                headers=headers,
                json={**decision, "reviewer": "Demo duty operator"},
            )
            assert ack.status_code == 200
            act_as(writer, "supervisor")
            handoff = writer.post(
                HANDOFF.format(case_id=case["case_id"]),
                headers=headers,
                json={**decision, "approver_id": "demo-duty-supervisor"},
            )
            assert handoff.status_code == 200
        finally:
            writes_done.set()

        during = concurrent_read.result(timeout=10).json()
        assert during["acknowledgements"] == {}
        assert during["handoffs"] == {}
        assert during["pilot"]["acknowledged_cases"] == 0

        after = reader.get(state_url).json()
        assert after["acknowledgements"][case["case_id"]] == ack.json()
        assert after["handoffs"][case["case_id"]] == handoff.json()
        assert after["pilot"]["acknowledged_cases"] == 1


def test_abnormal_lab_cannot_replace_online_signal_or_out_of_scope_record():
    first, second = observed_readings()["INTAKE-01"]
    result = evaluate_event(REFERENCE_EVENTS[0], (first,))
    assert result["laboratory_result"]["interpretation"] == "ABNORMAL"
    assert result["state"] == "HELD"
    assert result["handoff"]["recipient_role"] == "OT lead"
    foreign = second.model_copy(update={"station_id": "SYN-OTHER"})
    rejected = evaluate_event(REFERENCE_EVENTS[0], (first, foreign))
    assert rejected["state"] == "HELD"
    assert rejected["handoff"] is None
    assert rejected["usable_reading_ids_by_time"] == {
        "2026-12-05T09:00:00Z": first.record_id,
    }

    held_reading, = observed_readings()["INTAKE-02"]
    foreign = held_reading.model_copy(update={
        "station_id": "SYN-OTHER", "record_id": "FOREIGN-1000", "value": 999,
    })
    held = evaluate_event(REFERENCE_EVENTS[1], (foreign, held_reading))
    assert held["usable_reading_ids_by_time"] == {
        "2026-12-05T10:00:00Z": held_reading.record_id,
    }
    assert held["sensor_health"]["state"] == "STALE"
    assert held["evidence_sha256"] == receipt_digest({
        key: value for key, value in held.items()
        if key not in ("evidence_sha256", "usable_reading_ids_by_time")
    })


def test_only_supervisor_can_approve_each_exact_handoff(tmp_path):
    database = tmp_path / "approvals.sqlite3"
    headers = {"Origin": ORIGIN}
    with TestClient(create_app(database), base_url=ORIGIN) as client:
        client.get("/intake-rehearsal")
        before = client.get("/demo/intake/state").json()
        fresh, stale = before["cases"]

        def approval_payload(case):
            return {
                "approver_id": "demo-duty-supervisor",
                "evidence_sha256": case["evidence_sha256"],
                "confirmed": True,
            }

        water_url = HANDOFF.format(case_id=fresh["case_id"])
        ot_url = HANDOFF.format(case_id=stale["case_id"])
        ot_payload = approval_payload(stale)
        act_as(client, "operator")
        assert client.post(ot_url, headers=headers, json=ot_payload).status_code == 403
        act_as(client, "supervisor")
        assert client.post(ot_url, json=ot_payload).status_code == 403
        for role in ("demo-duty-operator", "demo-ot-lead", "unknown"):
            denied = client.post(
                ot_url, headers=headers, json={**ot_payload, "approver_id": role}
            )
            assert denied.status_code == 403
        assert (
            client.post(
                ot_url, headers=headers, json={**ot_payload, "confirmed": False}
            ).status_code
            == 422
        )
        assert (
            client.post(
                ot_url,
                headers=headers,
                json={**ot_payload, "evidence_sha256": "0" * 64},
            ).status_code
            == 409
        )
        assert (
            client.post(
                ot_url,
                headers=headers,
                json={**ot_payload, "recipient_role": "Water-quality analyst"},
            ).status_code
            == 422
        )
        assert (
            client.post(
                water_url, headers=headers, json=approval_payload(fresh)
            ).status_code
            == 409
        )

        ot_approval = client.post(ot_url, headers=headers, json=ot_payload)
        assert ot_approval.status_code == 200
        ot_receipt = ot_approval.json()
        assert ot_receipt["recipient_role"] == "OT lead"
        assert ot_receipt["action"] == "check_sensor_feed"
        assert ot_receipt["approver_role"] == "Duty supervisor"
        assert ot_receipt["acknowledgement_receipt_sha256"] is None
        assert ot_receipt["execution_mode"] == "LOCAL_SIMULATION"
        assert (
            client.post(ot_url, headers=headers, json=ot_payload).json() == ot_receipt
        )
        after_ot = client.get("/demo/intake/state").json()
        assert after_ot["pilot"] == before["pilot"]
        assert after_ot["acknowledgements"] == {}
        assert after_ot["cases"][1]["state"] == "HELD"

        act_as(client, "operator")
        ack = client.post(
            ACK.format(case_id=fresh["case_id"]),
            headers=headers,
            json={
                "reviewer": "Demo duty operator",
                "evidence_sha256": fresh["evidence_sha256"],
                "confirmed": True,
            },
        )
        assert ack.status_code == 200
        act_as(client, "supervisor")
        water_approval = client.post(
            water_url, headers=headers, json=approval_payload(fresh)
        )
        assert water_approval.status_code == 200
        water_receipt = water_approval.json()
        assert water_receipt["recipient_role"] == "Water-quality analyst"
        assert water_receipt["approver_role"] == "Duty supervisor"
        assert water_receipt["acknowledgement_receipt_sha256"] == receipt_digest(
            ack.json()
        )
        assert water_receipt["evidence_sha256"] == fresh["evidence_sha256"]
        session = dict(client.cookies)

    with TestClient(create_app(database), base_url=ORIGIN, cookies=session) as reopened:
        state = reopened.get("/demo/intake/state").json()
        assert state["handoffs"] == {
            "INTAKE-01": water_receipt,
            "INTAKE-02": ot_receipt,
        }
        assert state["external_interventions"] == state["model_calls"] == 0
        assert state["pilot"]["acknowledged_cases"] == 1
        assert state["pilot"]["missed_event_ids"] == ["INTAKE-02"]

    with TestClient(create_app(database), base_url=ORIGIN) as new_session:
        new_session.get("/intake-rehearsal")
        assert new_session.get("/demo/intake/state").json()["handoffs"] == {}


def test_previous_acknowledgement_revision_is_preserved_and_can_be_replaced_in_view(
    tmp_path,
):
    database = tmp_path / "previous.sqlite3"
    run = "a" * 32
    previous_evidence = "b" * 64
    with sqlite3.connect(database) as db:
        db.execute(
            """CREATE TABLE intake_acknowledgements (
                   run_id TEXT, case_id TEXT, reviewer TEXT, evidence_sha256 TEXT,
                   simulated_acknowledged_at_utc TEXT, recorded_at_utc TEXT,
                   PRIMARY KEY (run_id, case_id))"""
        )
        db.execute(
            "INSERT INTO intake_acknowledgements VALUES (?, ?, ?, ?, ?, ?)",
            (
                run,
                "INTAKE-01",
                "Old reviewer",
                previous_evidence,
                "2026-12-05T09:17:00+00:00",
                "2026-12-05T10:00:00+00:00",
            ),
        )

    with TestClient(
        create_app(database), base_url=ORIGIN, cookies={COOKIE: run}
    ) as client:
        state = client.get("/demo/intake/state").json()
        assert state["acknowledgements"] == {}
        evidence = state["cases"][0]["evidence_sha256"]
        act_as(client, "operator")
        ack = client.post(
            ACK.format(case_id="INTAKE-01"),
            headers={"Origin": ORIGIN},
            json={
                "reviewer": "New reviewer",
                "evidence_sha256": evidence,
                "confirmed": True,
            },
        )
        assert ack.status_code == 200
        assert (
            client.get("/demo/intake/state").json()["acknowledgements"]["INTAKE-01"]
            == ack.json()
        )
    with sqlite3.connect(database) as db:
        digests = db.execute(
            "SELECT evidence_sha256 FROM intake_acknowledgement_receipts"
        ).fetchall()
        assert set(digests) == {(previous_evidence,), (evidence,)}

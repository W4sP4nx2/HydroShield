"""Chronology, missing evidence, native parity and the pinned event receipt."""

from datetime import datetime, timedelta
import json
import shutil

import pytest

from backend.cluster import regional_monitor as live
from scripts import benchmark_regional as bench, regional_archive as archive

HOUR = timedelta(hours=1)
END = datetime(2024, 10, 3, 20)
EVENT = ("2024-10-03 20:00", "test", "ct2")


def sample():
    return {END - i * HOUR: 2800 for i in range(16)}


def scored(rows):
    flags = {t: ("reached" if v >= 3700 else "observe") for t, v in rows.items()}
    return bench.score_event("th", EVENT, rows, flags)


def test_same_time_and_future_cues_are_not_early():
    rows = sample()
    rows[END] = 4000
    rows[END + HOUR] = 4100
    assert scored(rows)["rust"]["result"] == "miss"
    assert scored(rows)["at_event"] == "reached"


def test_window_is_half_open_and_counts_a_flood_once():
    rows = sample()
    rows[END - 13 * HOUR] = 3900
    assert scored(rows)["rust"]["result"] == "miss"
    rows[END - 12 * HOUR] = 3750
    rows[END - HOUR] = 3800
    case = scored(rows)
    assert case["rust"]["lead_min"] == 720 and case["rust"]["ongoing"]
    assert bench.summary([case], "rust")["hits"] == 1


@pytest.mark.parametrize("missing", [1, 12, 13, 14])
def test_gaps_do_not_turn_into_misses(missing):
    rows = sample()
    rows.pop(END - missing * HOUR)
    case = scored(rows)
    assert case["rust"]["result"] == "unknown"
    assert bench.summary([case], "rust")["misses"] == 0
    rows[END - 3 * HOUR] = 3900
    case = scored(rows)
    assert case["rust"]["lead_min"] == 180 and not case["complete"]


def test_unobserved_control_is_not_a_true_negative():
    case = bench.score_event("br", archive.CONTROL, {}, {}, control=True)
    summary = bench.summary([case], "rust")
    assert summary["false_alarms"] is None and summary["controls"] == 0
    assert summary["median_minutes"] is None


def test_non_grid_impact_uses_minutes_before_report():
    time = END - timedelta(minutes=10)
    event = ("2024-10-03 20:09", "report", "test")
    case = bench.score_event("bkk", event, {time: 1940}, {time: "rising"})
    assert case["rust"]["lead_min"] == 19
    assert case["baseline"]["result"] == "unknown"


def test_grouped_rises_preserve_uncertain_followup():
    series = sample()
    flags = {END - 12 * HOUR: "rising", END - 11 * HOUR: "rising"}
    assert bench.rise_check("th", series, flags) == dict(
        crossed=0, unconfirmed=1, unknown=0
    )
    series.pop(END - HOUR)
    assert bench.rise_check("th", series, flags)["unknown"] == 1
    series[END] = 3700
    assert bench.rise_check("th", series, flags)["crossed"] == 1


def test_digest_rejects_revision_before_parsing(tmp_path):
    data = tmp_path / "wrong"
    data.write_bytes(b"{}")
    with pytest.raises(ValueError, match="changed"):
        archive.verified(data, "th", "2024-09", False)
    with pytest.raises(ValueError, match="Unregistered"):
        archive.url("th", "2026-01")


def test_calendar_order_datum_and_nulls():
    start = datetime(2024, 9, 1)
    rows = [dict(datetime=str(start + i * HOUR)[:16], value=302.4) for i in range(720)]
    doc = {"result": "OK", "data": dict(min_bank=304.2, graph_data=rows)}
    for i, value in enumerate([None, "NaN", False, 422]):
        rows[i]["value"] = value
    data, total, bad = archive.parse("th", "2024-09", json.dumps(doc))
    assert total == 720 and bad == 3 and len(data) == 716
    assert data[start + 4 * HOUR] == 1900 and start not in data
    rows[2]["datetime"] = rows[1]["datetime"]
    with pytest.raises(ValueError, match="duplicate"):
        archive.parse("th", "2024-09", json.dumps(doc))
    doc["data"]["min_bank"] = 3.7
    with pytest.raises(ValueError, match="datum"):
        archive.parse("th", "2024-09", json.dumps(doc))


@pytest.mark.skipif(not shutil.which("rustc"), reason="Offline Rust compiler required")
def test_batch_has_no_future_leakage_and_matches_live(tmp_path, monkeypatch):
    from scripts.build_regional_warning import build

    build(tmp_path)
    monkeypatch.setattr(live, "WORKER", tmp_path / live.WORKER.name)
    assert live.verified()
    binary = bench.compile_rules(tmp_path)
    for city in ("br", "th", "bkk"):
        band = archive.BANDS[city]
        step = timedelta(seconds=live.CADENCE[city])
        series = {
            END + step * i: band + delta
            for i, delta in [(0, -500), (1, -350), (2, -200), (3, 0), (5, -170)]
        }
        batch = bench.replay(binary, city, series)
        case = {}
        for t, mm in series.items():
            now = int((t - datetime(1970, 1, 1)).total_seconds())
            observation = dict(level=dict(at=now, mm=mm, ref=band))
            case = live.assemble(city, observation, case, now, True)
            assert case["signals"]["level"] == batch[t]
            assert case["signals"]["rain"] == "hold"
            assert (
                bench.replay(binary, city, {k: v for k, v in series.items() if k <= t})[
                    t
                ]
                == batch[t]
            )


@pytest.mark.skipif(
    not shutil.which("rustc") or not archive.CACHE.is_dir(),
    reason="Download the frozen public archive first",
)
def test_offline_archive_to_published_ui_receipt(monkeypatch):
    def offline(*a, **kw):
        pytest.fail("Replay attempted a network request")

    monkeypatch.setattr(archive.httpx, "get", offline)
    report = bench.benchmark()
    assert bench.render(report) == bench.OUTPUT.read_text()
    cities = report["cities"]
    assert [cities[k]["rust"]["hits"] for k in ("br", "th", "bkk")] == [2, 2, 1]
    assert [cities[k]["rust"]["median_minutes"] for k in ("br", "th", "bkk")] == [
        180,
        480,
        149,
    ]
    assert cities["br"]["rust"]["false_alarms"] == 1
    assert cities["th"]["baseline"]["median_minutes"] == 450
    assert cities["bkk"]["rust"]["misses"] == 1
    assert cities["bkk"]["baseline"]["unknown"] == 1
    assert cities["bkk"]["coverage"]["rejected"] == 1
    assert cities["bkk"]["rises"] == dict(crossed=0, unconfirmed=15, unknown=3)
    assert cities["bkk"]["rust"]["false_alarms"] is None
    assert len(cities["bkk"]["untimed"]) == 2
    assert all(
        archive.SOURCES[event["source"]].startswith("https://")
        for result in cities.values()
        for event in result["cases"]
    )


def test_live_failure_holds_then_rechecks_without_reusing_old_cue(monkeypatch):
    from subprocess import TimeoutExpired

    def fail(*args):
        raise TimeoutExpired("regional", 2)

    def complete(*args):
        return dict(level="observe", rain="observe", rate=0)

    packet = dict(
        level=dict(at=1000, mm=2450, ref=4000), rain=dict(at=1000, centi_mm=0)
    )
    old = dict(signals=dict(level="reached", rain="heavy"), trace=[])
    monkeypatch.setattr(live, "native", fail)
    held = live.assemble("br", packet, old, 1000, True)
    view = live.present(held, 1000)
    assert (
        not view["native"]
        and view["level"]["signal"] == view["rain"]["signal"] == "hold"
    )
    monkeypatch.setattr(live, "native", complete)
    retry = live.present(live.assemble("br", packet, held, 1100, True), 1100)
    assert retry["native"] and retry["level"]["signal"] == "observe"
    assert retry["id"] != view["id"] and retry["level"]["at"] == 1000

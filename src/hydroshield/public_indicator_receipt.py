"""Read-only approved public indicator snapshots shared by the dashboard and A2A."""

from hashlib import sha256
import json
from pathlib import Path

PUBLIC_RECEIPTS = {
    "2f68be4f41d1d8c759cfb397f468770f4570b5de9509ee4482e3f3f9fe00e0d1": 5,
    "70f6e2171a98ceb49b86b7464f0f4db9adc51bbc0c5f818944ddad8b4bdd2ac6": 4,
    "50d6d34585bd905204f14f2222067e11fcf73bec16cc6f5c88504d527025106e": 3,
    "fa52e2aa563c7d9be120d48054cbdc695104081a5397097d4ff3d72bd352c1fb": 1,
    "f5d05fdbc37d5f8f8b0bcd7a58fba6c58649cf89e68ff6aa896a5b8da6c5afd4": 2,
}
MAX_BYTES = 32_768


def read_public_indicators(path: Path) -> dict:
    return read_public_snapshot(path)[0]


def read_public_snapshot(path: Path) -> tuple[dict, str]:
    """Validate one bounded read, returning its parsed packet and exact file digest."""
    if not path.is_file():
        raise ValueError("Expected a regular indicator receipt")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    file_sha256 = sha256(raw).hexdigest()
    version = PUBLIC_RECEIPTS.get(file_sha256)
    if len(raw) > MAX_BYTES or version is None:
        raise ValueError("public indicators require the pinned offline evidence packet")
    packet = json.loads(raw)
    advisory = packet["advisory"]
    if (
        packet["schema_version"] != version
        or packet["scope"] != "historical public research"
        or packet["dataset_alignment"] != "INDEPENDENT_SCOPES"
        or packet["decision"] != "REQUEST_INDEPENDENT_REVIEW"
        or packet["fine_tuning"]["status"] != "RESEARCH_ONLY"
        or advisory["mode"] != "LOCAL_DEFAULT"
        or advisory["network_called"] is not False
        or advisory["packet_sha256"] != packet["evidence_sha256"]
    ):
        raise ValueError("Unexpected public indicator scope")
    if version in (2, 3, 4, 5) and (
        packet["buoy_transfer"]["deployment_authorized"] is not False
        or packet["buoy_transfer"]["status"] != "RESEARCH_ONLY"
        or packet["field_transfer"]["deployment_authorized"] is not False
        or packet["field_transfer"]["status"] != "RESEARCH_ONLY"
        or any(packet["native_replay"][card["id"]]["parity"] is not True for card in packet["indicators"])
    ):
        raise ValueError("Unexpected field model release or native replay status")
    if version in (3, 4, 5):
        study = packet["rise_study"]
        if (
            study["status"] != "RESEARCH_ONLY"
            or study["deployment_authorized"] is not False
            or study["station_id"] != "USGS-07380260"
            or set(study["forecasts"]) != {"30", "120"}
        ):
            raise ValueError("Unexpected rise study scope")
    if version in (4, 5):
        external = packet["external_rise"]
        if (
            external["status"] != "RESEARCH_ONLY"
            or external["deployment_authorized"] is not False
            or external["frozen_sha256"] != packet["rise_study"]["frozen_sha256"]
            or external["station_id"] != "USGS-073802512"
            or set(external["forecasts"]) != {"30", "120"}
        ):
            raise ValueError("Unexpected external study scope")
    if version == 5:
        timing = packet["review_timing"]
        data = {k: v for k, v in packet.items() if k not in ("advisory", "evidence_sha256")}
        if (
            timing["deployment_authorized"] is not False
            or timing["status"] != "RESEARCH_ONLY"
            or timing["upstream"]["deployment_authorized"] is not False
            or timing["upstream"]["station_id"] != packet["external_rise"]["station_id"]
            or PUBLIC_RECEIPTS.get(timing["parent_sha256"]) != 4
            or set(timing["stations"]) != {"USGS-07380260", "USGS-073802512"}
            or sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
            != packet["evidence_sha256"]
        ):
            raise ValueError("Unexpected timing study scope or evidence")
    return packet, file_sha256

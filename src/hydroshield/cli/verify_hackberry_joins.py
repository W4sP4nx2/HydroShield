"""Rebuild both clocks with integer minutes and raw publisher files."""

import csv, hashlib, re
from collections import Counter
from datetime import datetime, timedelta, UTC
from decimal import Decimal


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rows(file):
    with file.open("r", encoding="utf-8-sig", newline="") as fh:
        yield from csv.DictReader(fh)


def minute(t):
    return int(t.timestamp() // 60)


def parse(s):
    t = datetime.fromisoformat(s)
    assert t.utcoffset() == timedelta(0) and not t.second and not t.microsecond
    return minute(t)


def utc(x):
    return datetime.fromtimestamp(x * 60, UTC)


def check_hydro(folder, station, code, units, series):
    raw = {}
    for f in folder.glob("*Q*.csv"):
        for r in rows(f):
            assert (
                r["monitoring_location_id"] == station
                and r["time_series_id"] == series
                and r["parameter_code"] == code
                and r["unit_of_measure"] == units
                and r["statistic_id"] == "00011"
            )
            if r["qualifier"] or r["approval_status"] != "Approved":
                continue
            time = parse(r["time"])
            if time % 15 or time < parse("2024-01-01T00:00:00Z"):
                continue
            assert time not in raw
            raw[time] = Decimal(r["value"])
    saved = {
        parse(r["time_utc"]): Decimal(r["flow_cfs" if code == "00060" else "level_ft"])
        for r in rows(folder / "measurements.csv")
        if parse(r["time_utc"]) >= parse("2024-01-01T00:00:00Z")
    }
    assert saved == raw
    return raw


def check_asos(root):
    raw = {"gao": {}, "nbg": {}}
    for f in (root / "rain").glob("metar*.csv"):
        for r in rows(f):
            time = parse(r["valid"].replace(" ", "T") + "Z")
            if time % 60 != 55 or time < parse("2024-01-01T00:00:00Z") or time >= parse("2026-01-01T00:00:00Z"):
                continue
            tokens = r["metar"].split()
            site = r["station"].lower()
            assert "K" + site.upper() in tokens and utc(time).strftime("%d%H%MZ") in tokens
            if {"PNO", "P////", "NIL", "P0000"} & set(tokens) or "RMK" not in tokens or r["p01i"] in ("", "T", "M"):
                continue
            m = Decimal(r["p01i"])
            pi = [Decimal(s[1:]) / 100 for s in tokens[tokens.index("RMK") + 1 :] if re.fullmatch(r"P\d{4}", s)]
            if m > 0 and pi != [m]:
                continue
            if m == 0:
                wet = any(
                    re.fullmatch(r"[+-]?(VC)?(SH|TS|FZ)?(RA|DZ|SN|SG|IC|PL|GR|GS|UP)+", q)
                    for q in tokens[: tokens.index("RMK")]
                )
                if wet or pi or "AO2" not in tokens or {"6////", "7////"} & set(tokens):
                    continue
            assert time not in raw[site]
            raw[site][time] = m * Decimal("25.4")
    for site, f in [("gao", "screened.csv"), ("nbg", "screened_nbg.csv")]:
        saved = {
            parse(r["time_utc"]): Decimal(r["value_mm"])
            for r in rows(root / "rain" / f)
            if parse(r["time_utc"]) >= parse("2024-01-01T00:00:00Z")
        }
        assert saved == raw[site], (len(saved), len(raw[site]), list(set(saved) - set(raw[site]))[:5])
    return raw


def check_origins(folder, yr):
    raw = {}
    for f in folder.glob(f"{yr}-Q*.csv"):
        for r in rows(f):
            assert (
                r["monitoring_location_id"] == "USGS-073802512"
                and r["parameter_code"] == "63680"
                and r["statistic_id"] == "00011"
                and r["approval_status"] == "Approved"
                and not r["qualifier"]
            )
            t = parse(r["time"])
            assert utc(t).year == yr and t not in raw and t % 30 == 0
            raw[t] = Decimal(r["value"])
    splits = [parse(f"{yr}-01-01T00:00:00Z")]
    if yr == 2024:
        splits.append(parse("2024-10-01T00:00:00Z"))
    checks = {}
    for t, v in raw.items():
        start = max(s for s in splits if s <= t)
        if v <= Decimal("60.3") and t - 120 >= start and all(t - back in raw for back in [30, 60, 90, 120]):
            checks[t] = start
    return checks


def load_sources(root):
    return {
        "level": check_hydro(root / "level", "USGS-07380330", "00065", "ft", "fba4567d8d8342138c867c78c5141ff8"),
        "mud": check_hydro(
            root / "level" / "mud-lake", "USGS-073802511", "00065", "ft", "6cd09ff07fc640b0a1724addc45470a5"
        ),
        "flow": check_hydro(
            root / "flow", "USGS-295501090190400", "00060", "ft^3/s", "f62e5a1f218943b6a2f40ced791fe6c4"
        ),
        **check_asos(root),
    }


def verify(records, sources, checks):
    events = set()
    details = Counter()
    for row in records:
        t = parse(row["check_utc"])
        lag = int(row["lag_h"])
        assert t in checks and lag in (1, 4) and (t, lag) not in events
        events.add((t, lag))
        start = checks[t]
        for sensor, src in sources.items():
            rain = sensor in ("gao", "nbg")
            anchor = t - 60 * lag
            if rain:
                anchor -= (anchor - 55) % 60
            unit = "mm" if rain else "ft" if sensor in ("level", "mud") else "cfs"
            assert parse(row[sensor + "_required_utc"]) == anchor

            def obs(ts):
                return src.get(ts) if ts >= start + (60 if rain else 0) else None

            def verify_value(key, expected):
                val = row[sensor + "_" + key]
                assert (expected is None and val in ("", None)) or (
                    expected is not None
                    and val not in ("", None)
                    and abs(Decimal(str(val)) - expected) < Decimal("0.000001")
                ), (utc(t), key, sensor, expected, val)

            value = obs(anchor)
            verify_value(unit, value)
            assert (
                row[sensor + "_observed_utc"] in ("", None)
                if value is None
                else parse(row[sensor + "_observed_utc"]) == anchor
            )
            verify_value("age_min", None if value is None else t - anchor)
            assert t - anchor >= lag * 60
            if value is not None:
                details[f"{sensor}_{lag}h_lag_available"] += 1
            for span in [3, 6] if rain else [1, 6]:
                if rain:
                    obs_values = [obs(anchor - 60 * i) for i in range(span)]
                    calc = None if None in obs_values else sum(obs_values)
                    verify_value(f"{span}h_mm", calc)
                    if calc is not None and anchor - span * 60 < start:
                        details["cross_split_rain_aggregates"] += 1
                else:
                    old = obs(anchor - 60 * span)
                    calc = value - old if value is not None and old is not None else None
                    verify_value(f"delta_{span}h_{unit}", calc)
                    if calc is not None and any(
                        obs(time) is None for time in range(anchor - span * 60, anchor + 1, 15)
                    ):
                        details[f"{sensor}_{span}h_gapped_deltas"] += 1
            if rain and value is not None and anchor - 60 < start:
                details["cross_split_hourly"] += 1
    assert events == {(t, h) for t in checks for h in (1, 4)}, (len(events), len(checks))
    assert not details["cross_split_hourly"] and not details["cross_split_rain_aggregates"]
    return dict(records=len(events), details=dict(details))


def audit(raw, study, dest):
    from hydroshield.evaluation.hackberry_signals import (
        align,
        development,
        origins,
        CUTOFF,
        SPLIT,
        START,
        INPUTS,
        read_series,
    )

    if not __debug__:
        raise RuntimeError("Verification requires enabled assertions")
    sources = load_sources(raw)
    parsed = {name: read_series(raw / path, field) for name, (path, field) in INPUTS.items()}
    checks = check_origins(raw / "target", 2024)
    fitted = {
        minute(q.at): minute(start)
        for part, start in zip(development(raw / "target"), (START, SPLIT), strict=True)
        for q in origins(part, CUTOFF)
    }
    assert fitted == checks
    records = (align(utc(t), parsed, lag, utc(start)) for t, start in checks.items() for lag in [1, 4])
    dev = verify(records, sources, checks)
    f = dest / "aligned.csv"
    test = {parse(r["time"]): Decimal(r["value"]) for piece in study.glob("2025-Q*.csv") for r in rows(piece)}
    for r in rows(f):
        assert test[parse(r["check_utc"])] == Decimal(r["fnu"])
    summary = verify(rows(f), sources, check_origins(study, 2025))
    return {
        "status": "pass",
        "development": dev,
        "test": summary,
        "aligned_sha256": digest(f),
        "raw_2024_2025": {k: len(v) for k, v in sources.items()},
    }

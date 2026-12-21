"""Replay a fixed persistence rule over one regularly scheduled sensor."""

from collections import Counter, deque
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from math import isfinite
import re

from . import replay_worker

Slot = tuple[str, float | None]


@dataclass
class Episode:
    first_exceedance: datetime
    qualified_at: datetime
    last_qualified_at: datetime
    qualifying_windows: int = 1


@dataclass
class SensorReplay:
    stamps: list[datetime]
    slots: list[Slot]
    required_readings: int
    windows: Counter[str]
    episodes: list[Episode]

    def summary(self) -> dict:
        slot_counts = Counter(status for status, _ in self.slots)
        return {
            "scheduled_slots": len(self.stamps),
            "slot_counts": dict(slot_counts),
            "usable_slot_fraction": slot_counts["usable"] / len(self.stamps),
            "required_readings": self.required_readings,
            "window_counts": dict(self.windows),
            "candidate_episode_count": len(self.episodes),
            "candidate_episodes": [asdict(episode) for episode in self.episodes],
        }


def collapse_slot(records: list[Slot]) -> Slot:
    if not records:
        return "missing_timestamp", None
    variants = set(records)
    if len(variants) != 1:
        return "conflicting_timestamp", None
    ((quality, value),) = variants
    if value is None:
        return "blank_turbidity", None
    if quality != "usable":
        return "quality_held", None
    return "usable", value


def review_windows(
    sensor: SensorReplay, *, duration: timedelta, step: timedelta, threshold: float
) -> dict:
    """Summarize fixed historical windows using the adjudicated sensor grid."""
    if step <= timedelta(0) or duration < step or duration % step:
        raise ValueError("window must span a positive whole number of sensor slots")
    slots_per_window = duration // step
    if len(sensor.stamps) != len(sensor.slots) or any(
        right - left != step for left, right in zip(sensor.stamps, sensor.stamps[1:])
    ):
        raise ValueError("review windows require the original regularly scheduled grid")

    complete_length = len(sensor.stamps) // slots_per_window * slots_per_window
    windows = []
    for offset in range(0, complete_length, slots_per_window):
        stop = offset + slots_per_window
        start = sensor.stamps[offset]
        checked_at = start + duration
        readings = [
            (stamp, value)
            for stamp, (_, value) in zip(
                sensor.stamps[offset:stop], sensor.slots[offset:stop], strict=True
            )
            if value is not None
        ]
        status = (
            "complete" if len(readings) == slots_per_window
            else "partial" if readings
            else "unavailable"
        )
        latest = None
        if readings:
            timestamp, value = readings[-1]
            latest = {
                "observed_at": timestamp,
                "value": value,
                "age_seconds": int((checked_at - timestamp).total_seconds()),
                "distance_from_threshold": value - threshold,
            }
        windows.append({
            "start": start,
            "check_at": checked_at,
            "status": status,
            "usable_slots": len(readings),
            "latest_reading": latest,
            "first_to_last_change": (
                readings[-1][1] - readings[0][1]
                if status == "complete" and slots_per_window >= 2
                else None
            ),
        })
    return {
        "duration_minutes": duration / timedelta(minutes=1),
        "slots_per_window": slots_per_window,
        "trailing_slots_outside_full_windows": len(sensor.stamps) - complete_length,
        "window_counts": dict(Counter(window["status"] for window in windows)),
        "windows": windows,
    }


def replay_sensor(
    readings: dict[datetime, list[Slot]],
    *,
    start: datetime,
    end: datetime,
    step: timedelta,
    required_readings: int,
    threshold: float,
    inclusive: bool,
) -> SensorReplay:
    if step <= timedelta(0) or end <= start or (end - start) % step or not isfinite(threshold):
        raise ValueError("replay requires a finite threshold and a positive whole-slot schedule")
    stamps = [start + index * step for index in range((end - start) // step)]
    if not 1 <= required_readings <= len(stamps):
        raise ValueError(
            "replay schedule cannot supply the required persistence window"
        )
    if readings.keys() - set(stamps):
        raise ValueError(
            "readings must fall on the registered grid within the replay schedule"
        )
    slots = [collapse_slot(readings.get(stamp, [])) for stamp in stamps]
    if replay_worker.enabled(len(slots) >= 16_384):
        flags = bytes(0 if value is None else 2 if value > threshold or (inclusive and value == threshold)
                      else 1 for _, value in slots)
        codes = replay_worker.windows(flags, required_readings)
        names = ("incomplete", "complete_no_exceedance", "qualifying", "complete_partial_exceedance")
        counts = Counter({names[code]: count for code, count in Counter(codes).items()})
        runs = [
            Episode(stamps[m.start()], stamps[m.start() + required_readings - 1],
                    stamps[m.end() + required_readings - 2], m.end() - m.start())
            for m in re.finditer(b"\x02+", codes)
        ]
        return SensorReplay(stamps, slots, required_readings, counts, runs)
    windows: Counter[str] = Counter()
    episodes: list[Episode] = []
    window: deque[bool | None] = deque(maxlen=required_readings)
    for stamp, (_, value) in zip(stamps, slots, strict=True):
        exceeds = (
            None
            if value is None
            else (value >= threshold if inclusive else value > threshold)
        )
        window.append(exceeds)
        if len(window) < required_readings:
            continue
        if None in window:
            windows["incomplete"] += 1
        elif all(window):
            windows["qualifying"] += 1
            if episodes and stamp - step == episodes[-1].last_qualified_at:
                episodes[-1].last_qualified_at = stamp
                episodes[-1].qualifying_windows += 1
            else:
                episodes.append(
                    Episode(stamp - (required_readings - 1) * step, stamp, stamp)
                )
        elif any(window):
            windows["complete_partial_exceedance"] += 1
        else:
            windows["complete_no_exceedance"] += 1
    return SensorReplay(stamps, slots, required_readings, windows, episodes)

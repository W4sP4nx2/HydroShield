"""Optional, unauthenticated acquisition. Never fetch from the dashboard or replace existing observations."""

from pathlib import Path
from urllib.request import urlopen
import time

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "tmp/municipal-irwin-v1"
ENDPOINT = "https://api.waterdata.usgs.gov/ogcapi/v0/collections/continuous/items"
SITE = "USGS-02146300"


def acquire(folder=ARCHIVE):
    folder.mkdir(parents=True, exist_ok=True)
    for year in (2024, 2025):
        for month in range(1, 13):
            start = f"{year}-{month:02d}"
            path = folder / (start + ".csv")
            if path.exists():
                continue
            following = f"{year + int(month == 12)}-{month % 12 + 1:02d}"
            period = f"{start}-01T00:00:00Z/{following}-01T00:00:00Z"
            query = f"monitoring_location_id={SITE}&parameter_code=00065&datetime={period}&limit=10000&f=csv"
            for retry in range(3):
                try:
                    with urlopen(ENDPOINT + "?" + query, timeout=60) as response:
                        raw = response.read(2_000_001)
                    if (
                        len(raw) > 2_000_000
                        or not raw.startswith(b"x,y,time_series_id,")
                        or raw.count(b"\n") >= 10000
                    ):
                        raise ValueError("Unexpected or truncated monthly extract")
                    break
                except OSError:
                    if retry == 2:
                        raise
                    time.sleep(5 * (retry + 1))
            with path.open("xb") as f:
                f.write(raw)
            print(start, len(raw), flush=True)
            time.sleep(0.75)


if __name__ == "__main__":
    acquire()

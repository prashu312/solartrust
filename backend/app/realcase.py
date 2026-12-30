"""Loader for the packaged, checksummed real case."""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import pandas as pd

from .ingest import ParsedMeter, parse_meter_csv
from .physics import PlantSpec

DATA = Path(__file__).resolve().parents[2] / "data"
METER = "real/pvdaq_2107_meter_2019_2022.csv.gz"
WEATHER = "real/nsrdb_v4_gid141369_2019_2022.csv.gz"
TZ = "America/Los_Angeles"
SPLIT = {"train_start": "2019-01-01", "train_end": "2021-01-01", "val_end": "2021-07-01", "cal_end": "2022-01-01", "test_end": "2023-01-01"}
SPEC = PlantSpec(latitude=38.996306, longitude=-122.134111, dc_kwp=892.8, ac_limit_kw=706.0, tilt=25, azimuth=180,
                 mounting="open_rack", gamma_pdc=-0.0044)


def manifest(data: Path = DATA) -> dict:
    return json.loads((data / "real/manifest.json").read_text(encoding="utf-8"))


def read_checked(rel: str, data: Path = DATA) -> bytes:
    raw = (data / rel).read_bytes()
    want = manifest(data)["files"][f"data/{rel}"]["sha256"]
    if hashlib.sha256(raw).hexdigest() != want:
        raise ValueError(f"Checksum mismatch for data/{rel}. Restore the packaged file or rerun scripts/prepare_data.py.")
    return gzip.decompress(raw)


def load_meter(data: Path = DATA) -> ParsedMeter:
    return parse_meter_csv(read_checked(METER, data), tz=TZ, ac_limit_kw=SPEC.ac_limit_kw, time_convention="start", naive_local=True,
                           default_minutes=15, mapping={"timestamp": "measured_on", "ac_power_kw": "meter_revenue_grade_ac_output_meter_149578"})


def samples_to_intervals(s: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """Instantaneous samples -> interval means: the average of the samples at both ends of each interval."""
    out = (s + s.shift(-1)) / 2
    gap = s.index.to_series().shift(-1) - s.index.to_series() != pd.Timedelta(f"{minutes}min")
    out = out[~gap]
    out["minutes"] = minutes
    return out


def load_weather(data: Path = DATA) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(interval means, raw samples)."""
    import io
    raw = pd.read_csv(io.BytesIO(read_checked(WEATHER, data)), parse_dates=["time_utc"], index_col="time_utc")
    raw = raw.rename(columns={"air_temperature": "temp_air"})
    return samples_to_intervals(raw[["ghi", "dni", "dhi", "clearsky_ghi", "temp_air", "wind_speed"]].astype(float), 30), raw

"""The verified four-source hourly dataset: safe reading, independent re-derivation, acceptance checks."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import zipfile
from pathlib import Path, PurePosixPath

import numpy as np
import pandas as pd

from .config import case_dir

PACKAGE = "verified/SolarTrust-Complete-2019-2022.zip"
PACKAGE_SHA256 = "8bb84a84c6b26efee9d0fb4cb0fbad1557f5e438dcdda99b7e07d87dea342c94"
HOLDOUT = "verified/holdout_2023.csv.gz"
BLIND = "verified/blind_2024_2025.csv.gz"
TZ = "America/Los_Angeles"
NOMINAL_AC_KW = 662.4
MAX_UNPACKED = 300 * 1024 * 1024
OBS = ["actual_ac_kw", "ground_poa_wm2", "ground_temp_c", "ground_wind_ms", "ground_direction_deg", "nasa_ghi_wh_m2", "merra2_temp_c", "merra2_wind_2m_ms"]
NSRDB = {"ghi": "nsrdb_ghi_wm2", "dni": "nsrdb_dni_wm2", "dhi": "nsrdb_dhi_wm2", "clearsky_ghi": "nsrdb_clearsky_ghi_wm2", "air_temperature": "nsrdb_temp_c", "wind_speed": "nsrdb_wind_ms"}

# column -> (unit, group, meaning). Groups: key, target, ground, nasa, nsrdb, quality, target_check
DICTIONARY: dict[str, tuple[str, str, str]] = {
    "hour_start_utc": ("ISO 8601", "key", "Start of the hour, UTC"), "hour_start_local": ("ISO 8601", "key", "Start of the hour with the Pacific UTC offset"), "plant_id": ("", "key", "PVDAQ system number"),
    "ambiguous_local_hour": ("bool", "quality", "The local label occurs twice (autumn clock change)"),
    "actual_ac_kw_count": ("readings", "target_check", "Valid 15-minute meter readings in the hour (4 needed)"), "actual_ac_kw": ("kW", "target", "Mean AC power at the revenue-grade meter"), "actual_energy_kwh": ("kWh", "target", "Energy in the hour: mean kW x 1 h"),
    "ground_poa_wm2_count": ("readings", "quality", "Valid 5-minute irradiance readings (12 needed)"), "ground_poa_wm2": ("W/m2", "ground", "Irradiance measured in the plane of the panels"),
    "ground_temp_c_count": ("readings", "quality", "Valid temperature readings (4 needed)"), "ground_temp_c": ("degC", "ground", "Ambient temperature, converted from degF"),
    "ground_wind_ms_count": ("readings", "quality", "Valid wind readings (4 needed)"), "ground_wind_ms": ("m/s", "ground", "Wind speed, converted from mph"),
    "direction_count": ("readings", "quality", "Valid wind-direction readings"), "ground_direction_deg": ("degrees", "ground", "Circular mean wind direction"),
    "nasa_ghi_wh_m2": ("Wh/m2", "nasa", "NASA POWER all-sky horizontal irradiation in the hour"), "merra2_temp_c": ("degC", "nasa", "MERRA-2 air temperature at 2 m (reanalysis)"), "merra2_wind_2m_ms": ("m/s", "nasa", "MERRA-2 wind speed at 2 m (reanalysis)"),
    "matched": ("bool", "quality", "Every observation group is complete in this hour"), "check_meter_over_662kw": ("bool", "target_check", "Meter above the 662.4 kW nominal inverter total"),
    "check_zero_poa_sunny": ("bool", "quality", "Ground irradiance zero while NASA is above 200"), "check_zero_ac_sunny": ("bool", "target_check", "Meter zero while ground irradiance is above 200 W/m2"), "check_flat_poa": ("bool", "quality", "Ground irradiance constant for the hour above 100 W/m2"),
    "nsrdb_ghi_wm2": ("W/m2", "nsrdb", "NSRDB global horizontal irradiance, hourly from three samples"), "nsrdb_dni_wm2": ("W/m2", "nsrdb", "NSRDB direct normal irradiance"), "nsrdb_dhi_wm2": ("W/m2", "nsrdb", "NSRDB diffuse horizontal irradiance"),
    "nsrdb_clearsky_ghi_wm2": ("W/m2", "nsrdb", "NSRDB cloudless-sky horizontal irradiance"), "nsrdb_temp_c": ("degC", "nsrdb", "Air temperature in the NSRDB file (MERRA-2 based)"), "nsrdb_wind_ms": ("m/s", "nsrdb", "Wind speed in the NSRDB file (MERRA-2 based)"),
    "nsrdb_fill_0min": ("code", "quality", "Provider fill flag of the sample at the hour start (0 = not filled)"), "nsrdb_fill_30min": ("code", "quality", "Fill flag of the sample at 30 minutes"), "nsrdb_fill_60min": ("code", "quality", "Fill flag of the sample at 60 minutes"),
    "nsrdb_flagged": ("bool", "quality", "Any of the three fill flags is not zero"),
}
# Never allowed as a predictor of the same hour's generation.
TARGET_DERIVED = {k for k, v in DICTIONARY.items() if v[1] in ("target", "target_check")}
EXPECTED = {"hours": 35064, "actual_ac_kw": 35007, "ground_poa_wm2": 22143, "ground_temp_c": 34679, "ground_wind_ms": 34699, "nasa_ghi_wh_m2": 35064, "nsrdb_ghi_wm2": 35064,
            "matched": 21934, "strict": 15986, "sunny": 16948, "sunny_matched": 16234, "zero_ac_sunny": 27, "over_nominal": 671}
EXPECTED_YEARS = {2019: (8760, 8758, 8738, 8730, 6932), 2020: (8784, 8782, 4693, 4525, 3174), 2021: (8760, 8710, 4495, 4474, 3140), 2022: (8760, 8757, 4217, 4205, 2740)}


class PackageError(ValueError):
    pass


def package_path() -> Path:
    return case_dir() / PACKAGE


def open_package(path: Path | None = None) -> zipfile.ZipFile:
    """Open the ZIP after checking names and unpacked size. Members are read in memory, never written by their own path."""
    z = zipfile.ZipFile(path or package_path())
    total = 0
    for i in z.infolist():
        p = PurePosixPath(i.filename.replace("\\", "/"))
        if p.is_absolute() or ".." in p.parts or ":" in i.filename:
            raise PackageError(f"Unsafe path in the ZIP: {i.filename}")
        total += i.file_size
    if total > MAX_UNPACKED:
        raise PackageError("The ZIP unpacks to more than the allowed size.")
    return z


def verify_package(path: Path | None = None) -> dict:
    """Check every file against SHA256SUMS inside the package, and the package itself against the pinned checksum."""
    path = path or package_path()
    whole = hashlib.sha256(path.read_bytes()).hexdigest()
    with open_package(path) as z:
        files = {}
        for line in z.read("SHA256SUMS").decode().splitlines():
            if line.strip():
                want, name = line.split(None, 1)
                name = name.strip().lstrip("*").removeprefix("./")
                files[name] = hashlib.sha256(z.read(name)).hexdigest() == want
    return {"package_sha256": whole, "package_matches_pin": whole == PACKAGE_SHA256, "files": len(files), "files_ok": sum(files.values()), "bad": [k for k, v in files.items() if not v]}


def read_hourly(raw: bytes) -> pd.DataFrame:
    d = pd.read_csv(io.BytesIO(raw))
    if list(d.columns) != list(DICTIONARY):
        raise PackageError("The columns do not match the documented schema: " + ", ".join(sorted(set(d.columns) ^ set(DICTIONARY)))[:300])
    d.index = pd.DatetimeIndex(pd.to_datetime(d.pop("hour_start_utc"), utc=True)).as_unit("ns")
    d.index.name = None
    if not d.index.is_unique or not d.index.is_monotonic_increasing:
        raise PackageError("Timestamps must be unique and in order.")
    for c, (unit, _, _) in DICTIONARY.items():
        if unit == "bool" and c in d:
            d[c] = d[c].astype(bool)
    return d


def load_complete(path: Path | None = None) -> pd.DataFrame:
    with open_package(path) as z:
        return read_hourly(z.read("complete.csv"))


def load_holdout() -> pd.DataFrame | None:
    p = case_dir() / HOLDOUT
    return read_hourly(gzip.decompress(p.read_bytes())) if p.exists() else None


def load_blind() -> pd.DataFrame | None:
    """2024 and 2025, opened only after protocol 2 was committed."""
    p = case_dir() / BLIND
    return read_hourly(gzip.decompress(p.read_bytes())) if p.exists() else None


def nsrdb_hourly(samples: pd.DataFrame, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Half-hour snapshots -> hourly means with weights 1/4, 1/2, 1/4 (trapezoid rule)."""
    v = samples[list(NSRDB)]
    n = ((v + 2 * v.shift(-1) + v.shift(-2)) / 4).reindex(index).rename(columns=NSRDB)
    for j in range(3):
        n[f"nsrdb_fill_{j * 30}min"] = samples.fill_flag.shift(-j).reindex(index).astype(int)
    n["nsrdb_flagged"] = n.filter(like="fill_").ne(0).any(axis=1)
    return n


def build_hourly(meter: pd.Series, poa: pd.Series, env: pd.DataFrame, nasa: pd.DataFrame, nsrdb: pd.DataFrame, start: str, end: str, tz: str = TZ, poa_need: pd.Series | None = None) -> pd.DataFrame:
    """Re-derive the hourly table from raw feeds. meter/poa/env use naive local labels, or UTC labels with a time zone; nasa/nsrdb are UTC indexed. No imputation.

    `poa_need` gives the number of irradiance readings a complete hour must have when the sampling interval changes (default 12, every 5 minutes)."""
    ix = pd.date_range(start, end, inclusive="left", freq="h", tz=tz).tz_convert("UTC")
    out = pd.DataFrame(index=ix)
    loc = ix.tz_convert(tz)
    out["hour_start_local"] = loc.astype(str)
    out["plant_id"] = 2107
    out["ambiguous_local_hour"] = loc.tz_localize(None).duplicated(keep=False)

    def to_utc(d):
        if d.index.tz is not None:
            return d
        d = d.copy()
        d.index = d.index.tz_localize(tz, ambiguous="NaT", nonexistent="NaT").tz_convert("UTC")
        return d[d.index.notna()]

    def avg(name, x, need):
        g = x.resample("h")
        c = g.count().reindex(ix, fill_value=0)
        out[name + "_count"] = c
        out[name] = g.mean().reindex(ix).where(c == need)
    meter, poa, env = to_utc(meter), to_utc(poa), to_utc(env)
    avg("actual_ac_kw", meter, 4)
    out["actual_energy_kwh"] = out.actual_ac_kw * 1.0
    avg("ground_poa_wm2", poa, 12 if poa_need is None else poa_need.reindex(ix, fill_value=12))
    avg("ground_temp_c", (env.iloc[:, 0] - 32) / 1.8, 4)
    avg("ground_wind_ms", env.iloc[:, 1] * 0.44704, 4)
    r = np.radians(env.iloc[:, 2])
    out["direction_count"] = r.resample("h").count().reindex(ix, fill_value=0)
    s, c = (x.resample("h").mean().reindex(ix) for x in (np.sin(r), np.cos(r)))
    out["ground_direction_deg"] = (np.degrees(np.arctan2(s, c)) % 360).where((out.direction_count == 4) & (np.hypot(s, c) > 1e-6))
    n = nasa.reindex(ix)
    out["nasa_ghi_wh_m2"], out["merra2_temp_c"], out["merra2_wind_2m_ms"] = n.ALLSKY_SFC_SW_DWN, n.T2M, n.WS2M
    full = out[["hour_start_local", "plant_id", "ambiguous_local_hour", *[k for k in out if k.endswith("count")], "actual_energy_kwh", *OBS]].notna().all(axis=1)
    out["matched"] = full
    out["check_meter_over_662kw"] = out.actual_ac_kw > NOMINAL_AC_KW
    out["check_zero_poa_sunny"] = (out.ground_poa_wm2 == 0) & (out.nasa_ghi_wh_m2 > 200)
    out["check_zero_ac_sunny"] = (out.actual_ac_kw == 0) & (out.ground_poa_wm2 > 200)
    out["check_flat_poa"] = poa.resample("h").nunique().reindex(ix, fill_value=0).eq(1) & out.ground_poa_wm2.gt(100)
    ns = nsrdb_hourly(nsrdb, ix)
    out = out.join(ns)
    out["matched"] &= ns[list(NSRDB.values())].notna().all(axis=1)
    return out[[c for c in DICTIONARY if c != "hour_start_utc"]]


def nasa_frame(raw: bytes) -> pd.DataFrame:
    j = json.loads(raw)
    if j["header"]["time_standard"] != "UTC" or j["parameters"]["ALLSKY_SFC_SW_DWN"]["units"] != "Wh/m^2":
        raise PackageError("NASA POWER units or time standard are not the documented ones.")
    d = pd.DataFrame(j["properties"]["parameter"]).replace(j["header"]["fill_value"], np.nan)
    d.index = pd.to_datetime(d.index, format="%Y%m%d%H", utc=True)
    return d


def rederive(path: Path | None = None) -> pd.DataFrame:
    """Rebuild 2019-2022 from the raw files inside the package, independently of its merge scripts."""
    with open_package(path) as z:
        def csv(name):
            d = pd.read_csv(io.BytesIO(z.read(name)), index_col=0, parse_dates=True)
            return d.loc["2019":"2022"]
        nasa = pd.concat([nasa_frame(z.read(f"raw/{y}.json")) for y in range(2019, 2024)])
        parts = []
        for y in range(2019, 2023):
            parts.append(pd.concat([pd.read_csv(io.BytesIO(z.read(f"raw/direct{y}_{v}.csv")), index_col=0, parse_dates=True) for v in [*NSRDB, "fill_flag"]], axis=1))
        parts.append(pd.read_csv(io.BytesIO(z.read("check2023.csv")), index_col=0, parse_dates=True))
        ns = pd.concat(parts)
        ns.index = pd.to_datetime(ns.index, utc=True)
        return build_hourly(csv("raw/2107_meter_15m_data.csv").iloc[:, 0], csv("raw/2107_irradiance_data.csv").iloc[:, 0], csv("raw/2107_environment_data.csv"), nasa, ns, "2019-01-01", "2023-01-01")


def strict(d: pd.DataFrame) -> pd.Series:
    return d.matched & ~d.nsrdb_flagged


def acceptance(d: pd.DataFrame, tz: str = TZ) -> dict:
    """Counts calculated from the records themselves."""
    sunny = d.nasa_ghi_wh_m2 > 20
    out = {"hours": len(d), **{c: int(d[c].notna().sum()) for c in ("actual_ac_kw", "ground_poa_wm2", "ground_temp_c", "ground_wind_ms", "nasa_ghi_wh_m2", "nsrdb_ghi_wm2")},
           "matched": int(d.matched.sum()), "strict": int(strict(d).sum()), "sunny": int(sunny.sum()), "sunny_matched": int((sunny & d.matched).sum()),
           "zero_ac_sunny": int(d.check_zero_ac_sunny.sum()), "over_nominal": int(d.check_meter_over_662kw.sum())}
    yr = d.index.tz_convert(tz).year
    out["years"] = {int(y): {"hours": len(g), "meter": int(g.actual_ac_kw.notna().sum()), "poa": int(g.ground_poa_wm2.notna().sum()), "matched": int(g.matched.sum()), "strict": int(strict(g).sum())} for y, g in d.groupby(yr)}
    return out

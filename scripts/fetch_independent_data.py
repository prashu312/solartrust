"""Download the blind period (2107, 2024-2025) and two more public plants. Nothing is analysed here (internet).

Raw files go to .cache/. scripts/build_independent_data.py turns them into hourly tables. Interrupted downloads resume by file.
"""
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
import prepare_data as prep

S3 = "https://oedi-data-lake.s3.amazonaws.com/pvdaq/2023-solar-data-prize/"
NASA = "https://power.larc.nasa.gov/api/temporal/hourly/point?parameters=ALLSKY_SFC_SW_DWN,T2M,WS2M&community=RE&longitude={lon}&latitude={lat}&start={a}&end={b}&format=JSON&time-standard=UTC"
BLIND = [f"2107_OEDI/data/2107_{n}" for n in ("meter_15m_data_2024.csv", "meter_15m_data_2025.csv", "irradiance_data_2024.csv", "irradiance_15m_data_2025.csv", "environment_data_2024.csv", "environment_15m_data_2025.csv")]
PLANTS = ["9068_OEDI/metadata/9068_system_metadata.json", "9068_OEDI/data/9068_meter_pf_data.csv", "9068_OEDI/data/9068_irradiance_data.csv", "9068_OEDI/data/9068_ac_power_data.csv",
          "2105_OEDI/metadata/2105_system_metadata.json", "2105_OEDI/data/2105_meter_data.csv", "2105_OEDI/data/2105_irradiance_data.csv", "2105_OEDI/data/2105_environment_1_data.csv"]


def get(url: str, dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size:
        return True
    for k in range(6):
        try:
            with httpx.Client(transport=httpx.HTTPTransport(retries=8), timeout=90, headers={"User-Agent": "research-script"}) as c, c.stream("GET", url) as r:
                r.raise_for_status()
                tmp = dest.with_suffix(".part")
                with tmp.open("wb") as f:
                    for b in r.iter_bytes(1 << 20):
                        f.write(b)
            tmp.replace(dest)
            print(f"{dest.name}: {dest.stat().st_size:,} bytes", flush=True)
            return True
        except httpx.HTTPError as e:
            print(f"{dest.name}: attempt {k + 1} failed ({type(e).__name__})", flush=True)
            time.sleep(3 * (k + 1))
    print(f"{dest.name}: GIVEN UP", flush=True)
    return False


def main() -> int:
    b, p = ROOT / ".cache/blind", ROOT / ".cache/plants"
    for d in (b, p):
        d.mkdir(parents=True, exist_ok=True)
    for f in BLIND:
        get(S3 + f, b / Path(f).name)
    for y in (2024, 2025):
        get(NASA.format(lon=-122.134111, lat=38.996306, a=f"{y}0101", b=f"{y}1231"), b / f"nasa_{y}.json")
    get(NASA.format(lon=-122.134111, lat=38.996306, a="20260101", b="20260102"), b / "nasa_2026.json")
    with ProcessPoolExecutor(1) as ex:
        for year, var, t, _, px in ex.map(prep.nsrdb_part, [(y, v) for y in (2024, 2025) for v in prep.VARS]):
            print(f"NSRDB {year} {var}: {len(t):,} samples, pixel {px}", flush=True)
    for f in PLANTS:
        get(S3 + f, p / Path(f).name)
    for y in range(2018, 2024):
        get(NASA.format(lon=-104.5512, lat=40.3864, a=f"{y}0101", b=f"{y}1231"), p / f"nasa_9068_{y}.json")
    print("done", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

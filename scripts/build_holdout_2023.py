"""Build data/verified/holdout_2023.csv.gz: Jan-Oct 2023, a period not inspected before the models were frozen.

Meter and ground sensors come from the raw files already inside the verified package. NASA POWER is fetched for 2023 and the
NSRDB pixel is read from the public archive (needs the prep requirements). Same hourly rules as the verified dataset.
"""
import io
import json
import sys
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
import prepare_data as prep  # noqa: E402
from app import hourly  # noqa: E402

NASA = ("https://power.larc.nasa.gov/api/temporal/hourly/point?parameters=ALLSKY_SFC_SW_DWN,T2M,WS2M&community=RE&longitude=-122.134111&latitude=38.996306"
        "&start=20230101&end=20231115&format=JSON&time-standard=UTC")


def main():
    cache = ROOT / ".cache/nasa2023.json"
    if not cache.exists():
        with urllib.request.urlopen(NASA, timeout=60) as r:
            cache.write_bytes(r.read())
    jobs = [(2023, v) for v in prep.VARS]
    if all((ROOT / f".cache/nsrdb_2023_{v}.json").exists() for v in prep.VARS):
        got = [prep.nsrdb_part(j) for j in jobs]
    else:
        with ProcessPoolExecutor(4) as ex:
            got = list(ex.map(prep.nsrdb_part, jobs))
    ns = pd.DataFrame({v: x for _, v, _, x, _ in got}, index=pd.to_datetime(got[0][2], utc=True))
    with hourly.open_package() as z:
        def csv(n):
            return pd.read_csv(io.BytesIO(z.read(f"raw/2107_{n}_data.csv")), index_col=0, parse_dates=True).loc["2023-01-01":"2023-10-31"]
        d = hourly.build_hourly(csv("meter_15m").iloc[:, 0], csv("irradiance").iloc[:, 0], csv("environment"), hourly.nasa_frame(cache.read_bytes()), ns, "2023-01-01", "2023-11-01")
    d.index.name = "hour_start_utc"
    out = ROOT / "data" / hourly.HOLDOUT
    d.index = d.index.astype(str)
    prep.write_gz(out, d.to_csv(float_format="%.6f"))
    chk = hourly.load_holdout()
    (out.parent / "holdout_2023.json").write_text(json.dumps({"sha256": prep.sha(out), "nasa_url": NASA, "nsrdb_url": "s3://" + prep.NSRDB.format(year=2023), "nsrdb_gid": prep.GID,
                                                              "meter_ground": "raw files inside the verified package", "acceptance": hourly.acceptance(chk)}, indent=1))
    print(hourly.acceptance(chk))


if __name__ == "__main__":
    main()

"""Does the PVDAQ meter label mark interval start or end? Compares clear-day fit at label shifts (offline)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.physics import PlantSpec, expected_from_weather

w = pd.read_csv(ROOT / "data/real/nsrdb_v4_gid141369_2019_2022.csv.gz", parse_dates=["time_utc"], index_col="time_utc")["2019":"2020"]
m = pd.read_csv(ROOT / "data/real/pvdaq_2107_meter_2019_2022.csv.gz", header=0, names=["t", "kw"], parse_dates=["t"]).set_index("t").kw["2019":"2020"]
m.index = m.index.tz_localize("America/Los_Angeles", ambiguous="NaT", nonexistent="NaT")
m = m[m.index.notna()].tz_convert("UTC")
fine = w.resample("5min").interpolate()
spec = PlantSpec(latitude=38.996306, longitude=-122.134111, dc_kwp=892.8, ac_limit_kw=706, tilt=25, azimuth=180, mounting="open_rack")
ac = expected_from_weather(fine.rename(columns={"air_temperature": "temp_air"}), spec, 5, midpoint=False)["ac_kw"]
kt = (w.ghi / w.clearsky_ghi)[w.clearsky_ghi > 100]
day = kt.groupby(kt.index.tz_convert("America/Los_Angeles").date).min()
clear = set(day[day > 0.97].index)
print("clear days:", len(clear))
for shift, name in ((0, "interval start"), (7.5, "interval centre"), (15, "interval end")):
    p = ac.shift(freq=f"{int(shift * 60)}s").resample("15min").mean()
    j = pd.concat([p.rename("p"), m.rename("m")], axis=1).dropna()
    j = j[[d in clear for d in j.index.tz_convert("America/Los_Angeles").date]]
    j = j[(j.p > 30) & (j.p < 600)]
    print(f"{name:16s} rmse {np.sqrt(((j.p * j.m.sum() / j.p.sum() - j.m) ** 2).mean()):6.1f} kW  corr {j.corr().iloc[0, 1]:.4f}")

"""Deterministic SYNTHETIC fixture and sample CSVs. Nothing here is a real observation."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pvlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.physics import PlantSpec, expected_from_weather

rng = np.random.default_rng(7)
TZ = "Asia/Kolkata"
spec = PlantSpec(latitude=12.97, longitude=77.59, dc_kwp=100, ac_limit_kw=80, tilt=13, azimuth=180, mounting="roof_tilted")
ix = pd.date_range("2024-01-08", periods=14 * 96, freq="15min", tz=TZ).tz_convert("UTC")
mid = ix + pd.Timedelta("450s")
cs = pvlib.location.Location(12.97, 77.59, altitude=920).get_clearsky(mid, model="haurwitz")["ghi"].to_numpy()
day = np.arange(len(ix)) // 96
cloud = np.array([.95, .9, .97, .45, .8, .96, .93, .9, .95, .92, .6, .94, .96, .9])[day]
noise = pd.Series(rng.normal(0, 1, len(ix))).rolling(6, min_periods=1).mean().to_numpy() * .12
ghi = np.clip(cs * np.clip(cloud + noise * (1.2 - cloud) * 3, .1, 1), 0, None).round(1)
hour = (ix.tz_convert(TZ).hour + ix.tz_convert(TZ).minute / 60).to_numpy()
w = pd.DataFrame({"ghi": ghi, "temp_air": (22 + 6 * np.sin((hour - 9) / 24 * 2 * np.pi)).round(1), "wind_speed": 2.0}, index=ix)
kw = expected_from_weather(w, spec, 15)["ac_kw"].to_numpy() * .97 * (1 + rng.normal(0, .02, len(ix)))
kw[(day == 8) & (hour >= 10) & (hour < 15)] *= .6              # built-in low period
kw = np.clip(kw, 0, 80).round(2)
keep = ~((day == 5) & (hour >= 11) & (hour < 12.5))            # built-in telemetry gap
off = [t.isoformat() for t in ix.tz_convert(TZ)]
d = ROOT / "data/synthetic"
d.mkdir(parents=True, exist_ok=True)


def save(path, df):
    path.write_text(df.to_csv(index=False, lineterminator="\n"), encoding="utf-8", newline="\n")


save(d / "weather.csv", pd.DataFrame({"timestamp": off, "ghi": w.ghi, "temp_air": w.temp_air, "wind_speed": w.wind_speed}))
m = pd.DataFrame({"timestamp": off, "interval_minutes": 15, "ac_power_kw": kw})[keep]
save(d / "meter.csv", m)
s = ROOT / "data/samples"
s.mkdir(parents=True, exist_ok=True)
three = m[pd.to_datetime(m.timestamp).dt.strftime("%Y-%m-%d").between("2024-01-15", "2024-01-17")]
save(s / "valid_power.csv", three)
save(s / "valid_energy.csv", three.assign(ac_energy_kwh=(three.ac_power_kw / 4).round(4)).drop(columns="ac_power_kw"))
reg = three.assign(cumulative_kwh=(12000 + (three.ac_power_kw / 4).cumsum()).round(3)).drop(columns="ac_power_kw")
reg.iloc[150:, 2] = (reg.iloc[150:, 2] - reg.iloc[150, 2]).round(3)
save(s / "cumulative_register_with_reset.csv", reg)
save(s / "invalid_mixed_units.csv", three.head(8).assign(ac_energy_kwh=1.0))
bad = three.iloc[40:52].astype({"ac_power_kw": str}).reset_index(drop=True)
bad.loc[1, "timestamp"] = "2024-01-15T10:15:00"
bad.loc[2, "ac_power_kw"] = "abc"
bad.loc[3, "ac_power_kw"] = ""
bad.loc[5, "timestamp"], bad.loc[5, "ac_power_kw"] = bad.loc[4, "timestamp"], "1.0"
bad.loc[7, "timestamp"] = "2024-01-15T11:47:00+05:30"
bad.loc[8, "ac_power_kw"] = "950"
save(s / "invalid_rows.csv", bad)
print("synthetic fixture and samples written")

"""Turn the downloaded files into hourly tables: the blind period of plant 2107 and the second plant, 9068.

Prints conventions and coverage only. It never fits or scores a model.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]
import prepare_data as prep
from app import hourly

RAW, PLANT = ROOT / ".cache/blind", ROOT / ".cache/plants"


def csv(p):
    d = pd.read_csv(p, index_col=0, parse_dates=True)
    d = d[~d.index.duplicated()]
    return d.tz_localize("UTC") if d.index.name.startswith("utc") else d


def local(d, tz=hourly.TZ):
    d = d.copy()
    d.index = d.index.tz_localize(tz, ambiguous="NaT", nonexistent="NaT").tz_convert("UTC")
    return d[d.index.notna()]


def overlap(old, new, every):
    """Mean absolute difference and matching share of the same labels in two files."""
    a, b = (x[x.index.minute % every == 0] for x in (old, new))
    j = pd.concat([a, b], axis=1, join="inner").dropna()
    j = j[j.iloc[:, 0].abs() > 1e-6]
    e = (j.iloc[:, 0] - j.iloc[:, 1]).abs()
    return {"labels": len(j), "equal_pct": round(float((e < 1e-3 * j.iloc[:, 0].abs().clip(lower=1)).mean() * 100), 2) if len(j) else 0.0, "mean_difference": round(float(e.mean()), 4) if len(j) else None}


def blind() -> dict:
    m4, m5 = local(csv(RAW / "2107_meter_15m_data_2024.csv")), pd.read_csv(RAW / "2107_meter_15m_data_2025.csv", index_col=0, parse_dates=True)
    m5 = m5[~m5.index.duplicated()]
    asked = {"plant time": local(m5), "UTC": m5.tz_localize("UTC")}
    chk = {k: overlap(m4.iloc[:, 0], v.iloc[:, 0], 15) for k, v in asked.items()}
    label = max(chk, key=lambda k: chk[k]["equal_pct"])
    if chk[label]["equal_pct"] < 95:
        raise SystemExit(f"The meter files do not agree under either convention: {chk}")
    p4, p5 = local(csv(RAW / "2107_irradiance_data_2024.csv")), csv(RAW / "2107_irradiance_15m_data_2025.csv")
    e4, e5 = local(csv(RAW / "2107_environment_data_2024.csv")), csv(RAW / "2107_environment_15m_data_2025.csv")
    note = {"meter_label_2025": label, "meter_overlap": chk, "irradiance_overlap": overlap(p4.iloc[:, 0], p5.iloc[:, 0], 5), **{f"{n}_overlap": overlap(e4.iloc[:, i], e5.iloc[:, i], 15) for i, n in enumerate(("temperature", "wind"))},
            "raw_ranges": {"temperature_2024": [float(e4.iloc[:, 0].min()), float(e4.iloc[:, 0].max())], "temperature_2025": [float(e5.iloc[:, 0].min()), float(e5.iloc[:, 0].max())]}}
    join = lambda a, b: pd.concat([a, b[b.index > a.index.max()].set_axis(a.columns, axis=1)]).sort_index()
    meter, poa, env = join(m4, asked[label]), join(p4, p5), join(e4, e5)
    nasa = pd.concat([hourly.nasa_frame((RAW / f"nasa_{y}.json").read_bytes()) for y in (2024, 2025, 2026)])
    got = {y: {v: prep.nsrdb_part((y, v)) for v in prep.VARS} for y in (2024, 2025)}
    ns = pd.concat([pd.DataFrame({v: x[3] for v, x in g.items()}, index=pd.to_datetime(next(iter(g.values()))[2], utc=True)) for g in got.values()])
    day = poa.index.tz_convert(hourly.TZ).strftime("%Y-%m-%d")
    fine = pd.Series(poa.index.minute % 15 != 0, index=day).groupby(level=0).any()
    # NSRDB 2026 is not published, so the last eight hours of 31 December 2025 cannot be built; the period ends one day earlier
    ix = pd.date_range("2024-01-01", "2025-12-31", freq="h", tz=hourly.TZ, inclusive="left")
    need = pd.Series(np.where(pd.Series(ix.strftime("%Y-%m-%d")).map(lambda k: bool(fine.get(k, True))), 12, 4), ix.tz_convert("UTC"))
    d = hourly.build_hourly(meter.iloc[:, 0], poa.iloc[:, 0], env, nasa, ns, "2024-01-01", "2025-12-31", poa_need=need)
    d.index.name = "hour_start_utc"
    note["irradiance_every_15_min_from"] = min((k for k, v in fine.items() if not v), default=None)
    note["days_by_sampling"] = {"5 min": int(fine.sum()), "15 min": int((~fine).sum())}
    d.index = d.index.astype(str)
    out = ROOT / "data" / hourly.BLIND
    prep.write_gz(out, d.to_csv(float_format="%.6f"))
    chkd = hourly.load_blind()
    a = hourly.acceptance(chkd)
    note |= {"sha256": prep.sha(out), "pixel": list(next(iter(got[2024].values()))[4]), "acceptance": a, "files": {p.name: prep.sha(p) for p in sorted(RAW.iterdir()) if p.suffix in (".csv", ".json")}, "protocol": "docs/RESEARCH_PROTOCOL.md, version 2"}
    (out.parent / "blind_2024_2025.json").write_text(json.dumps(note, indent=1), encoding="utf-8")
    return {k: v for k, v in note.items() if k != "files"}


def plant_9068() -> dict:
    """Meter, plane irradiance and eight inverter modules (5 minutes) with NASA POWER, as hourly means. A complete hour needs all 12 readings."""
    import pvlib
    p = pd.read_csv(PLANT / "9068_ac_power_data.csv", index_col=0, parse_dates=True)
    g = pd.read_csv(PLANT / "9068_irradiance_data.csv", index_col=0, parse_dates=True)
    mod = [c for c in p if c.startswith("inverter_module")]
    meter = next(c for c in p if c.startswith("meter_ac_power_(kw)"))
    poa = [c for c in g if "poa_irradiance_(w/m2)" in c]
    x = pd.concat([p[[meter, *mod]], g[poa]], axis=1)
    x = x[~x.index.duplicated()].loc["2018-01-01":"2023-10-31"]
    # Which clock do the labels use? The sensor's own daily centre of light must fall at solar noon. No power data is used.
    alive = max(poa, key=lambda k: x[k].loc["2019-05-01":"2019-08-31"].clip(lower=0).sum())      # one of the two sensors is dead in 2019
    day = x[alive].loc["2019-05-01":"2019-08-31"].clip(lower=0)
    h = day.index.hour + day.index.minute / 60
    centre = float((day * h).sum() / day.sum())
    loc = pvlib.location.Location(40.3864, -104.5512)
    noon = {k: float(np.mean([t.hour + t.minute / 60 for t in loc.get_sun_rise_set_transit(pd.date_range("2019-05-01", "2019-08-31", tz=tz))["transit"]])) for k, tz in {"America/Denver (daylight saving)": "America/Denver", "UTC-7 all year": "Etc/GMT+7", "UTC": "UTC"}.items()}
    label = min(noon, key=lambda k: abs(noon[k] - centre))
    tz = {"America/Denver (daylight saving)": "America/Denver", "UTC-7 all year": "Etc/GMT+7", "UTC": "UTC"}[label]
    x.index = x.index.tz_localize(tz, ambiguous="NaT", nonexistent="NaT").tz_convert("UTC")
    x = x[x.index.notna()]
    r = x.resample("h")
    d = r.mean().where(r.count() == 12)
    d.columns = ["meter_kw", *[f"module_{c.split('_')[2]}_kw" for c in mod], *[f"poa_{i + 1}_wm2" for i in range(len(poa))]]
    n = pd.concat([hourly.nasa_frame((PLANT / f"nasa_9068_{y}.json").read_bytes()) for y in range(2018, 2024)]).reindex(d.index)
    d["nasa_ghi_wh_m2"], d["temp_c"], d["wind_ms"] = n.ALLSKY_SFC_SW_DWN, n.T2M, n.WS2M
    d.index.name = "hour_start_utc"
    out = ROOT / "data/verified/plant_9068.csv.gz"
    e = d.copy()
    e.index = e.index.astype(str)
    prep.write_gz(out, e.to_csv(float_format="%.4f"))
    note = {"system_id": 9068, "name": "SR_CO", "location": "Kersey, Colorado", "latitude": 40.3864, "longitude": -104.5512, "elevation_m": 1407, "timezone": "America/Denver", "dc_kwp": 4737.6, "ac_capacity_kw": 3820.0, "module": "CdTe, 117.5 W, 40,320 modules", "gamma_pdc": -0.0028, "mount": "single-axis tracker, axis north-south, horizontal",
            "sensor_health": {k: {str(y): float(v) for y, v in d.between_time("17:00", "21:00")[k].groupby(d.between_time("17:00", "21:00").index.year).median().items()} for k in ("poa_1_wm2", "poa_2_wm2", "meter_kw")}, "sensor_note": "Median around midday. A light sensor at zero while the meter runs normally has failed; the irradiance columns are therefore not used as inputs.",
            "clock_check": {"sensor": alive, "centre_of_light_label_hour": round(centre, 2), "solar_noon_by_convention": {k: round(v, 2) for k, v in noon.items()}, "chosen": label}, "hours": len(d), "meter_hours": int(d.meter_kw.notna().sum()), "poa_hours": int(d.poa_1_wm2.notna().sum()), "highest_meter_kw": float(d.meter_kw.max()), "sha256": prep.sha(out),
            "source": "PVDAQ 2023 Solar Data Prize, system 9068, CC BY 4.0", "files": {q.name: prep.sha(q) for q in sorted(PLANT.glob("*9068*"))}}
    (out.parent / "plant_9068.json").write_text(json.dumps(note, indent=1), encoding="utf-8")
    return {k: v for k, v in note.items() if k != "files"}


def check_2105() -> dict:
    """Is plant 2105 usable? Its meter must follow its own light sensor."""
    m = pd.read_csv(PLANT / "2105_meter_data.csv", index_col=0, parse_dates=True).iloc[:, 0]
    g = pd.read_csv(PLANT / "2105_irradiance_data.csv", index_col=0, parse_dates=True).iloc[:, 0]
    j = pd.concat([m, g], axis=1, join="inner").dropna()
    return {"rows": len(j), "correlation_of_meter_with_its_own_irradiance": round(float(j.corr().iloc[0, 1]), 3), "meter_max_kw": float(j.iloc[:, 0].max()), "meter_median_at_night_kw": float(j.iloc[:, 0][j.iloc[:, 1] <= 0].median()), "published_dc_kw": 110}


if __name__ == "__main__":
    what = sys.argv[1:] or ["blind", "9068", "2105"]
    for k in what:
        print(json.dumps({"blind": blind, "9068": plant_9068, "2105": check_2105}[k](), indent=1))

"""Dashboard, time series, source comparison, authenticity inspector and data-quality calendar."""
from __future__ import annotations

import gzip
import io
from functools import lru_cache

import numpy as np
import pandas as pd

from . import hourly, zoo
from .pipelines import SOURCES, geometry, plane_of_array, power
from .service import Problem
from .workspace import Workspace

NUM = {"ground_poa_wm2", "nasa_ghi_wh_m2", "nsrdb_ghi_wm2"}


def clean(x):
    """JSON-safe values: NaN becomes null."""
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return None if not np.isfinite(x) else round(float(x), 6)
    return x


def comparable(y: pd.Series, e: pd.Series, mask: pd.Series | None = None) -> pd.Series:
    """The one rule for comparing energy: only hours in which both the meter and the estimate exist."""
    ok = y.notna() & e.notna()
    return ok if mask is None else ok & mask


def gap(y: pd.Series, e: pd.Series, mask: pd.Series | None = None, hours: float = 1.0) -> dict:
    """Net gap and interval shortfall are different things: the net gap lets good hours cancel bad ones, the interval shortfall does not."""
    ok = comparable(y, e, mask)
    a, b = y[ok], e[ok]
    m, x = float(a.sum()) * hours, float(b.sum()) * hours
    return {"expected_kwh": x, "measured_kwh": m, "hours": int(ok.sum()), "gap_kwh": x - m, "gap_pct": (x - m) / x * 100 if x > 1 else None, "interval_shortfall_kwh": float((b - a).clip(lower=0).sum()) * hours}


def total_ratio(w: Workspace, col: str, days: int) -> list[float] | None:
    """5% and 95% quantiles of measured / expected over windows of similar length in the calibration period. Errors on neighbouring days do not average out freely."""
    key = ("ratio", col)
    if key not in w.memo:
        f = zoo.period(w.f, w.c.split["calibration"], w.tz)
        f = f[comparable(f.actual_ac_kw, f[col]) & ~f.down]
        g = f.groupby(pd.DatetimeIndex(f.index.tz_convert(w.tz).tz_localize(None)).normalize())[["actual_ac_kw", col]].sum()
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="D"))
        out = {}
        for n in (1, 3, 7, 14, 30, 60):
            s = g.rolling(n, min_periods=int(np.ceil(.8 * n))).sum()
            r = (s.actual_ac_kw / s[col].where(s[col] > 50)).dropna()
            if len(r) >= 30:
                out[n] = [float(r.quantile(.05)), float(r.quantile(.95))]
        w.memo[key] = out
    t = w.memo[key]
    fit = [n for n in t if n <= max(days, 1)]
    return t[max(fit)] if fit else None


def daylight_coverage(d: pd.DataFrame, col: str) -> dict:
    lit = d.elevation > 0
    y, e = d.actual_ac_kw[lit], d[col][lit]
    n = int(lit.sum())
    return {"daylight_hours": n, "missing_meter_hours": int(y.isna().sum()), "missing_estimate_hours": int(e.isna().sum()), "comparable_daylight_hours": int((y.notna() & e.notna()).sum()), "coverage_pct": float((y.notna() & e.notna()).mean() * 100) if n else None}


def representative_year(w: Workspace, est: dict) -> dict:
    """Annual energy for financial projections: the satellite model's average full year, scaled by measured / expected in the selection. Not hours x 8,766."""
    if "year_kwh" not in w.memo:
        yr = w.f.index.tz_convert(w.tz).year
        g = w.f.pred_nsrdb.groupby(yr)
        w.memo["year_kwh"] = {int(k): float(v) for k, v in g.sum()[g.count() >= 8700].items()}
    years = w.memo["year_kwh"]
    e = est["hybrid_nsrdb"]
    if not years or e["expected_kwh"] <= 0 or e["hours"] < 24:
        return {"kwh": None, "basis": "There are too few comparable hours in these dates to project a year.", "reliability": "insufficient"}
    k = e["measured_kwh"] / e["expected_kwh"]
    rel = "good" if e["hours"] >= 7000 else "limited" if e["hours"] >= 2000 else "weak"
    return {"kwh": float(np.mean(list(years.values()))) * k, "weather_years": sorted(years), "measured_to_expected": k, "reliability": rel, "basis": f"Average weather-based estimate of {min(years)} to {max(years)}, times the measured share of the expectation in the chosen dates ({k:.3f}, from {e['hours']:,} comparable hours)."
            + ("" if rel == "good" else " The dates cover only part of a year, so losses or gains that belong to other seasons are not included.")}


def energy_block(w: Workspace, d: pd.DataFrame) -> dict:
    """Totals per estimate on hours where the meter and that estimate both exist, and on hours shared by all."""
    y, out = d.actual_ac_kw, {}
    allok = y.notna() & d[[f"pred_{s}" for s in SOURCES]].notna().all(axis=1)
    days = d.index.tz_convert(w.tz).normalize().nunique()
    for s in SOURCES:
        for kind, col in (("physics", f"physics_{s}"), ("hybrid", f"pred_{s}")):
            x = gap(y, d[col])
            q = total_ratio(w, col, days)
            x["gap_range_kwh"] = [x["expected_kwh"] * r - x["measured_kwh"] for r in q] if q else None
            out[f"{kind}_{s}"] = x | {"common_expected_kwh": float(d[col][allok].sum()), **daylight_coverage(d, col)}
    return {"estimates": out, "common_hours": int(allok.sum()), "common_measured_kwh": float(y[allok].sum())}


def dashboard(w: Workspace, start: str | None, end: str | None) -> dict:
    d = w.window(start, end)
    y = d.actual_ac_kw
    lit = d.elevation > 0
    e = float(y.sum())
    kwp, lim = w.site.dc_kwp, w.site.ac_limit_kw
    pr = {}
    for s in SOURCES:
        ok = y.notna() & d[f"poa_{s}"].notna()
        g = float(d[f"poa_{s}"][ok].sum()) / 1000
        pr[s] = float(y[ok].sum()) / (kwp * g) if g > 0.1 else None
    days = pd.Index(d.index.tz_convert(w.tz).strftime("%Y-%m-%d"))
    g = d.groupby(days)
    daily = pd.DataFrame({"measured_kwh": g.actual_ac_kw.sum(min_count=1), **{f"{s}_kwh": g[f"pred_{s}"].sum(min_count=1) for s in SOURCES}, **{f"{s}_hours": g[f"pred_{s}"].count() for s in SOURCES}, "sun_kwh_m2": g.poa_nsrdb.sum() / 1000, "meter_hours": g.actual_ac_kw.count()})
    # A day's estimate is shown only when it covers every daylight hour, so partial sensor days do not look like low days
    litday = lit.groupby(days).sum()
    for s in SOURCES:
        okd = (d[f"pred_{s}"].notna() & lit).groupby(days).sum()
        daily.loc[okd < litday, f"{s}_kwh"] = np.nan
        ok = comparable(y, d[f"pred_{s}"])                       # the same hours on both sides
        daily[f"{s}_paired_expected_kwh"] = d[f"pred_{s}"].where(ok).groupby(days).sum(min_count=1)
        daily[f"{s}_paired_measured_kwh"] = y.where(ok).groupby(days).sum(min_count=1)
        daily[f"{s}_paired_hours"] = ok.groupby(days).sum()
    daily["meter_complete"] = (y.notna() & lit).groupby(days).sum() >= litday
    daily["missing_meter_daylight_hours"] = (y.isna() & lit).groupby(days).sum()
    return clean({"plant": w.name, "timezone": w.tz, "start": str(days[0]), "end": str(days[-1]), "hours": len(d), "capacity": {"dc_kwp": kwp, "ac_limit_kw": lim}, "measured_kwh": e, "meter_hours": int(y.notna().sum()),
                  "specific_yield_kwh_per_kwp": e / kwp, "capacity_factor_pct": e / (lim * max(int(y.notna().sum()), 1)) * 100, "performance_ratio": pr, **energy_block(w, d),
                  "quality": {"daylight_hours": int(lit.sum()), "meter_pct": float(y[lit].notna().mean() * 100), "ground_pct": float(d.ground_poa_wm2[lit].notna().mean() * 100), "satellite_pct": float(d.nsrdb_ghi_wm2[lit].notna().mean() * 100), "flagged_pct": float(d.nsrdb_flagged[lit].mean() * 100)},
                  "daily": {"day": list(daily.index), **{c: daily[c].tolist() for c in daily}}})


SERIES = {"actual_ac_kw": "Measured AC power", "ground_poa_wm2": "Ground irradiance (panel plane)", "poa_nasa": "NASA irradiance (panel plane)", "poa_nsrdb": "NSRDB irradiance (panel plane)", "ground_temp_c": "Air temperature, ground", "merra2_temp_c": "Air temperature, NASA",
          "nsrdb_temp_c": "Air temperature, NSRDB", "ground_wind_ms": "Wind, ground", "merra2_wind_2m_ms": "Wind, NASA", "nsrdb_wind_ms": "Wind, NSRDB", "nasa_ghi_wh_m2": "NASA horizontal", "nsrdb_ghi_wm2": "NSRDB horizontal"}


def series(w: Workspace, start: str | None, end: str | None, cols: list[str] | None = None, limit: int = 3000) -> dict:
    d = w.window(start, end)
    allowed = {*SERIES, *[f"{a}_{s}" for a in ("pred", "physics", "lo0.9", "hi0.9") for s in SOURCES], "elevation"}
    cols = cols or ["actual_ac_kw", "pred_ground", "pred_nasa", "pred_nsrdb", "poa_nsrdb"]
    bad = [c for c in cols if c not in allowed]
    if bad:
        raise Problem(422, "bad_column", f"Unknown series: {', '.join(bad)}")
    x, step = d[cols], 1
    if len(x) > limit:                                       # downsample to daily means for long windows
        x = x.groupby(pd.DatetimeIndex(x.index.tz_convert(w.tz)).normalize()).mean()
        step = 24
    return clean({"timezone": w.tz, "step_hours": step, "time": [int(t) * 1000 for t in pd.DatetimeIndex(x.index).tz_convert("UTC").as_unit("s").asi8], "series": {c: [None if pd.isna(v) else round(float(v), 3) for v in x[c]] for c in cols}, "names": {c: SERIES.get(c, c) for c in cols}})


def compare(w: Workspace, start, end) -> dict:
    """Source comparison in the panel plane and against the meter, on paired daylight hours of the chosen dates."""
    d = w.window(start, end)
    d = d[zoo.paired(d)]
    if len(d) < 3:
        raise Problem(409, "no_pairs", "These dates have fewer than three hours in which every source is complete.")
    y = d.actual_ac_kw
    return clean({"hours": len(d), "sources": {s: {"poa_bias": float((d[f"poa_{s}"] - d.ground_poa_wm2).mean()), "poa_mae": float((d[f"poa_{s}"] - d.ground_poa_wm2).abs().mean()), "poa_correlation": float(d[f"poa_{s}"].corr(d.ground_poa_wm2)), "poa_mean": float(d[f"poa_{s}"].mean()),
                                               "physics": zoo.metrics(y, d[f"physics_{s}"], w.site.ac_limit_kw), "hybrid": zoo.metrics(y, d[f"pred_{s}"], w.site.ac_limit_kw)} for s in SOURCES}})


@lru_cache(maxsize=1)
def _raw() -> dict:
    with hourly.open_package() as z:
        def csv(n):
            x = pd.read_csv(io.BytesIO(z.read(f"raw/2107_{n}_data.csv")), index_col=0, parse_dates=True)
            return x.loc["2019-01-01":"2023-10-31"]
        rep = pd.read_csv(io.BytesIO(gzip.decompress(z.read("repo.csv.gz"))), index_col=0)
        rep.index = pd.to_datetime(rep.index, utc=True)
        extra = pd.read_csv(io.BytesIO(z.read("check2023.csv")), index_col=0)
        extra.index = pd.to_datetime(extra.index, utc=True)
        return {"meter": csv("meter_15m"), "poa": csv("irradiance"), "env": csv("environment"), "nsrdb": pd.concat([rep, extra]), "nasa": pd.concat([hourly.nasa_frame(z.read(f"raw/{y}.json")) for y in range(2019, 2024)])}


URLS = {"meter": "https://oedi-data-lake.s3.amazonaws.com/pvdaq/2023-solar-data-prize/2107_OEDI/data/2107_meter_15m_data.csv", "poa": "https://oedi-data-lake.s3.amazonaws.com/pvdaq/2023-solar-data-prize/2107_OEDI/data/2107_irradiance_data.csv",
        "env": "https://oedi-data-lake.s3.amazonaws.com/pvdaq/2023-solar-data-prize/2107_OEDI/data/2107_environment_data.csv", "nasa": "https://power.larc.nasa.gov/docs/services/api/", "nsrdb": "https://registry.opendata.aws/nrel-pds-nsrdb/"}


def inspect(w: Workspace, at: str) -> dict:
    """One hour, from original provider samples to the final estimates."""
    try:
        t = pd.Timestamp(at)
        t = (t.tz_localize(w.tz, ambiguous=True, nonexistent="shift_forward") if t.tz is None else t).tz_convert("UTC").floor("h")
    except (ValueError, TypeError) as e:
        raise Problem(422, "bad_time", "Use a time such as 2019-06-15T12:00.") from e
    if t not in w.f.index:
        raise Problem(404, "no_data", "That hour is outside this plant's hourly record.")
    r = w.f.loc[t]
    loc = t.tz_convert(w.tz).tz_localize(None)
    raw, pkg = _raw(), next(d for d in w.datasets if pd.Timestamp(d["first"]) <= t <= pd.Timestamp(d["last"]))
    amb = bool(r.ambiguous_local_hour)

    def rows(x, unit):
        if amb:
            return []
        q = x.loc[loc:loc + pd.Timedelta("59min")]
        return [{"label": str(i), **{k.rsplit("_o_", 1)[0].replace("meter_revenue_grade_ac_output_meter_149578", "ac_output"): (None if pd.isna(v) else float(v)) for k, v in v.items()}, "unit": unit} for i, v in q.iterrows()]
    nas, ns = raw["nasa"], raw["nsrdb"]
    samples = [{"label": str(i), **{k: float(v) for k, v in ns.loc[i].items()}} for i in pd.date_range(t, periods=3, freq="30min") if i in ns.index]
    steps, out = {}, {}
    one = pd.DatetimeIndex([t])
    geo = geometry(w.site, one).iloc[0]
    for s in SOURCES:
        a = {"ground": None, "nasa": (np.array([r.nasa_ghi_wh_m2], float),), "nsrdb": tuple(np.array([r[f"nsrdb_{k}_wm2"]], float) for k in ("ghi", "dni", "dhi"))}[s]
        comp = plane_of_array(w.site, one, *a).iloc[0].to_dict() if a else {"poa": r.ground_poa_wm2}
        tc, wc = {"ground": ("ground_temp_c", "ground_wind_ms"), "nasa": ("merra2_temp_c", "merra2_wind_2m_ms"), "nsrdb": ("nsrdb_temp_c", "nsrdb_wind_ms")}[s]
        p = power(w.site, [comp["poa"]], [r[tc]], [r[wc]]).iloc[0]
        steps[s] = {**comp, "temp_c": r[tc], "wind_ms": r[wc], "cell_temp_c": p.cell_temp, "dc_before_losses_kw": p.dc_raw_kw, "dc_kw": p.dc_kw, "physics_kw": p.ac_kw, "correction_kw": r[f"pred_{s}"] - p.ac_kw, "hybrid_kw": r[f"pred_{s}"], "lo90": r[f"lo0.9_{s}"], "hi90": r[f"hi0.9_{s}"]}
    for k in hourly.DICTIONARY:
        if k in w.f and k != "hour_start_local":
            out[k] = r[k]
    return clean({"hour_start_utc": t.isoformat(), "hour_start_local": t.tz_convert(w.tz).isoformat(), "timezone": w.tz, "role": next((k for k, (a, b) in zoo.SPLIT.items() if pd.Timestamp(a, tz=w.tz) <= t < pd.Timestamp(b, tz=w.tz)), None), "values": out,
                  "originals": {"meter": rows(raw["meter"], "kW"), "ground_irradiance": rows(raw["poa"], "W/m2"), "ground_weather": rows(raw["env"], "degF, mph, degrees"),
                                "nasa": {k: float(v) for k, v in nas.loc[t].items()} if t in nas.index and nas.loc[t].notna().all() else None, "nsrdb_samples": samples},
                  "sun": {"elevation": geo.elevation, "azimuth": geo.sun_azimuth}, "steps": steps, "assumptions": {"dc_kwp": w.site.dc_kwp, "gamma_pdc": w.site.gamma_pdc, "loss_pct": w.site.total_loss() * 100, "ac_limit_kw": w.site.ac_limit_kw, "tilt": w.site.tilt, "azimuth": w.site.azimuth},
                  "dataset": {"id": pkg["id"], "name": pkg["name"], "sha256": pkg["sha256"]}, "models": {s: {"version": w.records[s]["version"], "sha256": w.records[s]["sha256"], "name": w.records[s]["name"]} for s in w.records}, "urls": URLS,
                  "transformations": ["Meter: mean of four 15-minute kW readings; energy = mean kW x 1 h", "Ground irradiance: mean of twelve 5-minute readings, already in the panel plane", "Temperature: (degF - 32) / 1.8; wind: mph x 0.44704", "NASA: Wh/m2 over one hour = mean W/m2, then split into direct and diffuse and turned to the panel plane",
                                      "NSRDB: 0.25 x value(t) + 0.50 x value(t+30 min) + 0.25 x value(t+60 min), then turned to the panel plane"]})


def quality(w: Workspace) -> dict:
    """Coverage by month and the review flags, calculated from the records."""
    f = w.f
    lit = f.elevation > 0
    m = pd.Index(f.index.tz_convert(w.tz).strftime("%Y-%m"))
    cal = [{"month": k, "daylight_hours": int(lit[g.index].sum()), **{n: float(g[c][lit[g.index]].notna().mean() * 100) for n, c in (("meter", "actual_ac_kw"), ("ground", "ground_poa_wm2"), ("nasa", "nasa_ghi_wh_m2"), ("nsrdb", "nsrdb_ghi_wm2"))}, "flagged": float(g.nsrdb_flagged[lit[g.index]].mean() * 100)} for k, g in f.groupby(m)]
    prim = f[f.index < pd.Timestamp("2023-01-01", tz=w.tz)]
    a = hourly.acceptance(prim[[c for c in hourly.DICTIONARY if c in prim]], w.tz)
    return clean({"months": cal, "acceptance": a, "expected": hourly.EXPECTED, "matches_expected": all(a.get(k) == v for k, v in hourly.EXPECTED.items()), "duplicates": int(f.index.duplicated().sum()),
                  "ranges": {c: [float(f[c].min()), float(f[c].max())] for c in ("actual_ac_kw", "ground_poa_wm2", "ground_temp_c", "ground_wind_ms", "nasa_ghi_wh_m2", "nsrdb_ghi_wm2")}, "flat_sensor_hours": int(f.check_flat_poa.sum()), "zero_sensor_sunny_hours": int(f.check_zero_poa_sunny.sum())})


def heatmap(w: Workspace) -> dict:
    """Day-by-hour grid for the production heatmap (bytes, 255 = missing)."""
    import base64
    f = w.f
    loc = f.index.tz_convert(w.tz)
    days, col = pd.factorize(loc.strftime("%Y-%m-%d"), sort=True)[1], loc.hour.to_numpy()
    row = pd.factorize(loc.strftime("%Y-%m-%d"), sort=True)[0]

    def grid(v, top):
        g = np.full((len(days), 24), 255, np.uint8)
        ok = np.isfinite(v)
        g[row[ok], col[ok]] = np.clip(np.round(v[ok] / top * 250), 0, 250)
        return base64.b64encode(g.tobytes()).decode()
    lab = [x for x in w.spec.get("labels") or [] if x["start"] in days]
    return {"timezone": w.tz, "days": list(days), "slots": 24, "minutes": 60, "ac_limit_kw": w.site.ac_limit_kw, "sunlight_top": 1100, "labels": lab,
            "grid": {"measured": grid(f.actual_ac_kw.to_numpy(float), w.site.ac_limit_kw), "physics": grid(f.pred_nsrdb.to_numpy(float), w.site.ac_limit_kw), "sunlight": grid(f.poa_nsrdb.to_numpy(float), 1100.0)}}

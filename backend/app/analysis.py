"""Assessment pipeline: aligned feeds -> physics -> learned model -> events -> totals."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import events as ev
from . import ml
from .ingest import align
from .physics import PlantSpec, energy_summary, expected_from_weather

LOW_LIGHT_FRACTION = 0.05
STEP_COLUMNS = ["zenith", "elevation", "sun_azimuth", "aoi", "poa_direct", "poa_diffuse", "poa_global", "poa_effective", "cell_temp",
                "dc_before_loss_kw", "dc_kw", "clipped"]


def build_frame(meter: pd.DataFrame, weather: pd.DataFrame, spec: PlantSpec, start: pd.Timestamp, end: pd.Timestamp) -> tuple[pd.DataFrame, int]:
    f, minutes = align(meter, weather, start, end)
    for c in ("dni", "dhi", "temp_air", "wind_speed"):
        if c not in f:
            f[c] = np.nan
    p = expected_from_weather(f, spec, minutes)
    f[STEP_COLUMNS] = p[STEP_COLUMNS]
    f["physics_kw"] = p.ac_kw
    if not f.dni.notna().any():                     # keep model features complete when only GHI exists
        f["dni"], f["dhi"] = 0.0, f.ghi
    f["lit"] = f.elevation > 0
    f["comparable"] = f.measured_kw.notna() & f.physics_kw.notna()
    f["alertable"] = f.comparable & (f.physics_kw >= LOW_LIGHT_FRACTION * spec.ac_limit_kw)
    f["status"] = np.select(
        [f.meter_status == "missing", f.meter_status == "partial", f.meter_status == "implausible", f.physics_kw.isna(), ~f.lit, ~f.alertable],
        ["missing_meter", "partial_meter", "implausible_reading", "missing_weather", "night", "low_light"], "valid")
    return f, minutes


def add_predictions(f: pd.DataFrame, fitted: dict | None, tz: str, limit: float) -> pd.DataFrame:
    f = f.copy()
    for c in ("ml_kw", "ml_lo", "ml_hi", "physics_lo", "physics_hi"):
        f[c] = np.nan
    if fitted:
        f["ml_kw"] = ml.predict(fitted["model"], f, tz, limit)
        ok = f.physics_kw.notna() & f.lit
        g = f[ok]
        f.loc[ok, "ml_lo"], f.loc[ok, "ml_hi"] = ml.apply_band(g, g.ml_kw.to_numpy(), fitted["band_ml"], limit)
        f.loc[ok, "physics_lo"], f.loc[ok, "physics_hi"] = ml.apply_band(g, g.physics_kw.to_numpy(), fitted["band_physics"], limit)
    return f


def summarise(f: pd.DataFrame, minutes: int, tz: str, fitted: dict | None, limit: float, min_run: int, fixed_pct: float) -> dict:
    h = minutes / 60
    c = f[f.comparable]
    days = len(set(c.index[c.lit].tz_convert(tz).date)) if len(c) else 0
    measured = float(c.measured_kw.sum() * h)
    models = {}
    for name, col, table in (("physics", "physics_kw", "window_physics"), ("ml", "ml_kw", "window_ml")):
        if name == "ml" and not fitted:
            continue
        s = energy_summary(float(c[col].sum() * h), measured, None)
        s["expected_range_kwh"] = ml.total_range(s["expected_kwh"], days, fitted[table]) if fitted else None
        models[name] = s
    masks = ev.rule_masks(f, fixed_pct)
    primary = "ml_band" if "ml_band" in masks else "fixed_pct"
    by_rule = {k: [ev.describe(f, s, minutes, limit, k, tz) for s in ev.group_events(f, m, min_run)] for k, m in masks.items()}
    lit = f[f.lit]
    counts = lit.status.value_counts().to_dict()
    return {
        "interval_minutes": minutes, "days": days, "models": models, "primary_model": "ml" if fitted else "physics", "primary_rule": primary,
        "events": sorted(by_rule[primary], key=lambda e: -e["gap_kwh"]),
        "rule_counts": {k: {"events": len(v), "flagged_intervals": sum(e["intervals"] for e in v), "gap_kwh": sum(e["gap_kwh"] for e in v)}
                        for k, v in by_rule.items()},
        "sensor_gaps": ev.sensor_gaps(f, minutes),
        "quality": {"daylight_intervals": len(lit), "comparable_daylight": int(lit.comparable.sum()),
                    "coverage_pct": float(lit.comparable.mean() * 100) if len(lit) else 0.0, "alertable": int(f.alertable.sum()),
                    "status_counts": {k: int(v) for k, v in counts.items()},
                    "night_intervals": int((~f.lit).sum()), "measured_daytime_zero": int((f.alertable & (f.measured_kw <= 0)).sum()),
                    "near_ac_limit_pct": ev.clipping_share(f, limit)},
    }


def inject(meter: pd.DataFrame, changes: list[dict]) -> tuple[pd.DataFrame, list[dict]]:
    """Apply recorded changes to a COPY of a meter series. Returns the copy and a log with row counts."""
    m = meter.copy(deep=True)
    log = []
    for ch in changes:
        s, e = pd.Timestamp(ch["start"]), pd.Timestamp(ch["end"])
        sel = (m.index >= s) & (m.index < e)
        before = float((m.kw[sel] * m.minutes[sel] / 60).sum())
        if ch["kind"] == "reduction":
            m.loc[sel, "kw"] *= 1 - ch["percent"] / 100
        elif ch["kind"] == "outage":
            m.loc[sel, "kw"] = 0.0
        elif ch["kind"] == "missing":
            m = m[~sel]
            sel = (m.index >= s) & (m.index < e)
        else:
            raise ValueError(f"Unknown change: {ch['kind']}")
        after = float((m.kw[sel] * m.minutes[sel] / 60).sum())
        log.append({**ch, "rows_changed": int(((meter.index >= s) & (meter.index < e)).sum()), "energy_before_kwh": before, "energy_after_kwh": after})
    return m, log

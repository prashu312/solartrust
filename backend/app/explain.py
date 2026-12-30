"""Explanations for whichever model is active, partial dependence and counterfactuals."""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from . import hourly, zoo
from .adapter import ModelAdapter
from .service import Problem
from .workspace import Workspace

LABELS = {"poa": "Irradiance on panels", "ghi": "Horizontal irradiance", "dni": "Direct irradiance", "dhi": "Diffuse irradiance", "kt": "Clearness of the atmosphere", "kc": "Share of cloudless sunlight", "temp": "Air temperature", "wind": "Wind speed", "physics": "Physics estimate"}
PLAIN = {"elevation": "Sun height", "sun_azimuth": "Sun direction", "doy_sin": "Season (winter-summer)", "doy_cos": "Season (spring-autumn)", "hour_sin": "Time of day (a)", "hour_cos": "Time of day (b)", "ideal": "Sunlight at 25 °C cells", "heat": "Heat", "losses": "Fixed losses", "inverter": "Inverter and AC limit"}


def label(c: str) -> str:
    return PLAIN.get(c) or LABELS.get(c.rsplit("_", 1)[0], c)


def adapter(w: Workspace, source: str) -> ModelAdapter:
    m = w.models.get(source)
    if m is None:
        raise Problem(409, "no_model", "No model is active for this source. Activate one on the Research laboratory page.")
    if "background" not in w.memo:
        d = w.c.part("train", True)
        w.memo["background"] = d.iloc[np.linspace(0, len(d) - 1, 400).astype(int)]
    return ModelAdapter(m, w.site, w.memo["background"])


def _what(a: ModelAdapter) -> str:
    return "Contributions to the correction added to the physics estimate" if a.m.name.startswith("hybrid_") else "Contributions to predicted power"


def drivers(w: Workspace, source: str, f: pd.DataFrame, n: int = 6) -> tuple[list[dict], dict]:
    """Largest average contributions over the given hours. A failure here must never lose the forecast, so it becomes a status."""
    try:
        a = adapter(w, source)
        cap = a.capabilities()
        d = f if cap["fast"] else f.iloc[np.linspace(0, len(f) - 1, min(len(f), 24)).astype(int)]
        cols, v, _ = a.explain(d, permutations=8)
        o = np.argsort(-np.abs(v).mean(0))[:n]
        return [{"label": label(cols[i]), "mean_abs_kw": float(np.abs(v[:, i]).mean())} for i in o], {"status": "available", **cap, "hours_used": len(d)}
    except Exception as e:  # the forecast itself is valid; report why it could not be explained
        logging.getLogger("solartrust").exception("explanation failed")
        return [], {"status": "unavailable", "reason": f"This model's forecast is valid, but its explanation could not be calculated ({type(e).__name__})."}


def overview(w: Workspace, source: str, n: int = 1500) -> dict:
    a = adapter(w, source)
    cap = a.capabilities()
    d = w.c.part("test")
    d = d.iloc[np.linspace(0, len(d) - 1, min(n if cap["fast"] else 120, len(d))).astype(int)]
    cols, v, base = a.explain(d, permutations=10)
    order = np.argsort(-np.abs(v).mean(0))
    x = d[cols].to_numpy(float) if set(cols) <= set(d) else v
    rank = pd.DataFrame(x).rank(pct=True).to_numpy()
    pick = np.linspace(0, len(d) - 1, min(300, len(d))).astype(int)
    return {"source": source, "model": w.records[source], "explanation": cap, "rows": len(d), "period": "2022 test year", "base_kw": base, "what": _what(a), "scope": "Average over many hours. This says which inputs matter in general, not why one hour was predicted.",
            "features": [{"name": cols[i], "label": label(cols[i]), "mean_abs_kw": float(np.abs(v[:, i]).mean()), "mean_kw": float(v[:, i].mean()), "points": [[round(float(v[k, i]), 2), round(float(rank[k, i]), 3)] for k in pick]} for i in order]}


def local(w: Workspace, source: str, t: pd.Timestamp) -> dict:
    a = adapter(w, source)
    m = a.m
    if t not in w.f.index:
        raise Problem(404, "no_data", "That hour is outside this plant's record.")
    d = w.f.loc[[t]]
    need = m.cols or [f"physics_{source}"]
    if d[need].isna().any(axis=1).iloc[0]:
        raise Problem(409, "missing_input", f"The {source} inputs are incomplete in this hour, so there is no prediction to explain.")
    cols, v, base = a.explain(d, permutations=64)
    r, hyb = d.iloc[0], m.name.startswith("hybrid_")
    phys = float(r[f"physics_{source}"]) if hyb else 0.0
    total, raw = phys + base + float(v[0].sum()), float(m.raw(d)[0])
    o = np.argsort(-np.abs(v[0])) if a.kind != "physics" else range(len(cols))
    return {"at": t.isoformat(), "source": source, "explanation": a.capabilities(), "physics_kw": phys if hyb else None, "base_kw": base, "contributions": [{"name": cols[i], "label": label(cols[i]), "value": float(r[cols[i]]) if cols[i] in r else None, "kw": float(v[0, i])} for i in o], "sum_kw": total, "additivity_error_kw": total - raw,
            "prediction_kw": float(r[f"pred_{source}"]), "clipped_by_kw": float(r[f"pred_{source}"]) - raw,
            "measured_kw": None if pd.isna(r.actual_ac_kw) else float(r.actual_ac_kw), "lo90": float(r[f"lo0.9_{source}"]), "hi90": float(r[f"hi0.9_{source}"]), "all_sources": {s: None if pd.isna(r[f"pred_{s}"]) else float(r[f"pred_{s}"]) for s in w.models}, "note": "Contributions describe what the model used. They are not proof of physical cause."}


def dependence(w: Workspace, source: str, feature: str, points: int = 25) -> dict:
    a = adapter(w, source)
    m = a.m
    if feature not in m.cols:
        raise Problem(422, "bad_feature", f"Choose one of: {', '.join(m.cols)}" if m.cols else "The physics model has no learned inputs.")
    d = w.c.part("test")
    d = d.iloc[np.linspace(0, len(d) - 1, 600 if a.capabilities()["fast"] else 150).astype(int)].copy()
    grid = np.quantile(d[feature], np.linspace(.02, .98, points))
    out = []
    for g in np.unique(grid):
        d[feature] = g
        out.append([float(g), float(np.mean(m.model.predict(d[m.cols].to_numpy(float))) * m.limit)])
    return {"feature": feature, "label": label(feature), "points": out, "note": "Average learned output when this input alone is changed. Inputs move together in reality, so extreme values can be unrealistic combinations."}


def counterfactual(w: Workspace, source: str, t: pd.Timestamp, irradiance_pct: float, temperature_c: float, wind_pct: float) -> dict:
    """Recompute physics and model for one hour with changed weather."""
    from .pipelines import SOURCES, assemble
    m = adapter(w, source).m
    cols = [c for c in hourly.DICTIONARY if c in w.f]
    d = w.f.loc[[t], cols].copy()
    k = 1 + irradiance_pct / 100
    for c in ("ground_poa_wm2", "nasa_ghi_wh_m2", "nsrdb_ghi_wm2", "nsrdb_dni_wm2", "nsrdb_dhi_wm2"):
        d[c] *= k
    for c in ("ground_temp_c", "merra2_temp_c", "nsrdb_temp_c"):
        d[c] += temperature_c
    for c in ("ground_wind_ms", "merra2_wind_2m_ms", "nsrdb_wind_ms"):
        d[c] *= 1 + wind_pct / 100
    f = zoo.add_features(assemble(w.site, d), w.tz)
    r = w.f.loc[t]
    p = float(m.predict(f)[0])
    return {"before_kw": float(r[f"pred_{source}"]), "after_kw": p, "change_kw": p - float(r[f"pred_{source}"]), "physics_before_kw": float(r[f"physics_{source}"]), "physics_after_kw": float(f[f"physics_{source}"].iloc[0]), "sources": list(SOURCES)}

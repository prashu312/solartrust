"""Read models shared by the API, the assistant and both exports, so that every surface shows the same numbers."""
from __future__ import annotations

import pandas as pd

from . import store
from .config import code_version
from .db import Plant, Run, Scenario, Snapshot
from .physics import energy_summary
from .service import iso, to_spec

MODE_LABEL = {"replay": "Historical replay", "connected": "Connected", "scenario": "Scenario (simulated)"}


def feed(snap: Snapshot) -> dict:
    age = (pd.Timestamp.now("UTC") - pd.Timestamp(snap.observed_end, unit="s", tz="UTC")).total_seconds()
    m = snap.meta
    return {"id": snap.id, "kind": snap.kind, "origin": snap.origin, "source": snap.source, "evidence_type": m.get("kind"), "sha256": snap.sha256,
            "interval_minutes": snap.minutes, "observed_start": iso(snap.observed_start), "observed_end": iso(snap.observed_end), "rows": snap.rows,
            "retrieved_at": snap.retrieved_at, "age_seconds": int(age), "licence": m.get("licence"), "licence_url": m.get("licence_url"),
            "citation": m.get("citation") or m.get("attribution"), "attribution_url": m.get("attribution_url"),
            "time_convention": m.get("time_convention"), "measurement_boundary": m.get("measurement_boundary"),
            "file": m.get("file"), "notes": (m.get("notes") or []) + (m.get("parse_notes") or []),
            "rejected_count": m.get("rejected_count", 0), "rejected": (m.get("rejected") or [])[:50]}


def is_simulated(run: Run) -> bool:
    return run.mode == "scenario" or bool(run.inputs.get("synthetic"))


def finance(run: Run, m: dict) -> dict:
    fin = run.financial
    out = energy_summary(m["expected_kwh"], m["measured_kwh"], fin.get("tariff"))
    rng = m.get("expected_range_kwh")
    out["expected_range_kwh"] = rng
    if rng:
        sf = [max(0.0, x - m["measured_kwh"]) for x in rng]
        out["shortfall_range_kwh"] = sf
        out["exposure_range"] = [x * fin["tariff"] for x in sf] if fin.get("tariff") is not None else None
    else:
        out["shortfall_range_kwh"] = out["exposure_range"] = None
    return out


def run_view(s, run: Run) -> dict:
    inp, plant = run.inputs, s.get(Plant, run.plant_id)
    spec = to_spec(inp["plant"])
    out = {"id": run.id, "plant_id": run.plant_id, "plant_name": inp["plant"]["name"], "plant_slug": plant.slug, "plant_version": inp["plant_version"],
           "timezone": inp["plant"]["timezone"], "mode": run.mode, "mode_label": MODE_LABEL[run.mode], "simulated": is_simulated(run), "synthetic": bool(inp.get("synthetic")),
           "status": run.status, "progress": run.progress, "stage": run.stage, "error": run.error, "baseline": run.baseline,
           "start": inp["start"], "end": inp["end"], "params": inp["params"], "code_version": inp["code_version"], "current_code_version": code_version(),
           "created_at": run.created_at, "finished_at": run.finished_at, "parent_run_id": run.parent_run_id, "scenario_id": run.scenario_id, "model_id": run.model_id,
           "financial": run.financial, "plant": {**inp["plant"], "total_loss_pct": spec.total_loss() * 100, "losses": spec.losses},
           "feeds": {"meter": feed(s.get(Snapshot, inp["meter_snapshot"])), "weather": feed(s.get(Snapshot, inp["weather_snapshot"]))}}
    if run.scenario_id:
        sc = s.get(Scenario, run.scenario_id)
        out["scenario"] = {"id": sc.id, "name": sc.name, "base_run_id": sc.base_run_id, "created_at": sc.created_at}
    if run.status == "succeeded":
        r = run.result
        out["result"] = {**{k: v for k, v in r.items() if k != "models"}, "models": {k: finance(run, m) for k, m in r["models"].items()}}
    return out


def frame(run: Run) -> pd.DataFrame:
    return store.unpack_frame(run.frame_gz)


SERIES = ["measured_kw", "physics_kw", "ml_kw", "ml_lo", "ml_hi", "physics_lo", "physics_hi", "ghi", "clearsky_ghi", "poa_global", "status"]


def timeseries(run: Run) -> dict:
    f = frame(run)
    cols = {c: [None if pd.isna(v) else (v if isinstance(v, str) else round(float(v), 3)) for v in f[c]] for c in SERIES if c in f}
    return {"run_id": run.id, "timezone": run.inputs["plant"]["timezone"], "interval_minutes": run.result["interval_minutes"],
            "time": [int(x) * 1000 for x in f.index.as_unit("s").asi8], "series": cols}

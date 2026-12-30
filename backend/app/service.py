"""Runs, models, scenarios and demo reset."""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import joblib
import pandas as pd
from sqlalchemy import delete, select

from . import analysis, evaluate, ml, store
from .config import code_version, data_dir
from .db import EventRow, Experiment, ModelVersion, Plant, PlantVersion, Run, Scenario, Snapshot, now, session
from .physics import DEFAULT_LOSSES, PlantSpec

log = logging.getLogger("solartrust")
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="runs")
_submit_lock = threading.Lock()
SPEC_KEYS = ("latitude", "longitude", "dc_kwp", "ac_limit_kw", "tilt", "azimuth", "mounting", "gamma_pdc", "inverter_efficiency", "albedo", "losses")
DEFAULT_PARAMS = {"min_run": 3, "fixed_pct": 20.0}


class Problem(Exception):
    def __init__(self, status: int, code: str, message: str, details=None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def to_spec(d: dict) -> PlantSpec:
    k = {x: d[x] for x in SPEC_KEYS if d.get(x) is not None}
    k["losses"] = {**DEFAULT_LOSSES, **(d.get("losses") or {})}
    return PlantSpec(**k)


def digest(o) -> str:
    return hashlib.sha256(json.dumps(o, sort_keys=True, default=str).encode()).hexdigest()


def plant_spec(s, plant: Plant, version: int | None = None) -> dict:
    spec = s.scalar(select(PlantVersion).where(PlantVersion.plant_id == plant.id, PlantVersion.version == (version or plant.version))).spec
    return {k: v for k, v in spec.items() if not k.startswith("grid_factor")}   # a field of earlier versions


def get_or_404(s, cls, key, name):
    o = s.get(cls, key)
    if o is None:
        raise Problem(404, "not_found", f"{name} {key} does not exist.")
    return o


def window_utc(start: str, end: str, tz: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Local dates, both inclusive -> UTC [start, end)."""
    a, b = pd.Timestamp(start), pd.Timestamp(end) + pd.Timedelta("1D")
    return a.tz_localize(tz).tz_convert("UTC"), b.tz_localize(tz).tz_convert("UTC")


def latest(s, plant_id: int, kind: str) -> Snapshot | None:
    return s.scalar(select(Snapshot).where(Snapshot.plant_id == plant_id, Snapshot.kind == kind).order_by(Snapshot.id.desc()))


def submit_run(plant_id: int, start: str, end: str, mode: str = "replay", meter_id: int | None = None, weather_id: int | None = None,
               scenario_id: int | None = None, params: dict | None = None, baseline: bool = False, wait: bool = False) -> tuple[str, bool]:
    """Queue a run. An identical request that is queued, running or finished is returned instead (second value True)."""
    with _submit_lock, session() as s:
        plant = get_or_404(s, Plant, plant_id, "Plant")
        spec = plant_spec(s, plant)
        meter = s.get(Snapshot, meter_id) if meter_id else latest(s, plant_id, "meter")
        weather = s.get(Snapshot, weather_id) if weather_id else latest(s, plant_id, "weather")
        if not meter or not weather or meter.plant_id != plant_id or weather.plant_id != plant_id or meter.kind != "meter" or weather.kind != "weather":
            raise Problem(409, "feed_missing", "Both a meter feed and a weather feed are needed for this plant before an assessment can run.")
        try:
            a, b = window_utc(start, end, spec["timezone"])
        except ValueError as e:
            raise Problem(422, "bad_window", "Start and end must be dates such as 2022-09-08.") from e
        if not a < b or (b - a).days > 366:
            raise Problem(422, "bad_window", "The end date must not be before the start date, and a window can cover at most 366 days.")
        lo = max(meter.observed_start, weather.observed_start, int(a.timestamp()))
        hi = min(meter.observed_end, weather.observed_end, int(b.timestamp()))
        if lo >= hi:
            raise Problem(409, "no_overlap", "The meter feed, the weather feed and the selected dates have no common interval, so no comparison is possible.",
                          {"meter": [iso(meter.observed_start), iso(meter.observed_end)], "weather": [iso(weather.observed_start), iso(weather.observed_end)],
                           "selected": [a.isoformat(), b.isoformat()]})
        inputs = {"plant_version": plant.version, "plant": spec, "synthetic": plant.synthetic, "meter_snapshot": meter.id, "meter_sha256": meter.sha256,
                  "weather_snapshot": weather.id, "weather_sha256": weather.sha256, "start": start, "end": end,
                  "params": {**DEFAULT_PARAMS, **(params or {})}, "code_version": code_version(), "seed": ml.SEED}
        key = digest([plant_id, mode, scenario_id, inputs])
        old = s.scalar(select(Run).where(Run.request_key == key, Run.status != "failed", Run.parent_run_id.is_(None)))
        if old:
            return old.id, True
        run = Run(id=uuid.uuid4().hex[:12], plant_id=plant_id, request_key=key, mode=mode, status="queued", inputs=inputs, baseline=baseline,
                  financial={k: spec.get(k) for k in ("tariff", "currency", "tariff_note")},
                  scenario_id=scenario_id)
        s.add(run)
        s.commit()
        rid = run.id
    if wait:
        execute(rid)
    else:
        _pool.submit(execute, rid)
    return rid, False


def iso(sec: int) -> str:
    return pd.Timestamp(sec, unit="s", tz="UTC").isoformat()


def _stage(s, run: Run, pct: int, text: str):
    run.progress, run.stage = pct, text
    s.commit()


def execute(rid: str) -> None:
    with session() as s:
        run = s.get(Run, rid)
        try:
            run.status = "running"
            _stage(s, run, 5, "Loading feeds")
            _execute(s, run)
            run.status, run.progress, run.stage, run.finished_at = "succeeded", 100, "Done", now()
            s.commit()
        except Exception as e:  # the job boundary: record, never crash the worker
            s.rollback()
            log.exception("run %s failed", rid)
            run = s.get(Run, rid)
            run.status, run.finished_at = "failed", now()
            known = isinstance(e, (Problem, ValueError))
            run.error = {"code": getattr(e, "code", "run_failed"), "message": str(e) if known else "The assessment stopped unexpectedly. Retry it, and check the server log if it fails again."}
            s.commit()


def _execute(s, run: Run) -> None:
    inp, tz = run.inputs, run.inputs["plant"]["timezone"]
    spec = to_spec(inp["plant"])
    a, b = window_utc(inp["start"], inp["end"], tz)
    ms, ws = s.get(Snapshot, inp["meter_snapshot"]), s.get(Snapshot, inp["weather_snapshot"])
    pad = 3600
    meter = store.load_series(s, ms, int(a.timestamp()) - pad, int(b.timestamp()) + pad)
    weather = store.load_series(s, ws, int(a.timestamp()) - pad, int(b.timestamp()) + pad)
    changes = None
    if run.scenario_id:
        meter, changes = analysis.inject(meter, s.get(Scenario, run.scenario_id).changes)
    if meter.empty or weather.empty:
        raise Problem(409, "no_overlap", "No common interval is left in the selected window.")
    _stage(s, run, 25, "Physics estimate")
    f, minutes = analysis.build_frame(meter, weather, spec, a, b)
    _stage(s, run, 45, "Learned model")
    fitted, reason, model = None, None, None
    try:
        model = get_or_train(s, run, ms, ws, spec, tz, a)
        fitted = joblib.load(data_dir() / "models" / model.file)
    except ml.InsufficientData as e:
        reason = str(e)
    f = analysis.add_predictions(f, fitted, tz, spec.ac_limit_kw)
    _stage(s, run, 80, "Review events")
    p = inp["params"]
    r = analysis.summarise(f, minutes, tz, fitted, spec.ac_limit_kw, p["min_run"], p["fixed_pct"])
    r["ml_suppressed_reason"] = reason
    r["scenario_changes"] = changes
    r = json.loads(json.dumps(r, default=lambda x: x.isoformat() if hasattr(x, "isoformat") else float(x)))
    for i, e in enumerate(r["events"], 1):
        e["rank"] = i
        s.add(EventRow(run_id=run.id, rank=i, detail=e))
    run.result, run.frame_gz, run.model_id = r, store.pack_frame(f), model.id if model else None


def get_or_train(s, run: Run, ms: Snapshot, ws: Snapshot, spec: PlantSpec, tz: str, start: pd.Timestamp) -> ModelVersion:
    """Reuse or fit a model that has only seen data from before the assessed window. Scenarios always use the unmodified snapshot."""
    split = run.inputs["plant"].get("split")
    if split:
        if start < pd.Timestamp(split["cal_end"], tz=tz):
            raise ml.InsufficientData(f"The learned model was fitted and calibrated on data up to {split['cal_end']}. "
                                      "Judging that same period would not be an independent test, so only the physics estimate is shown.")
        labels = run.inputs["plant"].get("labels")
    else:
        lo = pd.Timestamp(max(ms.observed_start, ws.observed_start), unit="s", tz="UTC").tz_convert(tz).ceil("D")
        end = start.tz_convert(tz)
        days = (end - lo).days
        if days < ml.MIN_TRAIN_DAYS + ml.MIN_CALIBRATION_DAYS:
            raise ml.InsufficientData(f"The learned model needs {ml.MIN_TRAIN_DAYS} training days and {ml.MIN_CALIBRATION_DAYS} calibration days with both feeds "
                                      f"before the assessed window. This plant has {max(days, 0)}.")
        cal = max(ml.MIN_CALIBRATION_DAYS, days // 3)
        split = {"train_start": str(lo.date()), "train_end": str((end - pd.Timedelta(f"{cal}D")).date()), "cal_end": str(end.date()), "test_end": str(end.date())}
        labels = None
    key = digest([ms.sha256, ws.sha256, {k: getattr(spec, k) for k in SPEC_KEYS}, split, ml.SEED, ml.FEATURES, code_version()])
    old = s.scalar(select(ModelVersion).where(ModelVersion.key == key))
    if old and (data_dir() / "models" / old.file).exists():
        return old
    _stage(s, run, 50, "Training on earlier data")
    meter, weather = store.load_series(s, ms), store.load_series(s, ws)
    x, y = (pd.Timestamp(split[k], tz=tz).tz_convert("UTC") for k in ("train_start", "test_end"))
    f, minutes = analysis.build_frame(meter, weather, spec, x, y)
    fitted = ml.train(f, tz, spec.ac_limit_kw, split)
    ev = None
    if split["test_end"] > split["cal_end"]:
        _stage(s, run, 65, "Testing on untouched data")
        t = analysis.add_predictions(f[f.index >= pd.Timestamp(split["cal_end"], tz=tz)], fitted, tz, spec.ac_limit_kw)
        ev = json.loads(json.dumps(evaluate.evaluate(t, tz, minutes, spec.ac_limit_kw, split, labels), default=str))
    folder = data_dir() / "models"
    folder.mkdir(exist_ok=True)
    name = f"{key[:16]}.joblib"
    joblib.dump(fitted, folder / name, compress=3)
    info = {"split": split, "features": ml.FEATURES, "seed": ml.SEED, "exclusions": fitted["exclusions"], "level": ml.LEVEL,
            "algorithm": "HistGradientBoostingRegressor on (measured - physics)", "target": "measured_kw - physics_kw",
            "window_error": {"physics": fitted["window_physics"], "ml": fitted["window_ml"]}, "code_version": code_version()}
    sha = hashlib.sha256((folder / name).read_bytes()).hexdigest()
    if old:
        old.file, old.sha256 = name, sha
        s.commit()
        return old
    mv = ModelVersion(plant_id=run.plant_id, key=key, file=name, sha256=sha, info=info, evaluation=ev)
    s.add(mv)
    s.commit()
    return mv


def retry(rid: str) -> None:
    with _submit_lock, session() as s:
        run = get_or_404(s, Run, rid, "Run")
        if run.status != "failed":
            raise Problem(409, "not_failed", "Only a failed run can be retried.")
        run.status, run.error, run.progress, run.stage = "queued", None, 0, "Queued"
        s.commit()
    _pool.submit(execute, rid)


def recover_interrupted() -> None:
    with session() as s:
        for r in s.scalars(select(Run).where(Run.status.in_(["queued", "running"]))):
            r.status = "failed"
            r.error = {"code": "interrupted", "message": "The server stopped while this run was in progress. Retry it."}
        for x in s.scalars(select(Experiment).where(Experiment.status.in_(["queued", "running"]))):
            x.status, x.error = "failed", {"message": "The server stopped while this experiment was in progress. Start it again."}
        s.commit()


def with_tariff(rid: str, tariff: float | None) -> str:
    """A sibling run with the same physical results and a new tariff. The original run and its report never change."""
    with session() as s:
        r = done_run(s, rid)
        root = r.parent_run_id or r.id
        base = s.get(Run, root)
        if base.financial.get("tariff") == tariff:
            return root
        for x in s.scalars(select(Run).where(Run.parent_run_id == root)):
            if x.financial.get("tariff") == tariff:
                return x.id
        n = Run(id=uuid.uuid4().hex[:12], plant_id=r.plant_id, request_key=digest([root, tariff]), mode=r.mode, status="succeeded", progress=100,
                stage="Done", inputs=r.inputs, financial={**r.financial, "tariff": tariff, "tariff_note": "Entered by the user for this run"},
                parent_run_id=root, scenario_id=r.scenario_id, model_id=r.model_id, result=r.result, frame_gz=r.frame_gz, finished_at=now())
        s.add(n)
        s.flush()
        for e in r.result["events"]:
            s.add(EventRow(run_id=n.id, rank=e["rank"], detail=e))
        s.commit()
        return n.id


def done_run(s, rid: str) -> Run:
    r = get_or_404(s, Run, rid, "Run")
    if r.status != "succeeded":
        raise Problem(409, "run_not_ready", f"Run {rid} is {r.status}; results are not available.")
    return r


def create_scenario(rid: str, name: str, changes: list[dict]) -> tuple[int, str]:
    with session() as s:
        base = done_run(s, rid)
        if base.scenario_id:
            raise Problem(409, "already_scenario", "Start a scenario from an unmodified run.")
        a, b = window_utc(base.inputs["start"], base.inputs["end"], base.inputs["plant"]["timezone"])
        for c in changes:
            x, y = pd.Timestamp(c["start"]), pd.Timestamp(c["end"])
            if x.tz is None or y.tz is None or not a <= x < y <= b:
                raise Problem(422, "bad_change", "Each change needs a start before its end, with UTC offsets, inside the assessed window.")
        sc = Scenario(plant_id=base.plant_id, base_run_id=base.parent_run_id or base.id, base_snapshot_id=base.inputs["meter_snapshot"], name=name, changes=changes)
        s.add(sc)
        s.commit()
        sid, inp, pid = sc.id, base.inputs, base.plant_id
    new, _ = submit_run(pid, inp["start"], inp["end"], "scenario", inp["meter_snapshot"], inp["weather_snapshot"], sid, inp["params"])
    return sid, new


def reset_demo() -> dict:
    """Delete demo scenarios and every non-baseline demo run. Feeds, models, baselines and non-demo plants are untouched."""
    with _submit_lock, session() as s:
        ids = list(s.scalars(select(Plant.id).where(Plant.demo)))
        if s.scalar(select(Run.id).where(Run.plant_id.in_(ids), Run.status.in_(["queued", "running"]))):
            raise Problem(409, "run_in_progress", "An assessment is still running. Wait for it to finish, then reset.")
        runs = list(s.scalars(select(Run.id).where(Run.plant_id.in_(ids), ~Run.baseline)))
        for i in range(0, len(runs), 500):
            s.execute(delete(EventRow).where(EventRow.run_id.in_(runs[i:i + 500])))
            s.execute(delete(Run).where(Run.id.in_(runs[i:i + 500])))
        n = s.execute(delete(Scenario).where(Scenario.plant_id.in_(ids))).rowcount
        for p in s.scalars(select(Plant).where(Plant.demo)):      # demo plant edits are rolled back to version 1
            s.execute(delete(PlantVersion).where(PlantVersion.plant_id == p.id, PlantVersion.version > 1))
            p.version = 1
        s.commit()
        return {"runs_deleted": len(runs), "scenarios_deleted": n}



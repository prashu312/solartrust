"""Research workspace: whole-record history, repeatable experiments, event labels and dataset export."""
from __future__ import annotations

import base64
import json
import logging
import threading
import uuid

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select

from . import analysis, ml, service, store
from . import events as ev
from .config import code_version, data_dir
from .db import Annotation, Experiment, Plant, Snapshot, now, session
from .evaluate import _healthy_days
from .service import Problem, get_or_404

log = logging.getLogger("solartrust")
RULES = ("fixed_pct", "physics_band", "ml_band")
GROUPS = {"irradiance": ["ghi", "dni", "dhi", "poa_global"], "weather": ["temp_air", "wind_speed"], "sun position": ["elevation", "sun_azimuth"],
          "calendar": ["doy_sin", "doy_cos", "hour_sin", "hour_cos"], "physics estimate": ["physics_kw"]}
LABELS = {"loss_confirmed": "Real loss, cause known or unknown", "planned_outage": "Planned shutdown or curtailment", "meter_problem": "Meter or data problem",
          "weather_or_shade": "Weather, smoke or shade", "normal": "Nothing wrong"}
FALSE_ALARM = {"weather_or_shade", "normal"}
MIN_DAYS = 360
_lock = threading.Lock()
_cache: dict[str, dict] = {}


def wspace(s, plant_id: int, frozen: dict | None = None) -> dict:
    """Whole aligned record of a plant with physics and, where there is enough history, chronological model predictions.

    With `frozen` (an experiment's stored inputs) exactly those snapshots and that plant configuration are used, never the latest ones.
    """
    plant = get_or_404(s, Plant, plant_id, "Plant")
    if frozen:
        spec_d, version = frozen["plant_spec"], frozen["plant_version"]
        ms, ws = s.get(Snapshot, frozen["meter_snapshot"]), s.get(Snapshot, frozen["weather_snapshot"])
        for snap, kind in ((ms, "meter"), (ws, "weather")):
            if snap is None or snap.sha256 != frozen[f"{kind}_sha256"]:
                raise Problem(409, "frozen_input_missing", f"The {kind} data this experiment was designed on is no longer available, so it cannot be run. Create a new experiment.")
        if frozen["code_version"] != code_version():
            raise Problem(409, "code_changed", "The program changed after this experiment was submitted. Create it again to run it with the current version.")
    else:
        spec_d, version = service.plant_spec(s, plant), plant.version
        ms, ws = service.latest(s, plant_id, "meter"), service.latest(s, plant_id, "weather")
    if not ms or not ws:
        raise Problem(409, "feed_missing", "This plant needs both meter readings and weather before its history can be explored.")
    spec, tz = service.to_spec(spec_d), spec_d["timezone"]
    key = service.digest({"plant": plant_id, "plant_version": version, "meter": [ms.id, ms.sha256], "weather": [ws.id, ws.sha256], "timezone": tz, "spec": spec.as_dict(),
                          "split": spec_d.get("split"), "labels": spec_d.get("labels"), "features": ml.FEATURES, "level": ml.LEVEL, "code": code_version()})
    with _lock:
        if key in _cache:
            return _cache[key]
        lo = pd.Timestamp(max(ms.observed_start, ws.observed_start), unit="s", tz="UTC").tz_convert(tz).ceil("D")
        hi = pd.Timestamp(min(ms.observed_end, ws.observed_end), unit="s", tz="UTC").tz_convert(tz)
        if lo >= hi:
            raise Problem(409, "no_overlap", "The meter and weather feeds cover different dates.")
        path = data_dir() / "cache" / f"research_{key[:16]}.joblib"
        if path.exists():
            f, minutes, split, reason = joblib.load(path)
        else:
            f, minutes = analysis.build_frame(store.load_series(s, ms), store.load_series(s, ws), spec, lo.tz_convert("UTC"), hi.tz_convert("UTC"))
            days, split, reason, fitted = (hi - lo).days, spec_d.get("split"), None, None
            if split and "val_end" not in split:     # recorded by an earlier version, which had no validation period
                split = {**split, "val_end": split["train_end"]}
            if not split and days >= MIN_DAYS:
                a, v, b = ml.default_split(days)
                d = [str((lo + pd.DateOffset(days=n)).date()) for n in (0, a, v, b, days)]
                split = dict(zip(("train_start", "train_end", "val_end", "cal_end", "test_end"), d))
            if split:
                try:
                    fitted = ml.train(f, tz, spec.ac_limit_kw, split)
                except ml.InsufficientData as e:
                    split, reason = None, str(e)
            else:
                reason = f"Experiments need at least {MIN_DAYS} days with both feeds, to keep training, calibration and test apart. This plant has {max(days, 0)}."
            f = analysis.add_predictions(f, fitted, tz, spec.ac_limit_kw)
            path.parent.mkdir(exist_ok=True)
            tmp = path.with_suffix(f".{uuid.uuid4().hex[:6]}")
            joblib.dump((f, minutes, split, reason), tmp)
            tmp.replace(path)
            for old in sorted(path.parent.glob("research_*.joblib"), key=lambda x: -x.stat().st_mtime)[6:]:
                old.unlink(missing_ok=True)       # rebuilt on demand
        w = {"key": key, "frame": f, "minutes": minutes, "split": split, "reason": reason, "tz": tz, "limit": spec.ac_limit_kw, "spec": spec,
             "labels": spec_d.get("labels") or [], "meter": ms.id, "weather": ws.id, "plant_spec": spec_d, "plant_version": version}
        while len(_cache) >= 3:
            _cache.pop(next(iter(_cache)))
        _cache[key] = w
        return w


def _bounds(w: dict, a: str, b: str) -> pd.DataFrame:
    s, e = pd.Timestamp(w["split"][a], tz=w["tz"]), pd.Timestamp(w["split"][b], tz=w["tz"])
    return w["frame"][(w["frame"].index >= s) & (w["frame"].index < e)]


def _outside_labels(w: dict, f: pd.DataFrame) -> pd.DataFrame:
    keep = pd.Series(True, index=f.index)
    for x in w["labels"]:
        keep &= ~((f.index >= pd.Timestamp(x["start"], tz=w["tz"])) & (f.index < pd.Timestamp(x["end"], tz=w["tz"]) + pd.DateOffset(days=1)))
    return f[keep]


def history(w: dict) -> dict:
    """Daily totals on common intervals, plus a day-by-time grid as bytes (0-250 scaled, 255 = no value)."""
    f, tz, h = w["frame"], w["tz"], w["minutes"] / 60
    local = f.index.tz_convert(tz)
    c = f.where(f.comparable)
    day = pd.Index(local.strftime("%Y-%m-%d"))
    g = c.groupby(day)
    daily = pd.DataFrame({"measured_kwh": g.measured_kw.sum() * h, "physics_kwh": g.physics_kw.sum() * h, "ml_kwh": g.ml_kw.sum(min_count=1) * h,
                          "sun_kwh_m2": f.groupby(day).ghi.sum() * h / 1000, "coverage_pct": f[f.lit].groupby(day[f.lit.to_numpy()]).comparable.mean() * 100})
    days = list(daily.index)
    slots = 1440 // w["minutes"]
    row = day.map({d: i for i, d in enumerate(days)}).to_numpy()
    col = ((local.hour * 60 + local.minute) // w["minutes"]).to_numpy()

    def grid(col_name, top):
        out = np.full((len(days), slots), 255, np.uint8)
        v = f[col_name].to_numpy(float)
        ok = ~np.isnan(v)
        out[row[ok], col[ok]] = np.clip(np.round(v[ok] / top * 250), 0, 250).astype(np.uint8)
        return base64.b64encode(out.tobytes()).decode()
    sp = w["split"]
    role = ["" if not sp else "train" if d < sp["train_end"] else "validation" if d < sp["val_end"] else "calibration" if d < sp["cal_end"] else "test" for d in days]
    num = lambda s: [None if pd.isna(x) else round(float(x), 2) for x in s]
    return {"timezone": tz, "days": days, "role": role, "split": sp, "ac_limit_kw": w["limit"], "minutes": w["minutes"], "slots": slots,
            "daily": {k: num(daily[k]) for k in daily}, "labels": w["labels"], "model_reason": w["reason"],
            "grid": {"measured": grid("measured_kw", w["limit"]), "physics": grid("physics_kw", w["limit"]), "sunlight": grid("ghi", 1100.0)}, "sunlight_top": 1100}


# ---------------------------------------------------------------- experiments

def _wilson(k: int, n: int) -> list[float]:
    if not n:
        return [0.0, 100.0]
    p, z = k / n, 1.96
    c, r = (p + z * z / (2 * n)) / (1 + z * z / n), z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [float(max(0, c - r) * 100), float(min(1, c + r) * 100)]


def _period(w: dict, period: str) -> pd.DataFrame:
    """explore = validation months, which neither the model nor its ranges were fitted on; confirm = test period."""
    return _bounds(w, "train_end", "val_end") if period == "explore" else _bounds(w, "cal_end", "test_end")


def _rebanded(w: dict, f: pd.DataFrame, level: float) -> pd.DataFrame:
    """Refit both ranges at another coverage level, still from calibration residuals only."""
    if abs(level - ml.LEVEL) < 1e-9:
        return f
    ca = _bounds(w, "val_end", "cal_end")
    keep, _ = ml.training_mask(ca, w["tz"])
    ca, f = ca[keep], f.copy()
    ok = f.physics_kw.notna() & f.lit
    for name in ("ml", "physics"):
        cells = ml.fit_band(ca, ca[f"{name}_kw"].to_numpy(), w["limit"], level)
        lo, hi = ml.apply_band(f[ok], f.loc[ok, f"{name}_kw"].to_numpy(), cells, w["limit"])
        f.loc[ok, f"{name}_lo"], f.loc[ok, f"{name}_hi"] = lo, hi
    return f


def run_rules(w: dict, p: dict, tick) -> dict:
    """Trade-off between alert frequency and detection of injected losses."""
    tz = w["tz"]
    f = _outside_labels(w, _rebanded(w, _period(w, p["period"]), p["level"]))
    lit_days = len(set(f.index[f.lit].tz_convert(tz).date))
    healthy = _healthy_days(f, tz)
    pick = sorted(np.random.default_rng(p["seed"]).choice(len(healthy), min(p["days"], len(healthy)), replace=False)) if healthy else []
    if not pick:
        raise Problem(409, "no_healthy_days", "No complete, normal days were found in this period.")
    masks = ev.rule_masks(f, p["fixed_pct"])
    rows, local = [], f.index.tz_convert(tz)
    dates = local.date
    hits = {(r, n, x): [] for r in p["rules"] for n in p["min_runs"] for x in p["losses"]}
    for j, i in enumerate(pick):
        d = f[dates == healthy[i]]
        hour = d.index.tz_convert(tz).hour
        win = np.asarray((hour >= p["from_hour"]) & (hour < p["to_hour"]))
        t0 = int(np.argmax(win))
        for x in p["losses"]:
            c = d.copy()
            c.loc[win, "measured_kw"] *= 1 - x / 100
            m = ev.rule_masks(c, p["fixed_pct"])
            for r in p["rules"]:
                for n in p["min_runs"]:
                    s = [k for k in ev.group_events(c, m[r], n) if win[k[0]:k[1] + 1].any()]
                    if s:
                        hits[r, n, x].append((max(s[0][2], t0) - t0 + 1) * w["minutes"])
        tick(10 + 70 * (j + 1) / len(pick), "Injecting losses")
    for r in p["rules"]:
        for n in p["min_runs"]:
            alert = set()
            sp = ev.group_events(f, masks[r], n)
            for a, b, _ in sp:
                alert |= set(dates[a:b + 1][((masks[r] == 1) & f.alertable).to_numpy()[a:b + 1]])
            for x in p["losses"]:
                got = hits[r, n, x]
                rows.append({"rule": r, "min_run": n, "loss_pct": x, "events": len(sp), "alert_days_per_100": 100 * len(alert) / max(lit_days, 1),
                             "detected_pct": 100 * len(got) / len(pick), "detected_ci": _wilson(len(got), len(pick)), "median_delay_min": float(np.median(got)) if got else None})
    return {"rows": rows, "days_tested": len(pick), "healthy_days": len(healthy), "daylight_days": lit_days}


def _model(name: str):
    if name == "boosted trees":
        return HistGradientBoostingRegressor(learning_rate=0.06, max_iter=300, max_leaf_nodes=31, min_samples_leaf=60, l2_regularization=1.0, early_stopping=False, random_state=ml.SEED)
    if name == "random forest":
        return RandomForestRegressor(n_estimators=120, min_samples_leaf=8, max_features=0.5, n_jobs=4, random_state=ml.SEED)
    return make_pipeline(StandardScaler(), Ridge(alpha=1.0))


def run_models(w: dict, p: dict, tick) -> dict:
    """Compare algorithms, remove feature groups and shorten the training history."""
    tz, lim = w["tz"], w["limit"]
    tr = _bounds(w, "train_start", "train_end")
    tr = tr[ml.training_mask(tr, tz)[0]]
    te = _outside_labels(w, _period(w, p["period"]))
    te = te[te.comparable & te.lit]
    Xtr, Xte = ml.features(tr, tz).fillna(0), ml.features(te, tz).fillna(0)
    y, phys = te.measured_kw.to_numpy(), te.physics_kw.to_numpy()
    end = pd.Timestamp(w["split"]["train_end"], tz=tz)
    conf = [(a, None, None) for a in p["algorithms"]] + [("boosted trees", g, None) for g in p["remove_groups"]] + [("boosted trees", None, m) for m in p["training_months"]]
    day = pd.factorize(te.index.tz_convert(tz).date)[0]
    n_day = np.bincount(day)
    rng = np.random.default_rng(p["seed"])
    boot = rng.integers(0, len(n_day), (1000, len(n_day)))

    def score(name, detail, pred, n):
        gain = np.bincount(day, np.abs(phys - y) - np.abs(pred - y))
        b = gain[boot].sum(1) / n_day[boot].sum(1)
        return {"model": name, "detail": detail, "training_rows": n, **{k: v for k, v in ml.metrics(y, pred).items() if k != "mean_measured_kw"},
                "gain_vs_physics_kw": float(gain.sum() / n_day.sum()), "gain_ci": [float(np.quantile(b, .025)), float(np.quantile(b, .975))]}
    rows = [score("physics only", "no training", phys, 0)]
    for i, (algo, group, months) in enumerate(conf):
        tick(5 + 90 * i / len(conf), f"Training {i + 1} of {len(conf)}")
        cols = [c for c in ml.FEATURES if not group or c not in GROUPS[group]]
        keep = np.ones(len(tr), bool) if not months else np.asarray(tr.index >= end - pd.DateOffset(months=months))
        if keep.sum() < 500:
            continue
        m = _model(algo).fit(Xtr.loc[keep, cols], (tr.measured_kw - tr.physics_kw)[keep])
        rows.append(score(algo, f"without {group}" if group else f"last {months} months only" if months else "all inputs, full history",
                          np.clip(phys + m.predict(Xte[cols]), 0, lim), int(keep.sum())))
    return {"rows": rows, "test_intervals": len(te), "test_days": len(n_day), "bootstrap": "1,000 resamples of whole days"}


def submit(plant_id: int, kind: str, name: str, params: dict) -> tuple[str, bool]:
    with session() as s:
        w = wspace(s, plant_id)
        if not w["split"]:
            raise Problem(409, "not_enough_history", w["reason"])
        key = service.digest([w["key"], kind, params])
        old = s.scalar(select(Experiment).where(Experiment.request_key == key, Experiment.status != "failed"))
        if old:
            return old.id, True
        e = Experiment(id=uuid.uuid4().hex[:12], plant_id=plant_id, kind=kind, name=name, params=params, status="queued", request_key=key, code_version=code_version(),
                       inputs={"meter_snapshot": w["meter"], "weather_snapshot": w["weather"], "meter_sha256": s.get(Snapshot, w["meter"]).sha256,
                               "weather_sha256": s.get(Snapshot, w["weather"]).sha256, "split": w["split"], "excluded_labels": w["labels"],
                               "plant_spec": w["plant_spec"], "plant_version": w["plant_version"], "features": ml.FEATURES, "code_version": code_version()})
        s.add(e)
        s.commit()
        eid = e.id
    service._pool.submit(execute, eid)
    return eid, False


def execute(eid: str) -> None:
    with session() as s:
        e = s.get(Experiment, eid)
        if e is None:
            return
        last = [0.0]

        def tick(pct, text):
            if pct - last[0] >= 5 or text != e.stage:
                last[0], e.progress, e.stage = pct, int(pct), text
                s.commit()
        try:
            e.status = "running"
            tick(2, "Loading history")
            e.result = json.loads(json.dumps((run_rules if e.kind == "rules" else run_models)(wspace(s, e.plant_id, e.inputs), e.params, tick)))
            e.status, e.progress, e.stage, e.finished_at = "succeeded", 100, "Done", now()
            s.commit()
        except Exception as x:  # job boundary
            s.rollback()
            log.exception("experiment %s failed", eid)
            e = s.get(Experiment, eid)
            if e:
                e.status, e.finished_at = "failed", now()
                e.error = {"message": str(x) if isinstance(x, (Problem, ValueError)) else "The experiment stopped unexpectedly. The details are in the server log."}
                s.commit()


def view(s, e: Experiment) -> dict:
    n = len(s.scalars(select(Experiment.id).where(Experiment.plant_id == e.plant_id, Experiment.status == "succeeded", Experiment.params["period"].as_string() == "confirm",
                                                 Experiment.created_at <= e.created_at)).all())
    return {"id": e.id, "plant_id": e.plant_id, "kind": e.kind, "name": e.name, "params": e.params, "status": e.status, "progress": e.progress, "stage": e.stage, "error": e.error,
            "inputs": e.inputs, "code_version": e.code_version, "created_at": e.created_at, "finished_at": e.finished_at, "result": e.result,
            "confirm_looks": n if e.params["period"] == "confirm" else None}


def table(e: Experiment) -> bytes:
    d = pd.DataFrame(e.result["rows"])
    for c in ("detected_ci", "gain_ci"):
        if c in d:
            d[[c + "_low", c + "_high"]] = pd.DataFrame(d.pop(c).tolist())
    d.insert(0, "period", e.params["period"])
    d.insert(0, "experiment_id", e.id)
    return d.to_csv(index=False, float_format="%.6g", lineterminator="\r\n").encode("utf-8-sig")


# --------------------------------------------------------------- event labels

def event_log(s, plant_id: int) -> dict:
    w = wspace(s, plant_id)
    if not w["split"]:
        raise Problem(409, "not_enough_history", w["reason"])
    if "events" not in w:
        f = _bounds(w, "cal_end", "test_end")
        w["events"] = [json.loads(json.dumps(ev.describe(f, x, w["minutes"], w["limit"], "ml_band", w["tz"]), default=lambda v: v.isoformat() if hasattr(v, "isoformat") else float(v)))
                       for x in ev.group_events(f, ev.rule_masks(f)["ml_band"])]
    notes = {(a.start, a.end): a for a in s.scalars(select(Annotation).where(Annotation.plant_id == plant_id))}
    rows, false, true = [], 0, 0
    for e in w["events"]:
        a = notes.get((e["start"], e["end"]))
        built = next((x for x in w["labels"] if pd.Timestamp(e["start"]) < pd.Timestamp(x["end"], tz=w["tz"]) + pd.DateOffset(days=1) and pd.Timestamp(e["end"]) > pd.Timestamp(x["start"], tz=w["tz"])), None)
        lab = a.label if a else "loss_confirmed" if built else None
        false += lab in FALSE_ALARM
        true += bool(lab) and lab not in FALSE_ALARM
        rows.append({**e, "label": lab, "note": a.note if a else built["basis"] if built else "", "source": "you" if a else "inverter evidence" if built else None, "labelled_at": a.created_at if a else None})
    return {"timezone": w["tz"], "period": [w["split"]["cal_end"], w["split"]["test_end"]], "choices": LABELS, "events": rows, "labelled": false + true, "false_alarms": false,
            "false_alarm_share_pct": 100 * false / (false + true) if false + true else None, "false_alarm_ci": _wilson(false, false + true) if false + true else None}


def set_label(plant_id: int, start: str, end: str, label: str | None, note: str) -> None:
    with session() as s:
        if not any(e["start"] == start and e["end"] == end for e in event_log(s, plant_id)["events"]):
            raise Problem(404, "not_found", "That event is not in this plant's log.")
        a = s.scalar(select(Annotation).where(Annotation.plant_id == plant_id, Annotation.start == start, Annotation.end == end))
        if label is None:
            if a:
                s.delete(a)
        elif a:
            a.label, a.note, a.created_at = label, note, now()
        else:
            s.add(Annotation(plant_id=plant_id, start=start, end=end, label=label, note=note))
        s.commit()


# ------------------------------------------------------------- dataset export

DICTIONARY = [
    ("interval_start_utc", "ISO 8601", "Interval start, UTC"), ("interval_start_local", "ISO 8601", "Interval start, plant local time with offset"), ("role", "text", "train, validation, calibration or test period; empty if not split"),
    ("status", "text", "valid, low_light, night, missing_meter, partial_meter, implausible_reading or missing_weather"), ("measured_kw", "kW", "Mean metered AC power"),
    ("ghi", "W/m2", "Global horizontal irradiance, interval mean"), ("dni", "W/m2", "Direct normal irradiance"), ("dhi", "W/m2", "Diffuse horizontal irradiance"),
    ("temp_air", "degC", "Air temperature"), ("wind_speed", "m/s", "Wind speed"), ("elevation", "degrees", "Sun elevation at the interval midpoint"), ("poa_global", "W/m2", "Irradiance on the panels"),
    ("cell_temp", "degC", "Modelled cell temperature"), ("physics_kw", "kW", "Physics estimate, AC"), ("ml_kw", "kW", "Learned estimate, AC (in-sample during the train period)"),
    ("ml_lo", "kW", "Lower end of the learned 90% range"), ("ml_hi", "kW", "Upper end of the learned 90% range"),
]


def dataset(w: dict) -> bytes:
    f = w["frame"]
    local = f.index.tz_convert(w["tz"])
    d = local.strftime("%Y-%m-%d")
    sp = w["split"]
    out = pd.DataFrame({"interval_start_utc": f.index.strftime("%Y-%m-%dT%H:%M:%SZ"), "interval_start_local": [t.isoformat() for t in local],
                        "role": "" if not sp else np.select([d < sp["train_end"], d < sp["val_end"], d < sp["cal_end"]], ["train", "validation", "calibration"], "test")})
    for c, _, _ in DICTIONARY[3:]:
        out[c] = f[c].to_numpy()
    return out.to_csv(index=False, float_format="%.5g", lineterminator="\n").encode()

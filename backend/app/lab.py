"""Research laboratory: frozen recipes, background execution, tuning on validation data only, exports and model activation."""
from __future__ import annotations

import csv as _csv
import importlib.util
import io
import time

import numpy as np
import pandas as pd
from sqlalchemy import select

from . import evalstats, jobs, provenance, service, studies, workspace, zoo
from .config import code_version
from .db import DatasetVersion, Plant, Study, session
from .evalstats import InsufficientData
from .insight import clean
from .pipelines import SOURCE_NAMES, SOURCES, Site
from .service import Problem, get_or_404

TASKS = {
    "estimation": ("Generation estimation: train and compare models", "Fits the chosen models on the chosen sources and scores them on identical hours."),
    "tuning": ("Hyperparameter search (Optuna)", "Searches settings for one model. Only training and validation data are used; test data is never touched."),
    "sources": ("Ground sensor against NASA and NSRDB", "Compares irradiance in the plane of the panels."), "physics": ("Physics pipelines A to E", "Separates the effect of irradiance source and weather source."),
    "substitution": ("Can satellites replace the ground sensor?", "Non-inferiority test with the margin fixed in the protocol."), "ablation": ("Ablation: remove one input group at a time", ""), "flags": ("Provider fill-flag sensitivity", ""),
    "faults": ("Controlled fault injection", "Ten detectors on held-out days with one shared alarm budget."), "conditions": ("Season, sky, temperature and irradiance", ""), "uncertainty": ("Prediction-range calibration", ""),
    "degradation": ("Long-term performance trend", ""), "forecasting": ("Forecast benchmark by horizon", ""), "efficiency": ("Computing cost on this laptop", ""), "drift": ("Drift and retraining check", ""),
}
RUNNERS = {"sources": studies.e01_sources, "physics": studies.e02_physics, "substitution": studies.e05_substitution, "ablation": studies.e06_ablation, "flags": studies.e07_flags, "faults": studies.e08_faults, "conditions": studies.e09_conditions,
           "uncertainty": studies.e10_uncertainty, "degradation": studies.e11_degradation, "forecasting": studies.e13_forecasting, "efficiency": studies.e12_cost, "drift": studies.e14_drift}
# What each task can take. Controls that a task would ignore or that would defeat it are switched off in the page and refused by the server.
_FIXED = {"supports_strict_filter": False, "uses": [], "requires_flagged_rows": False, "requires": ["meter", "ground", "nasa", "nsrdb"], "minimum_observations": 500}
RULES = {k: dict(_FIXED) for k in TASKS} | {
    "estimation": {**_FIXED, "supports_strict_filter": True, "uses": ["sources", "models", "drop", "params", "seeds"], "minimum_observations": 200},
    "tuning": {**_FIXED, "supports_strict_filter": True, "uses": ["sources", "models", "drop", "seeds", "tuning"], "minimum_observations": 200},
    "flags": {**_FIXED, "requires_flagged_rows": True},
}
WHY_NO_STRICT = {"flags": "This experiment compares filled with unfilled samples, so it needs both. Removing the filled ones first would leave nothing to compare."}
NEEDS_TORCH = {"substitution", "conditions", "efficiency", "faults", "forecasting"}
BLOCKED = [{"task": "Effect of cleaning or repairs", "missing": "Dated maintenance records. The method is ready: enter a documented date below."}, {"task": "Equipment lifetime and remaining useful life", "missing": "Records of when units started, failed or were replaced. The method is ready: paste them below."},
           {"task": "Accuracy on real faults, false-alarm rate", "missing": "Confirmed fault labels. Confirm or dismiss incidents on the Fault Detection page to build them."}, {"task": "Accuracy of issued forecasts", "missing": "Meter readings later than an issued forecast. The Energy Forecasting page scores them when they arrive."},
           {"task": "Fault search on the real wiring", "missing": "The electrical layout of the inverters. Experiment 33 uses a graph inferred from similarity instead."}, {"task": "Generalization to many plants", "missing": "More plants with verified meters. Two are used here; two more public ones were checked and could not be used."}]
SPACE = {"lightgbm": {"num_leaves": (7, 63), "learning_rate": (0.01, 0.2), "min_child_samples": (5, 80), "subsample": (0.5, 1.0), "colsample_bytree": (0.4, 1.0), "reg_lambda": (0.1, 20.0), "n_estimators": (100, 700)},
         "catboost": {"depth": (3, 8), "learning_rate": (0.01, 0.2), "l2_leaf_reg": (0.5, 20.0), "iterations": (100, 700)}, "extra_trees": {"min_samples_leaf": (2, 40), "max_features": (0.2, 1.0), "n_estimators": (100, 300)},
         "hist_gb": {"max_leaf_nodes": (7, 63), "learning_rate": (0.01, 0.2), "min_samples_leaf": (5, 80), "l2_regularization": (0.1, 20.0), "max_iter": (100, 500)}, "elastic": {"alpha": (0.0001, 1.0), "l1_ratio": (0.05, 0.95)},
         "xgboost": {"max_depth": (2, 8), "learning_rate": (0.01, 0.2), "min_child_weight": (1, 60), "subsample": (0.5, 1.0), "colsample_bytree": (0.4, 1.0), "reg_lambda": (0.1, 20.0), "n_estimators": (100, 700)},
         "forest": {"min_samples_leaf": (2, 40), "max_features": (0.2, 1.0), "n_estimators": (100, 300)}, "ridge": {"alpha": (0.001, 1000.0)}, "svr": {"C": (0.1, 30.0), "epsilon": (0.01, 0.1)}, "mlp": {"hidden": (16, 128), "lr": (3e-4, 1e-2), "layers": (1, 3)}}


def torch_ready() -> bool:
    return importlib.util.find_spec("torch") is not None


def optuna_ready() -> bool:
    return importlib.util.find_spec("optuna") is not None


def capabilities() -> dict:
    return {"tasks": [{"id": k, "title": a, "about": b, "available": (torch_ready() or k not in NEEDS_TORCH) and (k != "tuning" or optuna_ready()), **RULES[k], "why_no_strict": None if RULES[k]["supports_strict_filter"] else WHY_NO_STRICT.get(k, "This experiment uses its own published cohorts, so the filter would have no defined meaning.")} for k, (a, b) in TASKS.items()], "models": [{"id": k, "name": v, "family": zoo.FAMILY[k], "available": zoo.available(k), "defaults": zoo.DEFAULTS.get(k, {})} for k, v in zoo.NAMES.items()],
            "sources": SOURCE_NAMES, "feature_groups": ["irradiance", "temperature", "wind", "geometry", "season", "clock", "physics"], "split": zoo.SPLIT, "blocked": BLOCKED, "research_profile": torch_ready() and optuna_ready(), "tunable": SPACE}


def _check_split(sp: dict) -> dict:
    out, last = {}, None
    for k in ("train", "validation", "calibration", "test", "unseen"):
        a, b = sp.get(k) or zoo.SPLIT[k]
        if not a < b or (last and a < last):
            raise Problem(422, "bad_split", f"The {k} period must start before it ends and must not begin before the previous period ends. This keeps future data out of training.")
        out[k], last = (a, b), b
    return out


def freeze(plant_id: int, body: dict) -> dict:
    """Everything needed to repeat the experiment, fixed at the moment of submission."""
    with session() as s:
        plant = get_or_404(s, Plant, plant_id, "Plant")
        spec = service.plant_spec(s, plant)
        sets = s.scalars(select(DatasetVersion).where(DatasetVersion.plant_id == plant_id).order_by(DatasetVersion.first_ts)).all()
    if not sets:
        raise Problem(409, "no_hourly_dataset", "This plant has no hourly four-source dataset to study.")
    task = body["task"]
    if task not in TASKS:
        raise Problem(422, "bad_task", "Unknown research task.")
    cap = next(t for t in capabilities()["tasks"] if t["id"] == task)
    models = body.get("models") or ["physics", "xgboost", "hybrid_xgboost"]
    bad = [m for m in models if m not in zoo.NAMES]
    if bad:
        raise Problem(422, "bad_model", f"Unknown models: {', '.join(bad)}")
    if body.get("strict_quality") and not cap["supports_strict_filter"]:
        raise Problem(422, "strict_not_supported", cap["why_no_strict"])
    if not cap["available"] or (task in ("estimation", "tuning") and not all(zoo.available(m) for m in models)):
        raise Problem(409, "research_profile_needed", "This needs the research profile. Install backend/requirements-research.txt and restart.")
    return {"task": task, "sources": body.get("sources") or list(SOURCES), "models": models, "strict_quality": bool(body.get("strict_quality")), "drop": body.get("drop") or [], "params": body.get("params") or {}, "seeds": body.get("seeds") or [zoo.SEED], "tuning": body.get("tuning") or {},
            "split": _check_split(body.get("split") or {}), "plant_id": plant_id, "plant_version": plant.version, "plant_spec": spec, "datasets": [{"id": v.id, "sha256": v.sha256, "name": v.name, "rows": v.rows} for v in sets],
            "features": {src: zoo.features(src, "hybrid", ()) for src in (body.get("sources") or SOURCES)}, "excluded": "Night hours, hours without all sources, and suspected downtime in training, validation and calibration", "exclusion": "neutral", "code_version": code_version()}


def submit_training(plant_id: int, model: str, source: str, params: dict | None = None, seed: int = zoo.SEED, activate: bool = False, wait: bool = False) -> str:
    """Freeze the plant, data, dates and settings now. The worker trains from this recipe, whatever is changed while the job waits."""
    r = freeze(plant_id, {"task": "estimation", "models": [model], "sources": [source], "seeds": [seed], "params": {model: params} if params else {}})
    return jobs.submit("train", f"Train {zoo.NAMES[model]} on {source}", {"recipe": r, "recipe_sha256": service.digest(r), "activate": activate}, wait=wait)


def submit(plant_id: int, name: str, description: str, body: dict, wait: bool = False) -> str:
    r = freeze(plant_id, body)
    with session() as s:
        st = Study(plant_id=plant_id, name=name, description=description, task=r["task"], recipe=r, recipe_sha256=service.digest(r))
        s.add(st)
        s.commit()
        sid = st.id
    jid = jobs.submit("study", f"Experiment: {name}", {"study_id": sid}, wait=wait)
    with session() as s:
        s.get(Study, sid).job_id = jid
        s.commit()
    return sid


def frozen_context(r: dict) -> studies.Context:
    """Build the context from the stored recipe, never from whatever dataset happens to be newest."""
    if r["code_version"] != code_version():
        raise Problem(409, "code_changed", "The program changed after this experiment was submitted. Duplicate it to run the same design with the current version.")
    with session() as s:
        frames = []
        for d in r["datasets"]:
            v = s.get(DatasetVersion, d["id"])
            if v is None or v.sha256 != d["sha256"]:
                raise Problem(409, "frozen_input_missing", f"The dataset version “{d['name']}” used by this experiment is no longer available, so it cannot be run.")
            frames.append(workspace.load_dataset(s, v.id))
    site = Site.from_spec(r["plant_spec"])
    c = studies.Context(site, frames[0], r["plant_spec"]["timezone"], pd.concat(frames[1:]) if len(frames) > 1 else None, {k: tuple(v) for k, v in r["split"].items()}, r.get("exclusion", "neutral"))
    if r["strict_quality"]:
        c.pairs = c.pairs[~c.pairs.nsrdb_flagged]
    rule = RULES[r["task"]]
    for k in ("train", "validation", "test"):
        if len(c.part(k)) < (rule["minimum_observations"] if k != "validation" else 50):
            raise InsufficientData(f"The {k} period has only {len(c.part(k))} usable hours; this experiment needs {rule['minimum_observations']}.")
    if rule["requires_flagged_rows"] and not (c.part("test").nsrdb_flagged.any() or c.part("unseen").nsrdb_flagged.any()):
        raise InsufficientData("The selected period contains no flagged observations.")
    return c


def _estimation(c, r, tick):
    """Means, intervals and rankings share one per-hour loss, averaged over the chosen seeds."""
    rows, parts = [], {k: c.part(k) for k in ("validation", "test", "unseen")}
    parts = {k: v for k, v in parts.items() if len(v) > 50}
    todo = [(m, s) for m in r["models"] for s in r["sources"]]
    curves, scatter, importance, loss = {}, {}, {}, {}
    for i, (n, s) in enumerate(todo):
        tick(5 + 85 * i / len(todo), f"Training {zoo.NAMES[n]} on {SOURCE_NAMES[s]}", f"{zoo.NAMES[n]} / {SOURCE_NAMES[s]}")
        seeds = r["seeds"] if n in studies.STOCHASTIC else r["seeds"][:1]
        preds, m = {k: [] for k in parts}, None
        for j, sd in enumerate(seeds):
            step = (lambda e, tot, h, i=i, n=n: tick(5 + 85 * (i + e / tot) / len(todo), f"{zoo.NAMES[n]}: epoch {e} of {tot}, validation loss {h['validation']:.5f}")) if n in zoo.TORCH_MODELS else None
            f = zoo.fit(n, s, c.part("train", True), c.part("validation", True), c.limit, r["params"].get(n), sd, tuple(r["drop"]), c.night if n == "physics_mlp" else None, step)
            for k, d in parts.items():
                preds[k].append(f.predict(d))
            m = f if j == 0 else m
        row = {"model": n, "name": zoo.NAMES[n], "family": zoo.FAMILY[n], "source": s, "seeds": len(seeds), "train_seconds": m.info["train_seconds"], "inputs": m.cols}
        for k, d in parts.items():
            y, p = d.actual_ac_kw.to_numpy(), np.stack(preds[k])
            sc = [zoo.metrics(y, x, c.limit) for x in p]
            row[k] = {q: (None if sc[0][q] is None else float(np.mean([v[q] for v in sc]))) for q in sc[0]}
            row[k] |= {"single_seed_mae": sc[0]["mae"], "mae_seed_sd": float(np.std([v["mae"] for v in sc], ddof=1)) if len(sc) > 1 else None, "ensemble_mae": zoo.metrics(y, p.mean(0), c.limit)["mae"] if len(sc) > 1 else None}
            lo, ph = np.abs(p - y), np.abs(d[f"physics_{s}"].to_numpy() - y)
            loss[n, s, k] = lo
            row[k]["skill_vs_physics_pct"] = (1 - row[k]["mae"] / float(ph.mean())) * 100
            if n != "physics":
                row[k]["versus_physics"] = c.bootstrap(lo, ph, k, d)
            try:
                e = studies.daily_energy(c, k, {"m": p})
                row[k]["daily_energy_mae_kwh"], row[k]["complete_days"] = e["mae_kwh"]["m"], e["complete_days"]
            except InsufficientData:
                row[k]["daily_energy_mae_kwh"], row[k]["complete_days"] = None, 0
            if k == "test":
                f0 = p[0]                                   # one fitted model, labelled as such in the page
                j = np.linspace(0, len(d) - 1, min(400, len(d))).astype(int)
                scatter[f"{n}|{s}"] = [[round(float(y[q]), 1), round(float(f0[q]), 1)] for q in j]
                h, ed = np.histogram(f0 - y, bins=np.arange(-300, 301, 20))
                row["residual_histogram"] = {"edges": ed.tolist(), "counts": h.tolist()}
                mo = pd.Series(lo.mean(0)).groupby(d.index.tz_convert(c.tz).strftime("%Y-%m")).mean()
                row["monthly_mae"] = {a: float(b) for a, b in mo.items()}
        if m.info.get("history"):
            curves[f"{n}|{s}"] = m.info["history"]
        if "xgboost" in n:
            importance[f"{n}|{s}"] = sorted(([a, float(b)] for a, b in zip(m.cols, m.model.feature_importances_)), key=lambda q: -q[1])
        rows.append(row)
    pairs = []
    if "test" in parts:
        for s in r["sources"]:
            ms = [n for n in r["models"] if n != "physics"]
            fam = {(a, b): c.bootstrap(loss[a, s, "test"], loss[b, s, "test"], "test", parts["test"]) for x, a in enumerate(ms) for b in ms[x + 1:]}
            adj = evalstats.holm({k: v["p_value"] for k, v in fam.items()})
            pairs += [{"source": s, "a": zoo.NAMES[a], "b": zoo.NAMES[b], "difference": v["difference"], "ci": v["ci"], "p_value": v["p_value"], "p_holm": adj[a, b]} for (a, b), v in fam.items()]
    return {"rows": rows, "pairs": pairs, "hours": {k: len(v) for k, v in parts.items()}, "coverage": {k: studies.coverage_summary(c, k) for k in parts}, "training_curves": curves, "scatter": scatter, "scatter_seed": r["seeds"][0], "importance": importance, "nrmse_denominator_kw": c.limit, "seeds": r["seeds"],
            "estimand": "Mean over the chosen seeds of each hour's absolute error; intervals use the same losses."}


def _tuning(c, r, tick):
    import optuna
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    n, s = r["models"][0], r["sources"][0]
    space = SPACE.get(n.removeprefix("hybrid_"))
    if n == "physics_mlp":
        space = SPACE["mlp"]
    if not space:
        raise Problem(422, "not_tunable", f"{zoo.NAMES[n]} has no settings to search.")
    trials, limit, goal = min(int(r["tuning"].get("trials", 25)), 200), min(float(r["tuning"].get("max_seconds", 120)), 1800), r["tuning"].get("objective") or "mae"
    if goal not in ("mae", "rmse", "mae_and_time"):
        raise Problem(422, "bad_objective", "Choose mae, rmse or mae_and_time.")
    tr, va, hist, t0 = c.part("train", True), c.part("validation", True), [], time.time()
    cut = sorted(set(c.day(tr)))                               # a poor setting is stopped after training on 40% of the days
    small, night = tr[np.isin(c.day(tr), cut[::5] + cut[1::5])], c.night if n == "physics_mlp" else None

    def objective(t):
        p = {k: t.suggest_int(k, *v) if isinstance(v[0], int) else t.suggest_float(k, *v, log=v[1] / v[0] > 20) for k, v in space.items()}
        if goal != "mae_and_time":
            t.report(c.score(zoo.fit(n, s, small, va, c.limit, p, r["seeds"][0], tuple(r["drop"]), night), va)[goal], 0)
            if t.should_prune():
                hist.append({"trial": t.number + 1, "mae": None, "rmse": None, "params": p, "pruned": True})
                raise optuna.TrialPruned
        m = zoo.fit(n, s, tr, va, c.limit, p, r["seeds"][0], tuple(r["drop"]), night)
        q = c.score(m, va)
        hist.append({"trial": t.number + 1, "mae": q["mae"], "rmse": q["rmse"], "seconds": m.info["train_seconds"], "params": p, "pruned": False})
        done = [h["mae"] for h in hist if h["mae"] is not None]
        tick(5 + 90 * max(len(hist) / trials, (time.time() - t0) / limit), f"Trial {len(hist)} of {trials}, best {min(done):.2f} kW", f"Trial {len(hist)}: {q['mae']:.2f} kW")
        return (q["mae"], m.info["train_seconds"]) if goal == "mae_and_time" else q[goal]
    two = goal == "mae_and_time"
    st = optuna.create_study(sampler=optuna.samplers.TPESampler(seed=r["seeds"][0]), **({"directions": ["minimize", "minimize"]} if two else {"direction": "minimize", "pruner": optuna.pruners.PercentilePruner(60.0, n_startup_trials=6)}))
    st.optimize(objective, n_trials=trials, timeout=limit)
    best = min(st.best_trials, key=lambda t: t.values[0]) if two else st.best_trial
    front = [{"trial": t.number + 1, "mae": t.values[0], "seconds": t.values[1], "params": t.params} for t in st.best_trials] if two else []
    try:
        imp = {k: float(v) for k, v in optuna.importance.get_param_importances(st, target=(lambda t: t.values[0]) if two else None).items()} if len(hist) >= 5 else {}
    except (RuntimeError, ValueError):
        imp = {}
    base = c.score(zoo.fit(n, s, tr, va, c.limit, None, r["seeds"][0], tuple(r["drop"]), c.night if n == "physics_mlp" else None), va)["mae"]
    return {"model": n, "source": s, "trials": hist, "objective": goal, "pruned_trials": sum(h["pruned"] for h in hist), "frontier": front, "search_space": {k: list(v) for k, v in space.items()}, "best_params": best.params, "best_validation_mae": next(h["mae"] for h in hist if h["trial"] == best.number + 1), "default_validation_mae": base, "importance": imp, "note": "Scores are on validation data. A tuned model still needs one run on the test period, and repeated tuning makes validation scores look better than they are."}


@jobs.handler("study")
def run_study(params: dict, tick) -> dict:
    with session() as s:
        st = get_or_404(s, Study, params["study_id"], "Experiment")
        r = st.recipe
    tick(2, "Loading the frozen dataset")
    t = time.time()
    try:
        c = frozen_context(r)
        tick(5, "Running")
        res = _estimation(c, r, tick) if r["task"] == "estimation" else _tuning(c, r, tick) if r["task"] == "tuning" else RUNNERS[r["task"]](c)
        res = clean(res)
        res["execution"] = provenance.manifest(r["task"], TASKS[r["task"]][0], c, {k: v for k, v in res.items()}, time.time() - t, r["seeds"], {"recipe_sha256": service.digest(r)})
    except InsufficientData as e:
        res = e.as_dict()
    res["seconds"] = round(time.time() - t, 1)
    tick(98, "Saving")
    with session() as s:
        s.get(Study, params["study_id"]).result = res
        s.commit()
    return {"study_id": params["study_id"]}


def view(s, st: Study, full: bool = True) -> dict:
    from .db import Job
    j = s.get(Job, st.job_id) if st.job_id else None
    out = {"id": st.id, "name": st.name, "description": st.description, "task": st.task, "task_title": TASKS[st.task][0], "recipe_sha256": st.recipe_sha256, "created_at": st.created_at, "job": jobs.view(j) if j else None, "has_result": st.result is not None,
           "outdated": st.recipe["code_version"] != code_version(), "status": "insufficient_data" if (st.result or {}).get("status") == "insufficient_data" else None}
    if full:
        out["recipe"], out["result"] = st.recipe, st.result
    elif out["job"]:
        out["job"] = {k: out["job"][k] for k in ("id", "status", "progress", "stage", "error")}
    return out


def flat(res: dict) -> list[dict]:
    """Rows for CSV and LaTeX. Nested results become path = value lines."""
    if isinstance(res.get("rows"), list) and res["rows"] and "source" in res["rows"][0]:
        out = []
        for r in res["rows"]:
            row = {"model": r["name"], "family": r["family"], "source": SOURCE_NAMES[r["source"]]}
            for k in ("validation", "test", "unseen"):
                if k in r:
                    row |= {f"{k}_{m}": r[k].get(m) for m in ("n", "mae", "rmse", "nrmse_pct", "bias", "r2")}
                    v = r[k].get("versus_physics")
                    row |= {f"{k}_change_vs_physics": v["difference"] if v else None, f"{k}_ci_low": v["ci"][0] if v else None, f"{k}_ci_high": v["ci"][1] if v else None}
            out.append(row)
        return out
    rows = []

    def walk(x, path):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, [*path, str(k)])
        elif isinstance(x, list):
            if len(x) <= 12:
                for i, v in enumerate(x):
                    walk(v, [*path, str(i)])
        else:
            rows.append({"path": " / ".join(path), "value": x})
    walk(res, [])
    return rows


def to_csv(rows: list[dict]) -> bytes:
    from .ingest import safe_cell
    b = io.StringIO()
    w = _csv.DictWriter(b, list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\r\n")
    w.writeheader()
    w.writerows({k: safe_cell(v) for k, v in r.items()} for r in rows)
    return b.getvalue().encode("utf-8-sig")


def to_latex(st: Study) -> str:
    esc = lambda x: str(x).replace("\\", r"\textbackslash{}").replace("&", r"\&").replace("%", r"\%").replace("_", r"\_").replace("#", r"\#")
    rows = flat(st.result)
    if rows and "model" in rows[0]:
        head = ["Model", "Source", "Test MAE", "Test RMSE", "Test bias", "2023 MAE"]
        body = [[r["model"], r["source"], *[("--" if r.get(k) is None else f"{r[k]:.1f}") for k in ("test_mae", "test_rmse", "test_bias", "unseen_mae")]] for r in rows]
        cap = "Errors in kW on identical daylight hours."
    else:
        head, body, cap = ["Quantity", "Value"], [[r["path"], f"{r['value']:.3f}" if isinstance(r["value"], float) else r["value"]] for r in rows[:60]], "First 60 values."
    lines = [r"\begin{table}[ht]", r"\centering", rf"\caption{{{esc(st.name)}. {cap}}}", rf"\label{{tab:{st.id}}}", rf"\begin{{tabular}}{{{'l' * 2}{'r' * (len(head) - 2)}}}", r"\hline", " & ".join(head) + r" \\", r"\hline", *[" & ".join(esc(c) for c in b) + r" \\" for b in body], r"\hline", r"\end{tabular}", rf"% SolarTrust experiment {st.id}, code {st.recipe['code_version']}, recipe {st.recipe_sha256[:16]}", r"\end{table}"]
    return "\n".join(lines) + "\n"


@jobs.handler("train")
def train_model(params: dict, tick) -> dict:
    """Train and register a model version from the recipe that was frozen when the job was submitted."""
    r = params["recipe"]
    if service.digest(r) != params["recipe_sha256"]:
        raise Problem(409, "recipe_changed", "The stored training recipe does not match its checksum.")
    tick(5, "Loading the frozen dataset")
    c = frozen_context(r)
    name, source, pid = r["models"][0], r["sources"][0], r["plant_id"]
    tick(30, f"Training {zoo.NAMES[name]}")
    with session() as s:
        same = get_or_404(s, Plant, pid, "Plant").version == r["plant_version"]
        m = workspace.register(s, pid, c, name, source, r["params"].get(name), r["seeds"][0], {"ids": [v["id"] for v in r["datasets"]], "sha256": [v["sha256"] for v in r["datasets"]]}, params.get("activate", False) and same, frozen=r)
        s.commit()
        out = workspace.model_view(m)
    out["activation"] = "active" if m.active else "not requested" if not params.get("activate") else "skipped: the plant description changed after this job was submitted. Check the model and activate it yourself."
    tick(95, "Registered")
    return out

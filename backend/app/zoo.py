"""Model families for generation estimation. Direct models learn measured kW; hybrid models learn measured minus physics.

Every model sees only its own source's inputs. Models that need PyTorch import it when used, so the demonstration profile runs without it.
"""
from __future__ import annotations

import importlib.util
import os
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import ElasticNet, LinearRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR

from .evalstats import SEED, InsufficientData, block_bootstrap  # noqa: F401  (shared by the experiments)
from .hourly import TARGET_DERIVED
from .pipelines import MET

THREADS = int(os.environ.get("SOLARTRUST_THREADS", "4"))
DAYLIGHT = 0.0                                  # degrees of sun elevation at the middle of the hour
SPLIT = {"train": ("2019-01-01", "2021-01-01"), "validation": ("2021-01-01", "2021-07-01"), "calibration": ("2021-07-01", "2022-01-01"), "test": ("2022-01-01", "2023-01-01"), "unseen": ("2023-01-01", "2023-11-01")}      # "unseen" is the protocol 1 name; protocol 2 calls it the retrospective holdout

RAW = {"ground": ["poa_ground"], "nasa": ["ghi_nasa", "kt_nasa"], "nsrdb": ["ghi_nsrdb", "dni_nsrdb", "dhi_nsrdb", "kt_nsrdb", "kc_nsrdb"]}
GEOMETRY = ["elevation", "sun_azimuth"]
SEASON = ["doy_sin", "doy_cos"]
CLOCK = ["hour_sin", "hour_cos"]
NAMES = {"physics": "Physics only", "linear": "Linear regression", "ridge": "Ridge regression", "forest": "Random forest", "xgboost": "XGBoost", "svr": "Support vector regression", "mlp": "Neural network",
         "elastic": "Elastic net", "extra_trees": "Extra trees", "hist_gb": "Histogram gradient boosting", "lightgbm": "LightGBM", "catboost": "CatBoost",
         "hybrid_ridge": "Physics + ridge residual", "hybrid_forest": "Physics + random forest residual", "hybrid_xgboost": "Physics + XGBoost residual", "hybrid_lightgbm": "Physics + LightGBM residual", "hybrid_mlp": "Physics + neural residual", "physics_mlp": "Physics-regularized neural network"}
FAMILY = {k: "Physics only" if k == "physics" else "Physics-regularized" if k == "physics_mlp" else "Hybrid residual" if k.startswith("hybrid_") else "Direct" for k in NAMES}
TORCH_MODELS = {"mlp", "physics_mlp", "hybrid_mlp"}
STOCHASTIC = {"forest", "extra_trees", "hist_gb", "xgboost", "lightgbm", "catboost", "mlp", "hybrid_forest", "hybrid_xgboost", "hybrid_lightgbm", "hybrid_mlp", "physics_mlp"}
PACKAGE = {**{k: "torch" for k in TORCH_MODELS}, "xgboost": "xgboost", "hybrid_xgboost": "xgboost", "lightgbm": "lightgbm", "hybrid_lightgbm": "lightgbm", "catboost": "catboost"}


def available(name: str) -> bool:
    """False when the model's package belongs to a profile that is not installed."""
    return name in NAMES and (name not in PACKAGE or importlib.util.find_spec(PACKAGE[name]) is not None)


def add_features(f: pd.DataFrame, tz: str) -> pd.DataFrame:
    """Weather, sun position and calendar. Nothing here is derived from the meter."""
    x = f.copy()
    t = f.index.tz_convert(tz)
    x["ghi_nasa"] = f.nasa_ghi_wh_m2
    for c in ("ghi", "dni", "dhi"):
        x[f"{c}_nsrdb"] = f[f"nsrdb_{c}_wm2"]
    top = np.maximum(f.extra_ghi, 20)
    x["kt_nasa"], x["kt_nsrdb"] = np.clip(x.ghi_nasa / top, 0, 1.3), np.clip(x.ghi_nsrdb / top, 0, 1.3)
    x["kc_nsrdb"] = np.clip(x.ghi_nsrdb / np.maximum(f.nsrdb_clearsky_ghi_wm2, 20), 0, 1.3)
    for s, (a, b) in MET.items():
        x[f"temp_{s}"], x[f"wind_{s}"] = f[a], f[b]
    doy, hour = t.dayofyear.to_numpy() / 365.25 * 2 * np.pi, (f.index.hour.to_numpy() + 0.5) / 24 * 2 * np.pi
    x["doy_sin"], x["doy_cos"], x["hour_sin"], x["hour_cos"] = np.sin(doy), np.cos(doy), np.sin(hour), np.cos(hour)
    return x


def features(source: str, kind: str = "direct", drop: tuple[str, ...] = ()) -> list[str]:
    """Inputs for one source. `kind` hybrid adds that source's own physics estimate and POA."""
    groups = {"irradiance": RAW[source], "temperature": [f"temp_{source}"], "wind": [f"wind_{source}"], "geometry": GEOMETRY, "season": SEASON, "clock": CLOCK}
    if kind == "hybrid":
        groups["physics"] = [f"physics_{source}"] + ([f"poa_{source}"] if source != "ground" else [])
    cols = [c for g, x in groups.items() if g not in drop for c in x]
    check_features(cols, source)
    return cols


def check_features(cols: list[str], source: str) -> None:
    bad = [c for c in cols if c in TARGET_DERIVED or c.startswith(("actual_", "measured"))]
    other = [c for c in cols for s in MET if s != source and (c.endswith(f"_{s}") or c.startswith({"ground": "ground_", "nasa": "nasa_", "nsrdb": "nsrdb_"}[s]))]
    if bad or other:
        raise ValueError(f"Not allowed as {source} inputs: {', '.join(bad + other)}")


def paired(f: pd.DataFrame) -> pd.Series:
    """Daylight hours in which every source and the meter are complete."""
    return f.matched & (f.elevation > DAYLIGHT)


def downtime(f: pd.DataFrame, tz: str, ac_limit: float, rule: str = "neutral") -> pd.Series:
    """Hours that look like an outage, used only to clean training, validation and calibration rows.

    neutral   (protocol 2) meter at most 0.5% of the limit while the sun is over 15 degrees high. No weather source is involved.
    legacy    (protocol 1) judged with NSRDB physics, which could favour NSRDB.
    consensus at least two of the three sources' physics expect output that the meter does not show.
    none      nothing is removed.
    """
    y = f.actual_ac_kw
    if rule == "none":
        return pd.Series(False, f.index)
    if rule == "neutral":
        return (f.elevation > 15) & (y <= 0.005 * ac_limit)
    day = pd.Series(f.index.tz_convert(tz).date, index=f.index)

    def against(ref):
        lit = (ref > 0.1 * ac_limit) & y.notna()
        g = pd.DataFrame({"y": y[lit], "r": ref[lit]}).groupby(day[lit]).sum()
        low = set(g.index[g.y < 0.5 * g.r])
        return (lit & (y <= 0.01 * ref)) | (day.isin(low) & lit)
    if rule == "legacy":
        return against(f.physics_nsrdb)
    if rule == "consensus":
        return sum(against(f[f"physics_{s}"]).astype(int) for s in MET) >= 2
    raise ValueError(f"Unknown exclusion rule {rule}")


EXCLUSIONS = ("neutral", "legacy", "consensus", "none")


def period(f: pd.DataFrame, name: str | tuple[str, str], tz: str) -> pd.DataFrame:
    a, b = SPLIT[name] if isinstance(name, str) else name
    return f[(f.index >= pd.Timestamp(a, tz=tz)) & (f.index < pd.Timestamp(b, tz=tz))]


def hybrid(name: str) -> bool:
    return name.startswith("hybrid_") or name == "physics_mlp"


DEFAULTS: dict[str, dict] = {
    "ridge": {"alpha": 1.0}, "hybrid_ridge": {"alpha": 1.0}, "forest": {"n_estimators": 200, "min_samples_leaf": 5, "max_features": 0.6}, "hybrid_forest": {"n_estimators": 200, "min_samples_leaf": 8, "max_features": 0.5},
    "xgboost": {"n_estimators": 400, "max_depth": 5, "learning_rate": 0.04, "min_child_weight": 10, "subsample": 0.8, "colsample_bytree": 0.8, "reg_lambda": 2.0},
    "hybrid_xgboost": {"n_estimators": 300, "max_depth": 4, "learning_rate": 0.04, "min_child_weight": 20, "subsample": 0.8, "colsample_bytree": 0.8, "reg_lambda": 4.0},
    "elastic": {"alpha": 0.001, "l1_ratio": 0.5}, "extra_trees": {"n_estimators": 200, "min_samples_leaf": 5, "max_features": 0.8}, "hist_gb": {"max_iter": 300, "learning_rate": 0.05, "max_leaf_nodes": 31, "min_samples_leaf": 30, "l2_regularization": 1.0},
    "lightgbm": {"n_estimators": 400, "num_leaves": 31, "learning_rate": 0.04, "min_child_samples": 30, "subsample": 0.8, "colsample_bytree": 0.8, "reg_lambda": 2.0}, "hybrid_lightgbm": {"n_estimators": 300, "num_leaves": 15, "learning_rate": 0.04, "min_child_samples": 40, "subsample": 0.8, "colsample_bytree": 0.8, "reg_lambda": 4.0},
    "catboost": {"iterations": 500, "depth": 6, "learning_rate": 0.05, "l2_leaf_reg": 3.0},
    "hybrid_mlp": {"hidden": 64, "layers": 2, "epochs": 80, "lr": 2e-3, "batch": 256, "dropout": 0.0, "patience": 12, "w_physics": 0.0, "w_nonneg": 0.0, "w_capacity": 0.0, "w_night": 0.0},
    "svr": {"C": 3.0, "epsilon": 0.04, "gamma": "scale"},
    "mlp": {"hidden": 64, "layers": 2, "epochs": 80, "lr": 2e-3, "batch": 256, "dropout": 0.0, "patience": 12, "w_physics": 0.0, "w_nonneg": 0.0, "w_capacity": 0.0, "w_night": 0.0},
    "physics_mlp": {"hidden": 64, "layers": 2, "epochs": 80, "lr": 2e-3, "batch": 256, "dropout": 0.0, "patience": 12, "w_physics": 0.1, "w_nonneg": 1.0, "w_capacity": 1.0, "w_night": 0.1},
}


def _sk(name: str, p: dict, seed: int):
    kind = name.removeprefix("hybrid_")
    if kind == "linear":
        return make_pipeline(StandardScaler(), LinearRegression())
    if kind == "ridge":
        return make_pipeline(StandardScaler(), Ridge(**p))
    if kind == "elastic":
        return make_pipeline(StandardScaler(), ElasticNet(**p, max_iter=5000))
    if kind == "extra_trees":
        return ExtraTreesRegressor(**p, n_jobs=THREADS, random_state=seed)
    if kind == "hist_gb":
        return HistGradientBoostingRegressor(**p, random_state=seed)
    if kind == "lightgbm":
        from lightgbm import LGBMRegressor
        return LGBMRegressor(**p, subsample_freq=1, n_jobs=THREADS, random_state=seed, deterministic=True, force_row_wise=True, verbose=-1)
    if kind == "catboost":
        from catboost import CatBoostRegressor
        return CatBoostRegressor(**p, thread_count=THREADS, random_seed=seed, verbose=False, allow_writing_files=False)
    if kind == "forest":
        return RandomForestRegressor(**p, n_jobs=THREADS, random_state=seed)
    if kind == "svr":
        return make_pipeline(StandardScaler(), SVR(**p))
    if kind == "xgboost":
        from xgboost import XGBRegressor
        return XGBRegressor(**p, n_jobs=THREADS, random_state=seed, tree_method="hist", objective="reg:squarederror")
    raise ValueError(f"Unknown model {name}")


@dataclass
class Fitted:
    name: str
    source: str
    cols: list[str]
    params: dict
    seed: int
    limit: float
    model: object = None
    info: dict = field(default_factory=dict)

    def raw(self, f: pd.DataFrame) -> np.ndarray:
        """Unclipped prediction in kW."""
        if self.name == "physics":
            return f[f"physics_{self.source}"].to_numpy(float)
        missing = [c for c in self.cols if c not in f]
        if missing:
            raise ValueError(f"This model needs inputs that are not available: {', '.join(missing)}")
        x = f[self.cols].to_numpy(float)
        y = self.model.predict(x) * self.limit
        return y + f[f"physics_{self.source}"].to_numpy(float) if self.name.startswith("hybrid_") else y

    def predict(self, f: pd.DataFrame) -> np.ndarray:
        ok = f[self.cols or [f"physics_{self.source}"]].notna().all(axis=1).to_numpy()
        out = np.full(len(f), np.nan)
        if ok.any():
            out[ok] = np.clip(self.raw(f[ok]), 0, self.limit)
        return np.where(ok & (f.elevation.to_numpy() <= -5), 0.0, out)


def fit(name: str, source: str, tr: pd.DataFrame, va: pd.DataFrame, limit: float, params: dict | None = None, seed: int = SEED, drop: tuple[str, ...] = (), night: pd.DataFrame | None = None, tick=None) -> Fitted:
    """Fit one model on training rows. Validation rows are used only for early stopping (XGBoost keeps its fixed tree count)."""
    p = {**DEFAULTS.get(name, {}), **(params or {})}
    if name == "physics":
        return Fitted(name, source, [], {}, seed, limit, info={"train_seconds": 0.0, "train_rows": 0})
    cols = features(source, "hybrid" if hybrid(name) else "direct", drop)
    y = tr.actual_ac_kw.to_numpy(float)
    if name.startswith("hybrid_"):
        y = y - tr[f"physics_{source}"].to_numpy(float)
    t = time.perf_counter()
    if name in TORCH_MODELS:
        from .nets import PhysicsMLP
        m = PhysicsMLP(p, seed)
        phys = lambda d: d[f"physics_{source}"].to_numpy(float) / limit
        nx = night[cols].to_numpy(float) if night is not None and p["w_night"] > 0 else None
        yv = va.actual_ac_kw.to_numpy(float) / limit - (phys(va) if name.startswith("hybrid_") else 0)
        m.fit(tr[cols].to_numpy(float), y / limit, phys(tr), va[cols].to_numpy(float), yv, nx, tick)
        info = {"history": m.history, "epochs": len(m.history)}
    else:
        m, info = _sk(name, p, seed), {}
        m.fit(tr[cols].to_numpy(float), y / limit)
    return Fitted(name, source, cols, p, seed, limit, m, {**info, "train_seconds": time.perf_counter() - t, "train_rows": len(tr)})


def metrics(y: np.ndarray, p: np.ndarray, capacity: float) -> dict:
    """NRMSE is divided by the AC limit. Percentages of single hours are not reported because they explode near zero output."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    if not len(y):
        raise InsufficientData("The selected cohort contains no observations.")
    e = p - y
    ss = float(((y - y.mean()) ** 2).sum())
    return {"n": len(e), "mae": float(np.abs(e).mean()), "mse": float((e ** 2).mean()), "rmse": float(np.sqrt((e ** 2).mean())), "nrmse_pct": float(np.sqrt((e ** 2).mean()) / capacity * 100),
            "bias": float(e.mean()), "median_ae": float(np.median(np.abs(e))), "nmae_pct": float(np.abs(e).mean() / capacity * 100), "explained_variance": float(1 - e.var() / y.var()) if y.var() > 0 else None, "r2": float(1 - (e ** 2).sum() / ss) if ss > 0 else None}


def conformal(cal_y, cal_p, level: float, groups_cal=None) -> dict:
    """Split-conformal half-widths of |error| per predicted-output band, from calibration rows only."""
    r = np.abs(np.asarray(cal_y, float) - np.asarray(cal_p, float))
    g = np.zeros(len(r), int) if groups_cal is None else np.asarray(groups_cal)

    def q(x):
        k = int(np.ceil((len(x) + 1) * level))
        return float(np.sort(x)[min(k, len(x)) - 1])
    out = {"all": q(r)}
    for i in np.unique(g):
        if (g == i).sum() >= 60:
            out[str(int(i))] = q(r[g == i])
    return out


def output_band(p, limit: float) -> np.ndarray:
    return np.digitize(np.clip(np.asarray(p, float) / limit, 0, 1), [.1, .3, .5, .7, .9])


def interval(p, table: dict, limit: float) -> tuple[np.ndarray, np.ndarray]:
    h = np.array([table.get(str(int(i)), table["all"]) for i in output_band(np.nan_to_num(p), limit)])
    return np.clip(p - h, 0, limit), np.clip(p + h, 0, limit)


def interval_score(y, lo, hi, level: float) -> float:
    a = 1 - level
    y, lo, hi = (np.asarray(v, float) for v in (y, lo, hi))
    return float(np.mean((hi - lo) + 2 / a * np.maximum(lo - y, 0) + 2 / a * np.maximum(y - hi, 0)))

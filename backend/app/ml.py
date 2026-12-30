"""Residual model (measured minus physics), calibrated bands and evaluation."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

SEED = 20240611
FEATURES = ["ghi", "dni", "dhi", "poa_global", "temp_air", "wind_speed", "elevation", "sun_azimuth", "physics_kw",
            "doy_sin", "doy_cos", "hour_sin", "hour_cos"]
MIN_TRAIN_DAYS, MIN_CALIBRATION_DAYS = 180, 60
MIN_DAY_COVERAGE = 0.8
LEVEL = 0.90
FRACTION_EDGES = [0, .1, .2, .4, .6, .8, 1.01]
KT_EDGES = [0, .35, .6, 2]


def features(f: pd.DataFrame, tz: str) -> pd.DataFrame:
    """Weather, sun position and calendar only. The physics estimate is itself a function of these."""
    t = f.index.tz_convert(tz)
    x = f[["ghi", "dni", "dhi", "poa_global", "temp_air", "wind_speed", "elevation", "sun_azimuth", "physics_kw"]].copy()
    doy, hour = t.dayofyear.to_numpy() / 365.25 * 2 * np.pi, (f.index.hour + f.index.minute / 60).to_numpy() / 24 * 2 * np.pi
    x["doy_sin"], x["doy_cos"], x["hour_sin"], x["hour_cos"] = np.sin(doy), np.cos(doy), np.sin(hour), np.cos(hour)
    return x[FEATURES]


def training_mask(f: pd.DataFrame, tz: str) -> tuple[pd.Series, dict]:
    """Daylight intervals with both feeds, minus suspected downtime, so outages are not learned as normal."""
    base = f.comparable & (f.elevation > 0)
    lit = base & f.alertable
    zero = lit & (f.measured_kw <= 0.01 * f.physics_kw)
    day = pd.Series(f.index.tz_convert(tz).date, index=f.index)
    sums = f[lit].groupby(day[lit])[["measured_kw", "physics_kw"]].sum()
    low_days = set(sums.index[sums.measured_kw < 0.5 * sums.physics_kw])
    low = lit & day.isin(low_days)
    keep = base & ~zero & ~low
    return keep, {"daylight_intervals": int((f.elevation > 0).sum()), "not_comparable": int(((f.elevation > 0) & ~f.comparable).sum()),
                  "daytime_zero_output": int(zero.sum()), "days_below_half_of_physics": len(low_days),
                  "intervals_on_those_days": int(low.sum()), "used": int(keep.sum())}


def _cells(f: pd.DataFrame, pred: np.ndarray, limit: float) -> tuple[np.ndarray, np.ndarray]:
    frac = np.digitize(np.clip(pred / limit, 0, 1), FRACTION_EDGES) - 1
    kt = f.ghi.to_numpy() / np.maximum(1361 * np.cos(np.radians(f.zenith.to_numpy())), 50)
    return frac, np.clip(np.digitize(np.nan_to_num(kt), KT_EDGES) - 1, 0, 2)


def fit_band(f: pd.DataFrame, pred: np.ndarray, limit: float, level: float = LEVEL) -> dict:
    """Split-conformal residual quantiles per (expected level, clearness) cell, from calibration data only."""
    r = f.measured_kw.to_numpy() - pred
    fr, kt = _cells(f, pred, limit)
    a = (1 - level) / 2

    def q(x):
        n = len(x)
        return [float(np.quantile(x, max(0, np.floor(a * (n + 1)) / n))), float(np.quantile(x, min(1, np.ceil((1 - a) * (n + 1)) / n)))]
    cells = {"all": q(r)}
    for i in range(len(FRACTION_EDGES) - 1):
        s = fr == i
        if s.sum() >= 100:
            cells[f"{i}"] = q(r[s])
        for k in range(3):
            c = s & (kt == k)
            if c.sum() >= 100:
                cells[f"{i}-{k}"] = q(r[c])
    return cells


def apply_band(f: pd.DataFrame, pred: np.ndarray, cells: dict, limit: float) -> tuple[np.ndarray, np.ndarray]:
    fr, kt = _cells(f, np.nan_to_num(pred), limit)
    pairs = np.array([cells.get(f"{i}-{k}") or cells.get(f"{i}") or cells["all"] for i, k in zip(fr, kt)]).reshape(-1, 2)
    return np.clip(pred + pairs[:, 0], 0, limit), np.clip(pred + pairs[:, 1], 0, limit)


def window_error(f: pd.DataFrame, pred: np.ndarray, tz: str) -> dict:
    """90% range of measured/expected for totals over N consecutive calibration days (errors do not average out freely)."""
    d = pd.DataFrame({"m": f.measured_kw.to_numpy(), "p": pred}, index=f.index)
    g = d.groupby(pd.DatetimeIndex(f.index.tz_convert(tz).tz_localize(None)).normalize())
    size = g.size()
    typical = size.rolling(31, center=True, min_periods=1).median()
    # A continuous calendar: a missing or half-observed day stays missing, so 7 rows always means 7 consecutive dates.
    day = g.sum().where(size >= MIN_DAY_COVERAGE * typical).reindex(pd.date_range(size.index.min(), size.index.max(), freq="D"))
    out = {}
    for n in (1, 3, 7, 14, 30, 60):
        if len(day) >= n + 20:
            s = day.rolling(n, min_periods=n).sum().dropna()
            if len(s) < 20:                      # long windows rarely have no gap at all: allow up to 10% missing dates, scaled per date
                s = day.rolling(n, min_periods=int(np.ceil(0.9 * n))).mean().dropna()
            if len(s) < 20:
                continue
            r = (s.m / s.p.where(s.p > 0)).dropna()
            out[str(n)] = [float(r.quantile(.05)), float(r.quantile(.95))]
    return out


def total_range(total: float, days: int, table: dict | None) -> list[float] | None:
    if not table:
        return None
    key = max((k for k in table if int(k) <= max(days, 1)), key=int, default=None)
    return None if key is None else [total * table[key][0], total * table[key][1]]


def metrics(measured: np.ndarray, pred: np.ndarray, lo=None, hi=None) -> dict:
    e = pred - measured
    out = {"n": len(e), "mae_kw": float(np.abs(e).mean()), "rmse_kw": float(np.sqrt((e ** 2).mean())), "bias_kw": float(e.mean()),
           "mean_measured_kw": float(measured.mean())}
    if lo is not None:
        out["coverage_pct"] = float(((measured >= lo - 1e-9) & (measured <= hi + 1e-9)).mean() * 100)
        out["mean_band_width_kw"] = float((hi - lo).mean())
    return out


def default_split(days: int) -> tuple[int, int, int]:
    """Training, validation, calibration, test: 50, 12.5, 12.5 and 25 percent of the record, in time order."""
    return int(days * 0.5), int(days * 0.625), int(days * 0.75)


def train(f: pd.DataFrame, tz: str, limit: float, split: dict) -> dict:
    """split: local dates train_start, train_end, val_end, cal_end, test_end (ends exclusive). Ranges use val_end to cal_end only."""
    b = {k: pd.Timestamp(v, tz=tz).tz_convert("UTC") for k, v in split.items()}
    tr = f[(f.index >= b["train_start"]) & (f.index < b["train_end"])]
    ca = f[(f.index >= b.get("val_end", b["train_end"])) & (f.index < b["cal_end"])]
    k_tr, ex_tr = training_mask(tr, tz)
    k_ca, ex_ca = training_mask(ca, tz)
    days = lambda x: len(set(x.index.tz_convert(tz).date))
    tr, ca = tr[k_tr], ca[k_ca]
    if days(tr) < MIN_TRAIN_DAYS or days(ca) < MIN_CALIBRATION_DAYS:
        raise InsufficientData(f"The learned model needs at least {MIN_TRAIN_DAYS} usable training days and {MIN_CALIBRATION_DAYS} calibration days. "
                               f"This plant has {days(tr)} and {days(ca)}.")
    model = HistGradientBoostingRegressor(loss="squared_error", learning_rate=0.06, max_iter=300, max_leaf_nodes=31, min_samples_leaf=60,
                                          l2_regularization=1.0, early_stopping=False, random_state=SEED)
    model.fit(features(tr, tz), tr.measured_kw - tr.physics_kw)
    pred = predict(model, ca, tz, limit)
    phys = ca.physics_kw.to_numpy()
    return {"model": model, "band_ml": fit_band(ca, pred, limit), "band_physics": fit_band(ca, phys, limit),
            "window_ml": window_error(ca, pred, tz), "window_physics": window_error(ca, phys, tz),
            "exclusions": {"train": ex_tr, "calibration": ex_ca}}


class InsufficientData(ValueError):
    pass


def predict(model, f: pd.DataFrame, tz: str, limit: float) -> np.ndarray:
    out = np.full(len(f), np.nan)
    ok = f.physics_kw.notna().to_numpy()
    if ok.any():
        out[ok] = np.clip(f.physics_kw[ok] + model.predict(features(f[ok], tz)), 0, limit)
    out[ok & (f.elevation <= 0).to_numpy()] = 0.0
    return out

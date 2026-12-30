"""Forecasting: a retrospective benchmark by horizon, and real forward forecasts from a weather-forecast provider."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pvlib

from . import providers, zoo
from .pipelines import SOURCES, assemble, plane_of_array, power

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
L = 48


def clear_sky_power(site, index, temp: float = 20.0) -> np.ndarray:
    """Physics power under a cloudless sky (Haurwitz). Known in advance for any future hour."""
    from .pipelines import geometry
    g = geometry(site, index)
    ghi = pvlib.clearsky.haurwitz(pd.Series(90 - g.elevation.to_numpy(), index))["ghi"].to_numpy()
    return power(site, plane_of_array(site, index, ghi).poa, np.full(len(index), temp), np.full(len(index), 2.0)).ac_kw.to_numpy()


def _table(c) -> pd.DataFrame:
    f = c.f.asfreq("h")
    x = pd.DataFrame({"y": f.actual_ac_kw / c.limit}, index=f.index)
    x["ok"] = x.y.notna().astype(float)
    x["cs"] = clear_sky_power(c.site, f.index) / c.limit
    x["w"] = f.physics_nsrdb.fillna(0) / c.limit          # satellite-weather power: past values are known, future ones are not
    x["t"] = f.nsrdb_temp_c.fillna(15) / 40
    h = (f.index.hour.to_numpy() + .5) / 24 * 2 * np.pi
    x["hs"], x["hc"] = np.sin(h), np.cos(h)
    return x


PAST, KNOWN = ["y0", "ok", "cs", "w", "t"], ["cs", "hs", "hc"]
HORIZONS = (1, 6, 12, 24, 48, 72, 168)
HMAX, HISTORY = max(HORIZONS), 168
LABEL = {"lstm": "LSTM", "gru": "GRU", "tcn": "Temporal convolution", "transformer": "Temporal transformer (small)", "tft": "Temporal Fusion Transformer"}
ORACLE = "observed future weather (oracle, not a forecast)"


def bounds(index: pd.DatetimeIndex, a: str, b: str, tz: str) -> tuple[int, int]:
    """Row numbers of a half-open period [a, b)."""
    return tuple(int(index.searchsorted(pd.Timestamp(k, tz=tz).tz_convert("UTC"))) for k in (a, b))


def origins(index: pd.DatetimeIndex, period: tuple[str, str], tz: str, horizon: int, step: int = 6) -> np.ndarray:
    """Issue times whose every target o ... o + horizon - 1 lies inside the period. History before the period may be used; targets after it may not."""
    i0, i1 = bounds(index, *period, tz)
    o = np.arange(i0, i1, step)
    return o[(o >= HISTORY) & (o + horizon - 1 < i1)]


def _windows(x: pd.DataFrame, o: np.ndarray, oracle: bool, h: int = HMAX):
    """Inputs use only hours before each origin, plus sun position and clock ahead of it. Targets beyond the table are masked out."""
    v = x.assign(y0=x.y.fillna(0))
    P, K = (v[k].to_numpy(np.float32) for k in (PAST, KNOWN + (["w", "t"] if oracle else [])))
    f = np.minimum(o[:, None] + np.arange(h), len(x) - 1)
    inside = o[:, None] + np.arange(h) < len(x)
    y = x.y.to_numpy(np.float32)[f]
    return P[o[:, None] + np.arange(-L, 0)], K[f], np.nan_to_num(y), (np.isfinite(y) & inside & (K[f][..., 0] > .02)).astype(np.float32)


def _lag_rows(x: pd.DataFrame, o: np.ndarray, horizons) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compact features for tree models: recent output as a share of cloudless output, plus what is known about the target hour."""
    y, cs = x.y.to_numpy(), x.cs.to_numpy()
    cy, cc = np.r_[0, np.nancumsum(np.where(np.isfinite(y), y, 0))], np.r_[0, np.cumsum(np.where(np.isfinite(y), cs, 0))]
    ratio = lambda k: (cy[o] - cy[o - k]) / np.maximum(cc[o] - cc[o - k], .3)
    X, Y, W = [], [], []
    for h in horizons:
        j = np.minimum(o + h - 1, len(y) - 1)
        lag = o + h - 1 - 24 * int(np.ceil(h / 24))                 # newest reading at the same hour that already exists at the origin
        X.append(np.c_[np.full(len(o), h), cs[j], x.hs.to_numpy()[j], x.hc.to_numpy()[j], ratio(6), ratio(24), ratio(72), ratio(168), np.nan_to_num(y[lag], nan=-1), np.nan_to_num(y[o - 1], nan=-1), x.t.to_numpy()[o - 1]])
        Y.append(np.where(o + h - 1 < len(y), y[j], np.nan))
        W.append(cs[j] > .02)
    return np.vstack(X), np.concatenate(Y), np.concatenate(W)


def baselines(x: pd.DataFrame, o: np.ndarray) -> dict[str, np.ndarray]:
    """Reference forecasts for 168 leads. A missing past reading stays missing; it is never turned into a zero."""
    y, cs = x.y.to_numpy(), x.cs.to_numpy()
    lead = np.arange(HMAX)
    j = np.minimum(o[:, None] + lead, len(y) - 1)
    lit = np.where((cs > .05) & np.isfinite(y), np.arange(len(y)), -1)
    last = np.maximum.accumulate(lit)[o - 1]                        # most recent daylight reading, not older than three days
    share = np.where((last >= 0) & (o - last <= 72), y[last] / np.maximum(cs[last], .05), np.nan)
    same = o[:, None] + lead - 24 * (lead // 24 + 1)
    return {"Persistence": np.clip(share, 0, 1.2)[:, None] * cs[j], "Same hour yesterday": y[same], "Same hour last week": y[o[:, None] + lead - 168]}


def benchmark(c, nets: bool = True, epochs: int = 12, tick=None, kinds=("lstm", "gru", "tcn", "transformer", "tft"), oracle_for=("lstm", "gru", "transformer"), seeds=(zoo.SEED,)) -> dict:
    """Every model is scored on the same origins and the same target hours. No target leaves its period."""
    from xgboost import XGBRegressor

    from .evalstats import block_bootstrap
    x, tz, sp = _table(c), c.tz, c.split
    y, cs = x.y.to_numpy(), x.cs.to_numpy()
    out = {"origins_every_hours": 6, "history_hours": L, "horizons": list(HORIZONS), "scores": {}, "exact": {}, "origins": {}, "daylight_only": True, "nrmse_denominator_kw": c.limit, "seeds": list(seeds),
           "window_definition": "window h: mean error over all leads 1 to h. exact h: error at lead h only."}
    parts = {k: sp[k] for k in ("test", "unseen")}
    org = {k: origins(x.index, v, tz, 1) for k, v in parts.items()}
    P = {k: {n: (p, "baseline", "none") for n, p in baselines(x, o).items()} for k, o in org.items()}
    ot = origins(x.index, sp["train"], tz, HMAX, 5)
    X, Y, W = _lag_rows(x, ot, [1, 2, 3, 6, 9, 12, 18, 24, 36, 48, 60, 72, 96, 120, 144, 168])
    ok = np.isfinite(Y) & W
    xgb = XGBRegressor(n_estimators=300, max_depth=6, learning_rate=.05, min_child_weight=20, subsample=.8, n_jobs=zoo.THREADS, random_state=zoo.SEED, tree_method="hist").fit(X[ok], Y[ok])
    for k, o in org.items():
        P[k]["XGBoost on recent output"] = (np.stack([xgb.predict(_lag_rows(x, o, [h])[0]) for h in range(1, HMAX + 1)], 1), "machine learning", "none")
    if nets:
        from .nets import TFT, sequence_predict, train_sequence
        curves, tft = {}, {}
        static = (c.site.dc_kwp / c.limit, c.site.tilt / 90, c.site.latitude / 90)
        todo = [(n, False, sd) for n in kinds for sd in seeds] + [(n, True, seeds[0]) for n in oracle_for if n in kinds]
        for i, (n, orc, sd) in enumerate(todo):
            tr, va = _windows(x, ot, orc), _windows(x, origins(x.index, sp["validation"], tz, HMAX), orc)
            m, hist = train_sequence(n, *tr, *va, epochs=6 if n == "tft" else epochs, seed=sd, static=static)
            name = LABEL[n] + (" with future weather" if orc else "") + (f" (seed {sd})" if sd != seeds[0] else "")
            curves[name] = hist
            for k, o in org.items():
                w = _windows(x, o, orc)
                p = sequence_predict(m, w[0], w[1], quantiles=True)
                if isinstance(m, TFT):
                    if sd == seeds[0]:
                        f = np.minimum(o[:, None] + np.arange(24), len(y) - 1)
                        use = (o + 23 < bounds(x.index, *parts[k], tz)[1])[:, None] & np.isfinite(y[f]) & (cs[f] > .02)
                        tft[k] = {"nominal_pct": 80, "coverage_pct": float(((y[f] >= p[:, :24, 0]) & (y[f] <= p[:, :24, 2]))[use].mean() * 100), "mean_width_kw": float((p[:, :24, 2] - p[:, :24, 0])[use].mean() * c.limit)}
                    p = p[..., 1]
                P[k][name] = (p, "deep learning", ORACLE if orc else "none")
            if tick:
                tick(i + 1, len(todo), name)
        out["training_curves"], out["tft_interval"] = curves, tft
    for k, o in org.items():
        i1 = bounds(x.index, *parts[k], tz)[1]
        t = np.where(o[:, None] + np.arange(HMAX) < len(y), y[np.minimum(o[:, None] + np.arange(HMAX), len(y) - 1)], np.nan)
        lit = cs[np.minimum(o[:, None] + np.arange(HMAX), len(y) - 1)] > .02
        good = np.isfinite(t) & lit
        same = good & np.all([np.isfinite(p) for p, _, _ in P[k].values()], axis=0)
        day = x.index[o].tz_convert(tz).strftime("%Y-%m-%d").to_numpy()
        for h in HORIZONS:
            use = o + h - 1 < i1
            last_target = x.index[int(o[use].max()) + h - 1]
            out["origins"].setdefault(k, {})[str(h)] = {"origins": int(use.sum()), "first_origin": x.index[int(o[use].min())].isoformat(), "last_origin": x.index[int(o[use].max())].isoformat(), "last_target": last_target.isoformat(), "period_end": pd.Timestamp(parts[k][1], tz=tz).tz_convert("UTC").isoformat(),
                                                         "targets_with_reading": int(good[use][:, :h].sum()), "targets_scored": int(same[use][:, :h].sum())}
            for where, sl in (("scores", slice(0, h)), ("exact", slice(h - 1, h))):
                mk = same[use][:, sl]
                if mk.sum() < 30:
                    continue
                rows, dd = [], np.repeat(day[use], mk.sum(1))
                err = {n: (np.clip(p[use][:, sl], 0, 1)[mk] - t[use][:, sl][mk]) * c.limit for n, (p, _, _) in P[k].items()}
                ref = "Same hour yesterday" if h < 168 else "Same hour last week"
                for n, (_, g, wx) in P[k].items():
                    e = err[n]
                    r = {"model": n, "group": g, "weather": wx, "mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean())), "bias": float(e.mean()), "n": len(e), "skill_vs_naive_pct": (1 - float(np.abs(e).mean()) / float(np.abs(err[ref]).mean())) * 100}
                    if where == "scores" and h in (24, 168) and n != ref:
                        b = block_bootstrap(np.abs(e), np.abs(err[ref]), dd, period=parts[k], n=1000)
                        r["versus_naive"] = {q: b[q] for q in ("difference", "ci", "p_value")}
                    rows.append(r)
                out[where].setdefault(k, {})[str(h)] = rows
    out["note"] = "Rows marked as oracle were given weather that nobody could have known in advance. They show the most a perfect weather forecast could add. Past satellite values are assumed to be available at once; the real archive arrives later."
    return out


def fetch_weather(lat: float, lon: float, days: int = 7, client=None) -> tuple[pd.DataFrame, str]:
    """Hourly forecast, relabelled from hour end to hour start. A reply without irradiance values is an error, even with status 200."""
    v = {"shortwave_radiation": "ghi", "direct_normal_irradiance": "dni", "diffuse_radiation": "dhi", "temperature_2m": "temp", "wind_speed_10m": "wind"}
    j, _ = providers.get_json(FORECAST_URL, {"latitude": round(lat, 4), "longitude": round(lon, 4), "hourly": ",".join(v), "forecast_days": days, "timezone": "GMT", "wind_speed_unit": "ms"}, client=client)
    try:
        d = pd.DataFrame({n: j["hourly"][k] for k, n in v.items()}, index=pd.to_datetime(j["hourly"]["time"], utc=True), dtype=float)
    except (KeyError, TypeError, ValueError) as e:
        raise providers.ProviderError("bad_response", "The forecast reply did not have the documented fields.", False) from e
    if d.ghi.notna().sum() < 12:
        raise providers.ProviderError("no_data", "The provider answered, but every irradiance value was empty.", False)
    d[["temp", "wind"]] = (d[["temp", "wind"]] + d[["temp", "wind"]].shift(1)) / 2
    d.index = (d.index - pd.Timedelta("1h")).as_unit("ns")
    return d.dropna(), "Open-Meteo weather forecast"


def forward(site, tz: str, wx: pd.DataFrame, model=None, bands: dict | None = None, spec=None) -> pd.DataFrame:
    """Forecast weather -> NSRDB-style inputs -> physics and, where a model exists, the hybrid correction."""
    ix = wx.index
    d = pd.DataFrame(index=ix)
    for c in ("ghi", "dni", "dhi"):
        d[f"nsrdb_{c}_wm2"] = wx[c]
    from .pipelines import geometry
    d["nsrdb_clearsky_ghi_wm2"] = pvlib.clearsky.haurwitz(pd.Series(90 - geometry(site, ix).elevation.to_numpy(), ix))["ghi"].to_numpy()
    d["nsrdb_temp_c"], d["nsrdb_wind_ms"] = wx.temp, wx.wind
    for c in ("ground_poa_wm2", "ground_temp_c", "ground_wind_ms", "nasa_ghi_wh_m2", "merra2_temp_c", "merra2_wind_2m_ms", "actual_ac_kw"):
        d[c] = np.nan
    f = zoo.add_features(assemble(site, d), tz)
    out = pd.DataFrame({"physics_kw": f.physics_nsrdb, "ghi": wx.ghi, "poa": f.poa_nsrdb, "temp_c": wx.temp, "wind_ms": wx.wind, "elevation": f.elevation}, index=ix)
    if model is not None:
        p = np.where(f.lit, model.predict(f), 0.0)
        out["forecast_kw"] = p
        for lv in ("0.8", "0.9", "0.95"):
            lo, hi = zoo.interval(p, bands[lv], site.ac_limit_kw)
            out[f"lo{lv}"], out[f"hi{lv}"] = np.where(f.lit, lo, 0), np.where(f.lit, hi, 0)
        f["contrib_ok"] = True
    else:
        out["forecast_kw"] = out.physics_kw
    out.attrs["frame"] = f
    return out


__all__ = ["SOURCES"]

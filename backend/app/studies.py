"""The research experiments. Each function takes a prepared Context and returns plain JSON-ready results with no hidden state."""
from __future__ import annotations

import io
import pickle
import time
import tracemalloc
from functools import cached_property

import numpy as np
import pandas as pd
from scipy import stats

from . import evalstats, hourly, zoo
from .evalstats import InsufficientData
from .pipelines import SOURCE_NAMES, SOURCES, Site, assemble, power, run, source_poa

LEVELS = (0.8, 0.9, 0.95)
SEEDS = (zoo.SEED, 1, 2, 3, 4)          # fixed in advance; protocol 1 used the first three
STOCHASTIC = zoo.STOCHASTIC
# Fixed in docs/RESEARCH_PROTOCOL.md (version 2) before any 2024 or 2025 measurement was opened.
TOLERANCE_PCT = 2.0
CHOSEN = {"ground": "hybrid_forest", "nasa": "physics_mlp", "nsrdb": "physics_mlp"}
CHOSEN_LIGHT = {s: "hybrid_xgboost" for s in SOURCES}      # used by the application: exact TreeSHAP and no PyTorch needed


class Context:
    """2019-2022 plus the unseen 2023 months, with geometry, physics and features. Models are fitted once and reused."""

    def __init__(self, site: Site, data: pd.DataFrame, tz: str = hourly.TZ, unseen: pd.DataFrame | None = None, split: dict | None = None, exclusion: str = "neutral"):
        self.site, self.tz, self.limit, self.split, self.exclusion = site, tz, site.ac_limit_kw, split or zoo.SPLIT, exclusion
        d = data if unseen is None else pd.concat([data, unseen])
        self.f = zoo.add_features(assemble(site, d), tz)
        self.f["down"] = zoo.downtime(self.f, tz, self.limit, exclusion)
        self.pairs = self.f[zoo.paired(self.f)]
        self._fits: dict = {}
        self._out: dict = {}

    def part(self, name, clean=False, strict=False) -> pd.DataFrame:
        a, b = self.split[name] if isinstance(name, str) else name
        d = zoo.period(self.pairs, (a, b), self.tz)
        if clean:
            d = d[~d.down]
        return d[~d.nsrdb_flagged] if strict else d

    @cached_property
    def night(self):
        return zoo.period(self.f[self.f.matched & (self.f.elevation < -5)], self.split["train"], self.tz)

    def fit(self, name, source, seed=zoo.SEED, drop=(), strict=False, params=None) -> zoo.Fitted:
        key = (name, source, seed, tuple(drop), strict, tuple(sorted((params or {}).items())))
        if key not in self._fits:
            self._fits[key] = zoo.fit(name, source, self.part("train", True, strict), self.part("validation", True, strict), self.limit, params, seed, tuple(drop), self.night if name == "physics_mlp" else None)
        return self._fits[key]

    def predictions(self, name, source, part, seeds=None, drop=(), strict=False, raw=False) -> np.ndarray:
        """Predictions of every seed (seeds x hours). Large forests are not kept in memory, only what they predict."""
        seeds = tuple(seeds or (SEEDS if name in STOCHASTIC else SEEDS[:1]))
        rows = []
        for sd in seeds:
            key = (name, source, sd, tuple(drop), strict)
            if key not in self._out:
                kept = key + ((),) in self._fits
                m = self.fit(name, source, sd, drop, strict)
                self._out[key] = {k: (m.predict(d), m.raw(d) if len(d) else np.array([])) for k in self.split if k != "train" for d in (self.part(k),)} | {"seconds": m.info.get("train_seconds", 0.0), "epochs": m.info.get("epochs")}
                if not kept and ("forest" in name or "trees" in name):
                    self._fits.pop(key + ((),), None)
            rows.append(self._out[key][part][1 if raw else 0])
        return np.stack(rows)

    def losses(self, name, source, part, seeds=None, **kw) -> np.ndarray:
        """Absolute error of every seed (seeds x hours)."""
        return np.abs(self.predictions(name, source, part, seeds, **kw) - self.part(part).actual_ac_kw.to_numpy())

    def bootstrap(self, a, b, part, d=None, **kw) -> dict:
        """Paired calendar-block bootstrap inside the stated period."""
        return zoo.block_bootstrap(a, b, self.day(self.part(part) if d is None else d), period=self.split[part], **kw)

    def coverage(self, part) -> pd.DataFrame:
        """One row for every calendar day of the period, including days without any observation."""
        a, b = self.split[part] if isinstance(part, str) else part
        f = zoo.period(self.f, (a, b), self.tz)
        lit = f[f.elevation > zoo.DAYLIGHT]
        day = lit.index.tz_convert(self.tz).strftime("%Y-%m-%d")
        t = pd.DataFrame({"expected": np.ones(len(lit), int), "meter": lit.actual_ac_kw.notna().astype(int), "ground": lit[["ground_poa_wm2", "ground_temp_c", "ground_wind_ms"]].notna().all(axis=1).astype(int), "nasa": lit.nasa_ghi_wh_m2.notna().astype(int),
                          "nsrdb": lit.nsrdb_ghi_wm2.notna().astype(int), "matched": lit.matched.astype(int), "strict": (lit.matched & ~lit.nsrdb_flagged).astype(int)}).groupby(np.asarray(day)).sum()
        t = t.reindex(pd.date_range(a, pd.Timestamp(b) - pd.Timedelta("1D"), freq="D").strftime("%Y-%m-%d"), fill_value=0)
        t["coverage_pct"] = np.where(t.expected > 0, t.matched / t.expected.clip(lower=1) * 100, 0.0)
        t["complete"] = (t.expected > 0) & (t.matched == t.expected)
        return t

    def cohort(self, part, name="all") -> np.ndarray:
        """Row mask on part(part): all, strict, complete, cov90 or cov80."""
        d = self.part(part)
        if name == "all":
            return np.ones(len(d), bool)
        if name == "strict":
            return ~d.nsrdb_flagged.to_numpy(bool)
        t = self.coverage(part)
        ok = t.index[t.complete] if name == "complete" else t.index[t.coverage_pct >= {"cov90": 90, "cov80": 80}[name]]
        return np.isin(self.day(d), ok)

    def day(self, d):
        return d.index.tz_convert(self.tz).strftime("%Y-%m-%d").to_numpy()

    def score(self, model, d):
        return zoo.metrics(d.actual_ac_kw, model.predict(d), self.limit)

    def bands(self, model: zoo.Fitted) -> dict:
        c = self.part("calibration", True)
        p = model.predict(c)
        return {str(lv): zoo.conformal(c.actual_ac_kw, p, lv, zoo.output_band(p, self.limit)) for lv in LEVELS}


def _season(m):
    return np.select([np.isin(m, [12, 1, 2]), np.isin(m, [3, 4, 5]), np.isin(m, [6, 7, 8])], ["Winter", "Spring", "Summer"], "Autumn")


def conditions(c: Context, d: pd.DataFrame) -> dict[str, np.ndarray]:
    """Condition labels from ground sensors, so that a satellite's own error does not decide its bin."""
    m = d.index.tz_convert(c.tz).month.to_numpy()
    return {"season": _season(m), "month": np.char.zfill(m.astype(str), 2),
            "irradiance": pd.cut(d.ground_poa_wm2, [-1, 200, 500, 800, 2000], labels=["0-200 W/m2", "200-500 W/m2", "500-800 W/m2", "over 800 W/m2"]).astype(str).to_numpy(),
            "temperature": pd.cut(d.ground_temp_c, [-50, 10, 20, 30, 60], labels=["under 10 C", "10-20 C", "20-30 C", "over 30 C"]).astype(str).to_numpy(),
            "sky": pd.cut(d.kc_nsrdb, [-1, .5, .9, 2], labels=["cloudy", "partly cloudy", "clear"]).astype(str).to_numpy()}


def _err(y, p):
    e = np.asarray(p, float) - np.asarray(y, float)
    return {"n": len(e), "mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean())), "bias": float(e.mean()), "correlation": float(np.corrcoef(y, p)[0, 1]) if len(e) > 2 else None}


def e01_sources(c: Context) -> dict:
    """Plane-of-array irradiance from NASA and NSRDB against the ground sensor (W/m2)."""
    d = c.pairs
    cond, yr = conditions(c, d), d.index.tz_convert(c.tz).year.to_numpy()
    out = {"unit": "W/m2", "quantity": "plane-of-array irradiance, hourly mean", "sources": {}}
    for s in ("nasa", "nsrdb"):
        p, y = d[f"poa_{s}"].to_numpy(), d.ground_poa_wm2.to_numpy()
        out["sources"][s] = {"overall": _err(y, p), "by_year": {str(k): _err(y[yr == k], p[yr == k]) for k in np.unique(yr)},
                             **{f"by_{k}": {g: _err(y[v == g], p[v == g]) for g in np.unique(v)} for k, v in cond.items() if k != "month"}}
    a, b = (np.abs(d[f"poa_{s}"] - d.ground_poa_wm2).to_numpy() for s in ("nasa", "nsrdb"))
    out["nasa_minus_nsrdb"] = zoo.block_bootstrap(a, b, c.day(d), period=(c.split["train"][0], c.split["unseen"][1]))
    out["note"] = "Horizontal NASA and NSRDB values were converted to the 25 degree plane first. The ground sensor has no published calibration record, so differences are not all satellite error."
    return out


def e02_physics(c: Context) -> dict:
    """Irradiance source and meteorology source separated (A-E), then model-choice sensitivity."""
    combos = {"A": ("ground", "ground"), "B": ("nasa", "ground"), "C": ("nsrdb", "ground"), "D": ("nasa", "nasa"), "E": ("nsrdb", "nsrdb")}
    out = {"combinations": {}, "sensitivity": {}}
    for part in ("test", "unseen"):
        d = c.part(part)
        for k, (irr, met) in combos.items():
            out["combinations"].setdefault(k, {"irradiance": SOURCE_NAMES[irr], "meteorology": SOURCE_NAMES[met]})[part] = zoo.metrics(d.actual_ac_kw, run(c.site, d, irr, met).ac_kw, c.limit)
    v = c.part("validation")
    y = v.actual_ac_kw
    sens = out["sensitivity"]
    sens["period"] = "validation (January to June 2021), so that test data does not guide the choice"
    sens["transposition"] = {t: {s: zoo.metrics(y, run(c.site.but(transposition=t), v, s).ac_kw, c.limit)["mae"] for s in ("nasa", "nsrdb")} for t in ("isotropic", "haydavies", "perez")}
    sens["decomposition"] = {t: zoo.metrics(y, run(c.site.but(decomposition=t), v, "nasa").ac_kw, c.limit)["mae"] for t in ("erbs", "disc", "dirint")}
    sens["cell_temperature"] = {t: {s: zoo.metrics(y, run(c.site.but(cell_model=t), v, s).ac_kw, c.limit)["mae"] for s in SOURCES} for t in ("sapm", "faiman", "pvsyst")}
    sens["ac_limit_kw"] = {str(k): {s: zoo.metrics(y, run(c.site.but(ac_limit_kw=k), v, s).ac_kw, c.limit)["mae"] for s in SOURCES} for k in (662.4, 706.0, 720.0)}
    return out


COHORTS = {"all": "All matched daylight hours", "strict": "Without provider-filled samples", "complete": "Complete days only", "cov90": "Days with at least 90% coverage", "cov80": "Days with at least 80% coverage"}


def coverage_summary(c: Context, part) -> dict:
    t = c.coverage(part)
    m = pd.DatetimeIndex(pd.to_datetime(t.index)).month.to_numpy()
    s = t.groupby(_season(m))[["expected", "matched"]].sum()
    return {"calendar_days": len(t), "complete_days": int(t.complete.sum()), "partial_days": int(((t.matched > 0) & ~t.complete).sum()), "days_without_match": int((t.matched == 0).sum()), "daylight_hours": int(t.expected.sum()), "matched_hours": int(t.matched.sum()), "strict_hours": int(t.strict.sum()),
            "hours_excluded": int((t.expected - t.matched).sum()), "coverage_pct": float(t.matched.sum() / max(t.expected.sum(), 1) * 100), "by_season_pct": {k: float(r.matched / max(r.expected, 1) * 100) for k, r in s.iterrows()}, "missing_by_source_hours": {k: int((t.expected - t[k]).sum()) for k in ("meter", "ground", "nasa", "nsrdb")}}


def summarize(c: Context, name, source, part, seeds=None, mask=None, **kw) -> dict:
    """Metrics of the primary estimand (mean over seeds), with single-seed and ensemble values kept apart."""
    d, p = c.part(part), c.predictions(name, source, part, seeds, **kw)
    if mask is not None:
        d, p = d[mask], p[:, mask]
    y = d.actual_ac_kw.to_numpy()
    each = [zoo.metrics(y, x, c.limit) for x in p]
    out = {k: (None if each[0][k] is None else float(np.mean([e[k] for e in each]))) for k in each[0]}
    maes = [e["mae"] for e in each]
    out |= {"mae_seed_sd": float(np.std(maes, ddof=1)) if len(maes) > 1 else None, "single_seed_mae": maes[0], "seed_maes": maes, "ensemble": {k: zoo.metrics(y, p.mean(0), c.limit)[k] for k in ("mae", "rmse", "bias", "r2")} if len(maes) > 1 else None}
    raw = c.predictions(name, source, part, seeds, raw=True, **kw)
    raw = raw if mask is None else raw[:, mask]
    out["outside_limits_before_clipping_pct"] = float(((raw < 0) | (raw > c.limit)).mean() * 100)
    return out


def _versus(c, a, b, part, **kw) -> dict:
    d = c.part(part)
    r = c.bootstrap(a, b, part, **kw)
    r["effect_size_daily"] = evalstats.effect_size(a, b, c.day(d))
    return r


def e03_04_models(c: Context, names=None, seeds=SEEDS, tick=None) -> dict:
    """Every model on identical hours for each source. Means, intervals and rankings all use the same per-hour loss averaged over the seeds."""
    names = [n for n in (names or zoo.NAMES) if zoo.available(n)]
    rows, best = [], {}
    for i, n in enumerate(names):
        for s in SOURCES:
            sd = seeds if n in STOCHASTIC else seeds[:1]
            row = {"model": n, "name": zoo.NAMES[n], "family": zoo.FAMILY[n], "source": s, "seeds": len(sd)}
            for k in ("validation", "test", "unseen"):
                row[k] = summarize(c, n, s, k, sd)
            row["train_seconds"] = float(np.mean([c._out[(n, s, x, (), False)]["seconds"] for x in sd]))
            for k in ("test", "unseen"):
                row[k]["versus_physics"] = _versus(c, c.losses(n, s, k, sd), c.losses("physics", s, k), k) if n != "physics" else None
            rows.append(row)
        if tick:
            tick(i + 1, len(names), zoo.NAMES[n])
    for s in SOURCES:
        best[s] = min((r for r in rows if r["source"] == s), key=lambda r: r["validation"]["mae"])["model"]
        for k in ("test", "unseen"):                 # one family of comparisons per source and period
            fam = {r["model"]: r[k]["versus_physics"]["p_value"] for r in rows if r["source"] == s and r[k]["versus_physics"]}
            for m, v in evalstats.holm(fam).items():
                next(r for r in rows if r["model"] == m and r["source"] == s)[k]["versus_physics"]["p_holm"] = v
    pairs = {}
    for a, b, why in (("hybrid_xgboost", "xgboost", "Does adding physics help XGBoost?"), ("hybrid_forest", "forest", "Does adding physics help a random forest?"), ("hybrid_ridge", "ridge", "Does adding physics help ridge regression?"), ("hybrid_lightgbm", "lightgbm", "Does adding physics help LightGBM?"),
                      ("hybrid_mlp", "mlp", "Does residual learning help the neural network?"), ("physics_mlp", "mlp", "Do physics penalties help the neural network?")):
        if a in names and b in names:
            pairs[f"{a} vs {b}"] = {"question": why, **{s: {k: _versus(c, c.losses(a, s, k), c.losses(b, s, k), k) for k in ("test", "unseen")} for s in SOURCES}}
    return {"rows": rows, "best_on_validation": best, "paired": pairs, "hours": {k: len(c.part(k)) for k in ("validation", "test", "unseen")}, "coverage": {k: coverage_summary(c, k) for k in ("test", "unseen")}, "nrmse_denominator_kw": c.limit, "seeds": list(seeds),
            "estimand": "Expected loss over random seeds: for every hour, the mean of the seeds' absolute errors. Intervals cover variation over time (7-day calendar blocks). single_seed and ensemble are different quantities."}


def daily_energy(c: Context, part, preds: dict[str, np.ndarray]) -> dict:
    """Daily energy error on complete days only. A partly observed day has no comparable daily total."""
    m = c.cohort(part, "complete")
    d = c.part(part)[m]
    if d.empty:
        raise InsufficientData("No day in this period has every daylight hour from every source.")
    day, y = c.day(d), d.actual_ac_kw.to_numpy()
    ys = pd.Series(y).groupby(day).sum()
    return {"complete_days": len(ys), "mean_daily_energy_kwh": float(ys.mean()), "mae_kwh": {k: float(np.mean([(pd.Series(x).groupby(day).sum() - ys).abs().mean() for x in np.atleast_2d(p)[:, m]])) for k, p in preds.items()}}


def substitution(c: Context, part, chosen, seeds=SEEDS, mask=None, detail=True) -> dict:
    """Non-inferiority of each satellite-only system against the ground-sensor system on one period."""
    tol = TOLERANCE_PCT / 100 * c.limit
    m = np.ones(len(c.part(part)), bool) if mask is None else mask
    if m.sum() < 100:
        raise InsufficientData("Fewer than 100 matched hours are left in this cohort.")
    d = c.part(part)[m]
    g, out = c.losses(chosen["ground"], "ground", part, seeds)[:, m], {}
    for s in ("nsrdb", "nasa"):
        a = c.losses(chosen[s], s, part, seeds)[:, m]
        b = c.bootstrap(a, g, part, d)
        r = {"ground_mae": float(g.mean()), "satellite_mae": float(a.mean()), "extra_error": b, **evalstats.non_inferiority(b, tol)}
        if detail:
            ens = lambda n, q: np.abs(c.predictions(n, q, part, seeds)[:, m].mean(0) - d.actual_ac_kw.to_numpy())
            r |= {"including_seed_variation": c.bootstrap(a, g, part, d, seeds=True), "block_length_sensitivity": evalstats.block_sensitivity(a, g, c.day(d), c.split[part]), "single_seed": {"ground_mae": float(g[0].mean()), "satellite_mae": float(a[0].mean()), "extra_error": c.bootstrap(a[:1], g[:1], part, d)},
                  "ensemble": {"ground_mae": float(ens(chosen["ground"], "ground").mean()), "satellite_mae": float(ens(chosen[s], s).mean()), "extra_error": c.bootstrap(ens(chosen[s], s), ens(chosen["ground"], "ground"), part, d)}, "hac_test": evalstats.hac_test(a, g, c.day(d)), "effect_size_daily": evalstats.effect_size(a, g, c.day(d)),
                  "margin_sensitivity": [{"pct_of_ac_limit": q, "margin_kw": q / 100 * c.limit, "non_inferior": b["ci"][1] < q / 100 * c.limit} for q in (.5, 1, 2, 3, 5)]}
        out[s] = r
    return out


def e05_substitution(c: Context, chosen=None) -> dict:
    """Is the satellite-only system within a preset margin of the ground-sensor system?"""
    chosen = chosen or CHOSEN
    out = {"tolerance_kw": TOLERANCE_PCT / 100 * c.limit, "tolerance_pct_of_ac_limit": TOLERANCE_PCT, "models": chosen, "seeds": list(SEEDS), "results": {"nasa": {}, "nsrdb": {}}, "coverage": {}}
    for part in ("test", "unseen"):
        r = substitution(c, part, chosen)
        e = daily_energy(c, part, {s: c.predictions(chosen[s], s, part) for s in SOURCES})
        out["coverage"][part] = coverage_summary(c, part)
        for s in ("nasa", "nsrdb"):
            out["results"][s][part] = r[s] | {"daily_energy_mae_kwh": e["mae_kwh"][s], "ground_daily_energy_mae_kwh": e["mae_kwh"]["ground"], "mean_daily_energy_kwh": e["mean_daily_energy_kwh"], "complete_days": e["complete_days"]}
    f = c.f[(c.f.elevation > 0) & c.f.actual_ac_kw.notna()]
    down = f[f.down]
    out["availability"] = {"daylight_hours_with_meter": len(f), "ground_available_pct": float(f.ground_poa_wm2.notna().mean() * 100), "satellite_available_pct": float(f.nsrdb_ghi_wm2.notna().mean() * 100),
                           "downtime_hours": len(down), "ground_available_in_downtime_pct": float(down.ground_poa_wm2.notna().mean() * 100), "satellite_available_in_downtime_pct": float(down.nsrdb_ghi_wm2.notna().mean() * 100)}
    return out


def e06_ablation(c: Context) -> dict:
    """Remove one input group at a time from the hybrid XGBoost model. Five seeds, same loss for means and intervals."""
    out = {}
    for s in SOURCES:
        rows = []
        for label, name, drop in (("Full hybrid", "hybrid_xgboost", ()), ("Without physics estimate as an input", "hybrid_xgboost", ("physics",)), ("Without temperature", "hybrid_xgboost", ("temperature",)), ("Without wind", "hybrid_xgboost", ("wind",)),
                                  ("Without sun position", "hybrid_xgboost", ("geometry",)), ("Without season", "hybrid_xgboost", ("season",)), ("Without time of day", "hybrid_xgboost", ("clock",)), ("Without irradiance", "hybrid_xgboost", ("irradiance",)),
                                  ("Without irradiance and physics", "hybrid_xgboost", ("irradiance", "physics")), ("Without residual learning (direct XGBoost)", "xgboost", ()), ("Without machine learning (physics only)", "physics", ())):
            r = {"variant": label}
            for part in ("validation", "test", "unseen"):
                a = c.losses(name, s, part, drop=drop)
                r[part] = float(a.mean())
                if part != "validation" and label != "Full hybrid":
                    r[part + "_change"] = c.bootstrap(a, c.losses("hybrid_xgboost", s, part), part)
            rows.append(r)
        out[s] = rows
    return out


def e07_flags(c: Context) -> dict:
    """Do provider-filled NSRDB samples hurt? Needs flagged and unflagged hours, so a strict-quality filter cannot be combined with it."""
    out = {}
    for part in ("test", "unseen"):
        d = c.part(part)
        fl = d.nsrdb_flagged.to_numpy(bool)
        r = {"hours_all": len(d), "hours_unflagged": int((~fl).sum()), "hours_flagged": int(fl.sum())}
        if not fl.any() or fl.all():
            out[part] = r | InsufficientData("The selected period contains no flagged observations." if not fl.any() else "Every observation in the selected period is flagged.").as_dict()
            continue
        groups = {"all": np.ones(len(d), bool), "unflagged": ~fl, "flagged": fl}
        lo = {k: c.losses("hybrid_xgboost", "nsrdb", part, strict=k == "trained_on_unflagged") for k in ("trained_on_all", "trained_on_unflagged")}
        g = c.losses("hybrid_xgboost", "ground", part)
        for k, x in lo.items():
            r[k] = {n: {"n": int(m.sum()), "mae": float(x[:, m].mean())} for n, m in groups.items()}
        r["ground_model_same_hours"] = {n: {"n": int(m.sum()), "mae": float(g[:, m].mean())} for n, m in groups.items()}
        r["difference_on_common_unflagged"] = c.bootstrap(*(lo[k][:, ~fl] for k in ("trained_on_unflagged", "trained_on_all")), part, d[~fl])
        r["status"] = "ok"
        out[part] = r
    out["note"] = "Flagged hours are also cloudier or lower-sun hours, so their higher error is not all caused by filling. The ground model on the same hours shows how much is due to the hours themselves."
    return out


# ------------------------------------------------------------------ anomaly benchmark (day level)
FAULTS = ("5% loss", "10% loss", "20% loss", "30% loss", "50% loss", "complete shutdown", "intermittent", "meter reads 15% high", "ground sensor stuck at zero")
HOURS = list(range(8, 18))


def day_table(c: Context, d: pd.DataFrame, models: dict[str, zoo.Fitted]) -> pd.DataFrame:
    """Complete days as one row: measured and expected power for local hours 8-17. Hours after sunset in winter count as zero, not as missing."""
    x = d.copy()
    loc = x.index.tz_convert(c.tz)
    x["day"], x["hr"] = loc.strftime("%Y-%m-%d"), loc.hour
    for s, m in models.items():
        x[f"exp_{s}"] = m.predict(d)
    x = x[x.hr.isin(HOURS)]
    cols = ["actual_ac_kw", *[f"exp_{s}" for s in models], "ground_poa_wm2", "poa_nsrdb"]
    x = x.dropna(subset=cols)
    if x.empty:
        return pd.DataFrame(columns=pd.MultiIndex.from_product([cols, HOURS]), dtype=float)
    al = c.f.index.tz_convert(c.tz)
    lit = pd.Series((c.f.elevation > 0).to_numpy() & np.isin(al.hour, HOURS), index=al.strftime("%Y-%m-%d")).groupby(level=0).sum()
    n = x[x.elevation > 0].groupby("day").size()
    keep = n.index[n == lit.reindex(n.index)]
    t = x[x.day.isin(keep)].pivot_table(index="day", columns="hr", values=cols, aggfunc="first")
    return t.reindex(columns=pd.MultiIndex.from_product([cols, HOURS])).fillna(0.0)


def _inject(t: pd.DataFrame, fault: str, rng) -> pd.DataFrame:
    t = t.copy()
    a = t["actual_ac_kw"].to_numpy().copy()
    cols = [i for i, h in enumerate(HOURS) if 10 <= h < 16]
    if fault.endswith("loss"):
        a[:, cols] *= 1 - float(fault.split("%")[0]) / 100
    elif fault == "complete shutdown":
        a[:, cols] = 0
    elif fault == "intermittent":
        hit = rng.random((len(a), len(cols))) < .5
        a[:, cols] = np.where(hit, a[:, cols] * .2, a[:, cols])
    elif fault == "meter reads 15% high":
        a *= 1.15
    t["actual_ac_kw"] = a
    return t


class DayDetectors:
    """Every detector returns a daily score. Each threshold is the 95th percentile on normal calibration days, so all share one alarm budget."""

    def __init__(self, c: Context, budget: float = 0.05, nets: bool = True):
        from sklearn.ensemble import IsolationForest
        from sklearn.neighbors import LocalOutlierFactor
        from sklearn.preprocessing import StandardScaler
        self.c, self.budget = c, budget
        self.models = {s: c.fit("hybrid_xgboost", s) for s in SOURCES}
        tr, ca = (day_table(c, c.part(k, True), self.models) for k in ("train", "calibration"))
        va = day_table(c, c.part("validation", True), self.models)
        z = self._shape(tr)
        self.sc = StandardScaler().fit(z)
        self.iso = IsolationForest(n_estimators=300, random_state=zoo.SEED, n_jobs=zoo.THREADS).fit(self.sc.transform(z))
        self.lof = LocalOutlierFactor(30, novelty=True).fit(self.sc.transform(z))
        r = self._ratio(tr)
        self.med, self.mad = float(np.median(r)), float(np.median(np.abs(r - np.median(r))) * 1.4826)
        self.nets = {}
        if nets:
            from .nets import AutoEncoder
            self.nets = {"Autoencoder": AutoEncoder(seed=zoo.SEED).fit(z, self._shape(va)), "Self-supervised masked autoencoder": AutoEncoder(mask_rate=.3, noise=.05, seed=zoo.SEED).fit(z, self._shape(va))}
        cal = self.scores(ca)
        self.threshold = {k: float(np.quantile(v, 1 - budget)) for k, v in cal.items()}
        self.calibration_days = len(ca)

    @staticmethod
    def _ratio(t, s="nsrdb"):
        return 1 - t["actual_ac_kw"].to_numpy().sum(1) / np.maximum(t[f"exp_{s}"].to_numpy().sum(1), 1)

    @staticmethod
    def _shape(t):
        """Measured profile and measured minus satellite expectation, both as fractions of the day's expected peak."""
        e = t["exp_nsrdb"].to_numpy()
        pk = np.maximum(e.max(1, keepdims=True), 1)
        return np.hstack([t["actual_ac_kw"].to_numpy() / pk, (t["actual_ac_kw"].to_numpy() - e) / pk])

    def scores(self, t) -> dict[str, np.ndarray]:
        a, z = t["actual_ac_kw"].to_numpy(), self._shape(t)
        out = {}
        for s in SOURCES:
            out[f"Shortfall against {SOURCE_NAMES[s]} model"] = self._ratio(t, s)
        out["Robust z-score"] = np.abs(self._ratio(t) - self.med) / self.mad
        e = t["exp_nsrdb"].to_numpy()
        out["Worst three hours in a row"] = np.array([max(((x[i:i + 3].sum() - y[i:i + 3].sum()) / max(x.max() * 3, 1)) for i in range(len(HOURS) - 2)) for x, y in zip(e, a)])
        w = self.sc.transform(z)
        out["Isolation forest"], out["Local outlier factor"] = -self.iso.score_samples(w), -self.lof.score_samples(w)
        for k, m in self.nets.items():
            out[k] = m.score(z)
        g, n = t["ground_poa_wm2"].to_numpy().sum(1), t["poa_nsrdb"].to_numpy().sum(1)
        out["Ground sensor against satellite"] = np.abs(1 - g / np.maximum(n, 1))
        return out

    def flags(self, t):
        return {k: v > self.threshold[k] for k, v in self.scores(t).items()}


def wilson(k, n):
    p, z = k / max(n, 1), 1.96
    c, r = (p + z * z / (2 * n)) / (1 + z * z / n), z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [float(max(0, c - r) * 100), float(min(1, c + r) * 100)]


def e08_faults(c: Context, det: DayDetectors | None = None) -> dict:
    """Controlled faults injected into copies of held-out measured days. This measures sensitivity, not real-world fault accuracy."""
    det = det or DayDetectors(c)
    rng = np.random.default_rng(zoo.SEED)
    t = day_table(c, pd.concat([c.part("test", True), c.part("unseen", True)]), det.models)
    base = det.flags(t)
    out = {"days": len(t), "alarm_budget_pct": det.budget * 100, "calibration_days": det.calibration_days, "baseline_alert_pct": {k: float(v.mean() * 100) for k, v in base.items()}, "faults": {}}
    for ft in FAULTS:
        x = _inject(t, ft, rng)
        fl, sc = det.flags(x), det.scores(x)
        if ft == "ground sensor stuck at zero":
            key = "Ground sensor against satellite"
            x["ground_poa_wm2"] = 0.0
            fl = {key: det.flags(x)[key]}
        row = {k: {"detected_pct": float(v.mean() * 100), "ci": wilson(int(v.sum()), len(v))} for k, v in fl.items()}
        if ft != "ground sensor stuck at zero":
            s0 = det.scores(t)
            for k in row:
                u = stats.rankdata(np.r_[s0[k], sc[k]])[len(t):].sum() - len(t) * (len(t) + 1) / 2
                row[k]["roc_auc"] = float(u / len(t) ** 2)
        out["faults"][ft] = row
    # Gradual loss: 1% more each day, days until the first alarm that is not already there without the fault
    delays = {k: [] for k in base}
    for st in range(0, len(t) - 40, 10):
        w = t.iloc[st:st + 40].copy()
        w["actual_ac_kw"] = w["actual_ac_kw"].to_numpy() * (1 - np.minimum(np.arange(1, 41), 40) / 100)[:, None]
        for k, v in det.flags(w).items():
            new = np.flatnonzero(v & ~base[k][st:st + 40])
            delays[k].append(int(new[0]) + 1 if len(new) else None)
    out["gradual_1pct_per_day"] = {k: {"median_days": float(np.median([x if x is not None else 41 for x in v])), "found_pct": float(np.mean([x is not None for x in v]) * 100)} for k, v in delays.items() if k != "Ground sensor against satellite"}
    out["missing_readings"] = "Hours without a meter reading are never scored. They are listed as data gaps, so a missing reading cannot count as lost generation."
    return out


def e09_conditions(c: Context, chosen=None) -> dict:
    """Mean over seeds within weather and season groups."""
    chosen, out = chosen or CHOSEN, {}
    for part in ("test", "unseen"):
        d = c.part(part)
        cond = conditions(c, d)
        loss = {s: c.losses(chosen[s], s, part).mean(0) for s in SOURCES}
        out[part] = {k: {g: {"n": int((v == g).sum()), **{s: float(loss[s][v == g].mean()) for s in SOURCES}, "mean_measured_kw": float(d.actual_ac_kw[v == g].mean())} for g in np.unique(v)} for k, v in cond.items()}
    return out


def e10_uncertainty(c: Context, name="hybrid_xgboost") -> dict:
    """Split conformal ranges and quantile regression at 80, 90 and 95 percent, against achieved coverage."""
    from xgboost import XGBRegressor
    out = {}
    for s in SOURCES:
        m = c.fit(name, s)
        b = c.bands(m)
        cols = m.cols
        tr = c.part("train", True)
        qs = sorted({round(q, 4) for lv in LEVELS for q in ((1 - lv) / 2, 1 - (1 - lv) / 2)})
        qr = XGBRegressor(objective="reg:quantileerror", quantile_alpha=np.array(qs), n_estimators=250, max_depth=4, learning_rate=.05, min_child_weight=20, n_jobs=zoo.THREADS, random_state=zoo.SEED, tree_method="hist").fit(tr[cols].to_numpy(float), tr.actual_ac_kw.to_numpy() / c.limit)
        res = {}
        for part in ("test", "unseen"):
            d = c.part(part)
            y, p, cond = d.actual_ac_kw.to_numpy(), m.predict(d), conditions(c, d)
            q = np.sort(np.clip(qr.predict(d[cols].to_numpy(float)) * c.limit, 0, c.limit), axis=1)
            for lv in LEVELS:
                lo, hi = zoo.interval(p, b[str(lv)], c.limit)
                ql, qh = q[:, qs.index(round((1 - lv) / 2, 4))], q[:, qs.index(round(1 - (1 - lv) / 2, 4))]
                r = {}
                for k, (x, z) in {"conformal": (lo, hi), "quantile": (ql, qh)}.items():
                    inside = (y >= x - 1e-6) & (y <= z + 1e-6)
                    r[k] = {"coverage_pct": float(inside.mean() * 100), "mean_width_kw": float((z - x).mean()), "interval_score": zoo.interval_score(y, x, z, lv),
                            "by_season": {g: float(inside[cond["season"] == g].mean() * 100) for g in np.unique(cond["season"])}, "by_irradiance": {g: float(inside[cond["irradiance"] == g].mean() * 100) for g in np.unique(cond["irradiance"])}}
                res.setdefault(part, {})[str(lv)] = r
        out[s] = res
    return out


# ------------------------------------------------------------------ degradation
def daily_index(c: Context, source: str) -> pd.Series:
    """Measured energy divided by the physics expectation of one source, per day, on bright and complete days only.

    Hours where either value is near the AC limit are left out: a clipped inverter hides degradation.
    """
    f = c.f[(c.f.elevation > 10) & c.f.actual_ac_kw.notna() & ~c.f.down]
    ref = f[f"physics_{source}"]
    ok = ref.notna() & (f[f"poa_{source}"] > 300) & (ref < .95 * c.limit) & (f.actual_ac_kw < .95 * c.limit)
    f, ref = f[ok], ref[ok]
    g = pd.DataFrame({"y": f.actual_ac_kw, "e": ref}).groupby(pd.DatetimeIndex(f.index.tz_convert(c.tz).tz_localize(None)).normalize())
    s = g.sum()
    return (s.y / s.e)[g.size() >= 4]


def trend(x: pd.Series, n: int = 500, seed: int = zoo.SEED) -> dict:
    """Year-on-year median slope, Theil-Sen and Huber on monthly medians, each in % of the start level per year, with 60-day block bootstrap."""
    def yoy(v):
        s = pd.Series(v.to_numpy(), v.index)
        j = s.to_frame("b").join(pd.Series(s.to_numpy(), s.index - pd.DateOffset(years=1)).groupby(level=0).first().rename("a"), how="inner")
        return float(np.median((j.a - j.b) / j.b) * 100) if len(j) > 60 else np.nan
    m = x.resample("MS").median().dropna()
    m = m - m.groupby(m.index.month).transform("median") + m.median()
    t = (m.index - m.index[0]).days / 365.25
    ts = stats.theilslopes(m, t)
    from sklearn.linear_model import HuberRegressor
    hub = HuberRegressor().fit(np.asarray(t)[:, None], m)
    rng, blocks = np.random.default_rng(seed), np.arange(len(x)) // 60
    yo = []
    rel = x.to_frame("b").join(pd.Series(x.to_numpy(), x.index - pd.DateOffset(years=1)).groupby(level=0).first().rename("a"), how="inner")
    d, bk = ((rel.a - rel.b) / rel.b * 100).to_numpy(), np.arange(len(rel)) // 60
    groups = [d[bk == b] for b in np.unique(bk)]
    for _ in range(n):
        yo.append(np.median(np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])))
    base = float(ts[1])
    return {"year_on_year_pct": yoy(x), "year_on_year_ci": [float(np.quantile(yo, .025)), float(np.quantile(yo, .975))], "theil_sen_pct": float(ts[0] / base * 100), "theil_sen_ci": [float(ts[2] / base * 100), float(ts[3] / base * 100)],
            "huber_pct": float(hub.coef_[0] / hub.intercept_ * 100), "days": len(x), "pairs": len(rel), "blocks": len(np.unique(blocks))}


def e11_degradation(c: Context) -> dict:
    out = {}
    for s in SOURCES:
        x = daily_index(c, s)
        m = x.resample("MS").median()
        out[s] = {**trend(x), "monthly": [{"month": k.strftime("%Y-%m"), "index": None if pd.isna(v) else float(v)} for k, v in m.items()], "yearly_median": {str(y): float(v) for y, v in x.groupby(x.index.year).median().items()}}
    return {"sources": out, "note": "Soiling, cleaning, sensor drift and satellite algorithm changes all move this index. A trend here is not proof of module ageing. 2023 covers January to October."}


def e12_cost(c: Context) -> dict:
    """Measured on this computer: training time, prediction time, stored size and Python memory."""
    d, tr, va, rows = c.part("test"), c.part("train", True), c.part("validation", True), []
    for n in zoo.NAMES:
        tracemalloc.start()
        zoo.fit(n, "nsrdb", tr, va, c.limit, night=c.night if n == "physics_mlp" else None)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        t2 = time.perf_counter()
        m2 = zoo.fit(n, "nsrdb", tr, va, c.limit, night=c.night if n == "physics_mlp" else None)
        train = time.perf_counter() - t2
        lat = []
        for _ in range(5):
            t = time.perf_counter()
            m2.predict(d)
            lat.append(time.perf_counter() - t)
        buf = io.BytesIO()
        pickle.dump(m2.model, buf)
        rows.append({"model": n, "name": zoo.NAMES[n], "train_seconds": train, "predict_ms_per_1000_hours": float(np.median(lat) / len(d) * 1e6), "stored_kb": len(buf.getvalue()) / 1024 if n != "physics" else 0.0, "python_peak_mb": peak / 1e6, "training_hours": len(tr)})
    return {"rows": rows, "threads": zoo.THREADS, "gpu": False, "note": "python_peak_mb counts Python-managed memory only; native library buffers are not included."}


def e14_drift(c: Context, name="hybrid_xgboost") -> dict:
    """Would a monitoring rule have asked for retraining? ADWIN on daily error, and feature shift against training."""
    m = c.fit(name, "nsrdb")
    d = pd.concat([c.part(k, True) for k in ("validation", "calibration", "test", "unseen")])
    e = pd.Series(m.predict(d) - d.actual_ac_kw.to_numpy(), index=pd.DatetimeIndex(d.index.tz_convert(c.tz).tz_localize(None)).normalize()).groupby(level=0).mean() / c.limit
    found = []
    try:
        from river.drift import ADWIN
        ad = ADWIN(delta=0.002)
        for k, v in e.items():
            ad.update(float(v))
            if ad.drift_detected:
                found.append(k.strftime("%Y-%m-%d"))
    except ImportError:
        found = None
    tr = c.part("train", True)
    ks = {col: float(stats.ks_2samp(tr[col], c.part("unseen", True)[col]).statistic) for col in m.cols if col not in zoo.SEASON + zoo.CLOCK}
    q = e.resample("QS").agg(["mean", "std"])
    ch = zoo.fit(name, "nsrdb", pd.concat([tr, c.part("validation", True), c.part("calibration", True)]), c.part("calibration", True), c.limit)
    te = c.part("unseen")
    y = te.actual_ac_kw.to_numpy()
    return {"adwin_alarms": found, "quarterly_error_pct_of_limit": [{"quarter": k.strftime("%Y-%m"), "mean": float(r["mean"] * 100), "sd": float(r["std"] * 100)} for k, r in q.iterrows() if pd.notna(r["mean"])], "feature_shift_ks": ks,
            "challenger": {"what": "Same model retrained with 2021 added", "champion_mae": c.score(m, te)["mae"], "challenger_mae": c.score(ch, te)["mae"], "difference": zoo.block_bootstrap(np.abs(ch.predict(te) - y), np.abs(m.predict(te) - y), c.day(te))}}


def missingness(c: Context) -> dict:
    """Are the hours without a ground sensor different? Compares satellites and meter in kept and dropped daylight hours."""
    f = c.f[(c.f.elevation > 0) & (c.f.index < pd.Timestamp("2023-01-01", tz=c.tz))]
    a, b = f[f.matched], f[~f.matched]
    g = lambda d: {"hours": len(d), "nsrdb_poa_mean": float(d.poa_nsrdb.mean()), "nasa_poa_mean": float(d.poa_nasa.mean()), "meter_mean_kw": float(d.actual_ac_kw.mean()), "nsrdb_temp_mean": float(d.nsrdb_temp_c.mean()), "downtime_pct": float(d.down.mean() * 100)}
    return {"kept": g(a), "dropped": g(b)}


def timing(c: Context, path=None) -> dict:
    """Sensitivity to the meter's label convention: interval start (assumed) against interval end."""
    with hourly.open_package(path) as z:
        m = pd.read_csv(io.BytesIO(z.read("raw/2107_meter_15m_data.csv")), index_col=0, parse_dates=True).iloc[:, 0].loc["2021-01-01":"2021-06-30"]
    m.index = m.index.tz_localize(c.tz, ambiguous="NaT", nonexistent="NaT").tz_convert("UTC")
    m = m[m.index.notna()]
    v = c.part("validation", True)
    out = {}
    for label, sh in (("interval start (used)", "0min"), ("interval end", "-15min")):
        y = m.shift(freq=sh).resample("h").mean().reindex(v.index)
        k = y.notna().to_numpy()
        out[label] = {s: float(np.abs(v[f"physics_{s}"].to_numpy()[k] - y.to_numpy()[k]).mean()) for s in SOURCES}
    return out


def protocol() -> dict:
    return {"split": zoo.SPLIT, "chosen": CHOSEN, "application_models": CHOSEN_LIGHT, "tolerance_pct": TOLERANCE_PCT, "defaults": zoo.DEFAULTS, "seeds": SEEDS, "primary_metric": "mean absolute error in kW on paired daylight hours"}


def e13_forecasting(c: Context) -> dict:
    from .forecasting import benchmark
    return benchmark(c)


ALL = {"e13_forecasting": e13_forecasting, "e01_sources": e01_sources, "e02_physics": e02_physics, "e03_04_models": e03_04_models, "e05_substitution": e05_substitution, "e06_ablation": e06_ablation, "e07_flags": e07_flags, "e08_faults": e08_faults,
       "e09_conditions": e09_conditions, "e10_uncertainty": e10_uncertainty, "e11_degradation": e11_degradation, "e12_cost": e12_cost, "e14_drift": e14_drift, "missingness": missingness, "timing": timing}
__all__ = ["power", "source_poa"]
TITLES = {"e01_sources": "Irradiance of each source", "e02_physics": "Physics only, by source", "e03_04_models": "All models on all sources", "e05_substitution": "Can a satellite replace the sensor?", "e06_ablation": "Which inputs matter?", "e07_flags": "Provider-filled samples", "e08_faults": "Artificial faults", "e09_conditions": "Error by weather and season",
          "e10_uncertainty": "Reliability of the ranges", "e11_degradation": "Long-term trend", "e12_cost": "Computing cost", "e13_forecasting": "Forecasts for seven horizons", "e14_drift": "Drift", "missingness": "Are gaps random?", "timing": "Meaning of the time labels"}

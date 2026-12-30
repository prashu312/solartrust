"""Experiments 15 to 29, 36 and 37 (protocol 2). All are exploratory unless the protocol says otherwise. Settings were fixed before scoring."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import optimize

from . import evalstats, studies, zoo
from .evalstats import InsufficientData, block_bootstrap
from .pipelines import SOURCE_NAMES, SOURCES
from .studies import CHOSEN, LEVELS, SEEDS, Context

PARTS = ("test", "unseen")
BASE = "hybrid_xgboost"


def variant(c: Context, exclusion: str) -> Context:
    """The same table with another cleaning rule. Nothing fitted is shared."""
    x = Context.__new__(Context)
    x.__dict__ = {k: v for k, v in c.__dict__.items() if k != "night"}
    x.exclusion, x.f = exclusion, c.f.copy(deep=False)
    x.f["down"] = zoo.downtime(x.f, c.tz, c.limit, exclusion)
    x.pairs, x._fits, x._out = x.f[zoo.paired(x.f)], {}, {}
    return x


def _mae(c, p, part, m=None):
    y = c.part(part).actual_ac_kw.to_numpy()
    e = np.abs(np.atleast_2d(p) - y)
    return e if m is None else e[:, m]


def e15_exclusions(c: Context, tick=None) -> dict:
    """Does the rule that removes suspected outages from training favour one source? Test hours are the same for every rule."""
    out = {}
    for i, rule in enumerate(zoo.EXCLUSIONS):
        x = c if rule == c.exclusion else variant(c, rule)
        r = {"training_hours": len(x.part("train", True)), "training_hours_removed": len(x.part("train")) - len(x.part("train", True)), "same_model_mae": {}, "substitution": {}}
        for part in PARTS:
            r["same_model_mae"][part] = {s: float(x.losses(BASE, s, part).mean()) for s in SOURCES}
            r["substitution"][part] = studies.substitution(x, part, CHOSEN, detail=False)
        out[rule] = r
        if tick:
            tick(i + 1, len(zoo.EXCLUSIONS), rule)
    return {"rules": out, "about": {"neutral": "Meter near zero with the sun over 15 degrees; no weather source", "legacy": "Protocol 1: judged with NSRDB", "consensus": "Two of three sources disagree with the meter", "none": "Nothing removed"},
            "note": "All test hours, including suspected downtime, are scored under every rule."}


def e16_complete_days(c: Context) -> dict:
    """Does the answer change when days are complete, or nearly complete? And are incomplete days different days?"""
    out = {"cohorts": studies.COHORTS, "results": {}, "coverage": {}, "missingness": {}}
    for part in PARTS:
        out["coverage"][part] = studies.coverage_summary(c, part)
        for k in studies.COHORTS:
            m = c.cohort(part, k)
            try:
                r = studies.substitution(c, part, CHOSEN, mask=m, detail=False)
                out["results"].setdefault(k, {})[part] = {"hours": int(m.sum()), "days": len(set(c.day(c.part(part))[m])), **{s: {q: r[s][q] for q in ("ground_mae", "satellite_mae", "extra_error", "non_inferior")} for s in r}}
            except InsufficientData as e:
                out["results"].setdefault(k, {})[part] = e.as_dict()
        out.setdefault("daily_energy", {})[part] = studies.daily_energy(c, part, {s: c.predictions(CHOSEN[s], s, part) for s in SOURCES})
        a, b = c.split[part]
        f = zoo.period(c.f, (a, b), c.tz)
        f = f[f.elevation > 0]
        day = f.index.tz_convert(c.tz).strftime("%Y-%m-%d")
        g = f.groupby(day).agg(sun=("poa_nsrdb", "mean"), clear=("kc_nsrdb", "mean"), temp=("nsrdb_temp_c", "mean"), meter=("actual_ac_kw", "mean"))
        t = c.coverage(part).complete.reindex(g.index).fillna(False).to_numpy(bool)
        out["missingness"][part] = {k: {"complete_days_mean": float(g[k][t].mean()), "incomplete_days_mean": float(g[k][~t].mean()), "standardized_difference": float((g[k][~t].mean() - g[k][t].mean()) / g[k].std())} for k in g}
    out["note"] = "A standardized difference beyond about 0.2 means that incomplete days are not like complete ones, so missing data cannot be treated as random."
    return out


def e17_fusion(c: Context) -> dict:
    """NASA and NSRDB together against each alone. Weights come from validation data only. No ground weather is used."""
    from xgboost import XGBRegressor
    cols = sorted({*zoo.features("nasa", "hybrid"), *zoo.features("nsrdb", "hybrid")})
    phys = lambda d: (d.physics_nasa.to_numpy() + d.physics_nsrdb.to_numpy()) / 2
    tr = c.part("train", True)
    joint = {p: [] for p in PARTS}
    for sd in SEEDS:
        m = XGBRegressor(**zoo.DEFAULTS[BASE], n_jobs=zoo.THREADS, random_state=sd, tree_method="hist").fit(tr[cols], (tr.actual_ac_kw - phys(tr)) / c.limit)
        for p in PARTS:
            d = c.part(p)
            joint[p].append(np.clip(phys(d) + m.predict(d[cols]) * c.limit, 0, c.limit))
    v = {s: c.losses(CHOSEN[s], s, "validation").mean() for s in ("nasa", "nsrdb")}
    w = (1 / v["nsrdb"] ** 2) / sum(1 / x ** 2 for x in v.values())
    out = {"weight_of_nsrdb": float(w), "results": {}}
    for p in PARTS:
        a, b = (c.predictions(CHOSEN[s], s, p) for s in ("nasa", "nsrdb"))
        cand = {"NASA POWER alone": a, "NSRDB alone": b, "Simple average": (a + b) / 2, "Validation-weighted average": w * b + (1 - w) * a, "One model with both inputs": np.stack(joint[p])}
        ref = _mae(c, b, p)
        g = c.losses(CHOSEN["ground"], "ground", p)
        out["results"][p] = {k: {"mae": float(_mae(c, x, p).mean()), "against_nsrdb": None if k == "NSRDB alone" else c.bootstrap(_mae(c, x, p), ref, p), "against_ground": evalstats.non_inferiority(q := c.bootstrap(_mae(c, x, p), g, p), 14.12) | {"extra_error": q}} for k, x in cand.items()}
    out["note"] = "Both satellite products use MERRA-2 weather, so only their irradiance is independent."
    return out


def e18_seeds(c: Context) -> dict:
    """How much of a model's score is luck of the random seed?"""
    rows = []
    for n in zoo.NAMES:
        if n not in zoo.STOCHASTIC or not zoo.available(n):
            continue
        for s in SOURCES:
            for p in PARTS:
                q = studies.summarize(c, n, s, p)
                b1, b2 = c.bootstrap(c.losses(n, s, p), c.losses("physics", s, p), p), c.bootstrap(c.losses(n, s, p), c.losses("physics", s, p), p, seeds=True)
                rows.append({"model": n, "name": zoo.NAMES[n], "source": s, "period": p, "seed_maes": q["seed_maes"], "mean": q["mae"], "seed_sd": q["mae_seed_sd"], "ensemble_mae": q["ensemble"]["mae"], "ensemble_gain": q["mae"] - q["ensemble"]["mae"], "interval_time": b1["ci"], "interval_time_and_seeds": b2["ci"]})
    rank = {}
    for s in SOURCES:
        m = np.array([r["seed_maes"] for r in rows if r["source"] == s and r["period"] == "unseen"])
        names = [r["name"] for r in rows if r["source"] == s and r["period"] == "unseen"]
        rank[s] = {n: int((m.argmin(0) == i).sum()) for i, n in enumerate(names) if (m.argmin(0) == i).any()}
    return {"rows": rows, "times_best_in_2023_by_seed": rank, "seeds": list(SEEDS), "note": "Three different quantities: one seed's score, the expected score over seeds, and the score of the averaged prediction (ensemble)."}


def e19_deep(c: Context, tick=None) -> dict:
    """Temporal convolution, small transformer and Temporal Fusion Transformer with three seeds each, against strong simple references."""
    from .forecasting import benchmark
    r = benchmark(c, kinds=("tcn", "transformer", "tft"), oracle_for=(), seeds=SEEDS[:3], tick=tick)
    agg = {}
    for p, hs in r["scores"].items():
        for h, rows in hs.items():
            g = {}
            for x in rows:
                g.setdefault(x["model"].split(" (seed")[0], []).append(x["mae"])
            agg.setdefault(p, {})[h] = {k: {"mean": float(np.mean(v)), "sd": float(np.std(v, ddof=1)) if len(v) > 1 else None, "runs": len(v)} for k, v in g.items()}
    return {"summary": agg, "origins": r["origins"], "tft_interval": r["tft_interval"], "scores": {p: {h: r["scores"][p][h] for h in ("24", "168")} for p in r["scores"]}, "seeds": list(SEEDS[:3]), "note": r["note"]}


def e20_selfsupervised(c: Context, tick=None) -> dict:
    """Pretraining on weather without meter values, then fine-tuning with few or many labelled days."""
    from .seqnets import Regressor, pretrain
    cols = zoo.features("nsrdb", "hybrid")
    a, b = c.split["train"][0], c.split["validation"][0]
    un = zoo.period(c.f[c.f.elevation > 0], (a, b), c.tz)
    va, tr = c.part("validation", True), c.part("train", True)
    uv = zoo.period(c.f[c.f.elevation > 0], c.split["validation"], c.tz)
    days = np.array(sorted(set(c.day(tr))))
    y = lambda d: d.actual_ac_kw.to_numpy() / c.limit
    fr, out, info = (.01, .05, .10, .25, 1.0), [], None
    acc = {(f, k, p): [] for f in fr for k in ("scratch", "fine-tuned", "fixed encoder") for p in PARTS}
    for i, sd in enumerate(SEEDS):
        enc, sc, info = pretrain(un[cols].to_numpy(float), uv[cols].to_numpy(float), sd)
        rng = np.random.default_rng(sd)
        for f in fr:
            keep = np.isin(c.day(tr), rng.choice(days, max(5, int(f * len(days))), replace=False))
            t = tr[keep]
            for k, e, z in (("scratch", None, False), ("fine-tuned", enc, False), ("fixed encoder", enc, True)):
                m = Regressor(sd, e, sc, z).fit(t[cols].to_numpy(float), y(t), va[cols].to_numpy(float), y(va))
                for p in PARTS:
                    d = c.part(p)
                    acc[f, k, p].append(np.abs(np.clip(m.predict(d[cols].to_numpy(float)), 0, 1) * c.limit - d.actual_ac_kw.to_numpy()))
        if tick:
            tick(i + 1, len(SEEDS), f"seed {sd}")
    for f in fr:
        r = {"labelled_share_pct": f * 100, "labelled_days": max(5, int(f * len(days)))}
        for p in PARTS:
            r[p] = {k: float(np.stack(acc[f, k, p]).mean()) for k in ("scratch", "fine-tuned", "fixed encoder")}
            r[p]["fine_tuned_minus_scratch"] = c.bootstrap(np.stack(acc[f, "fine-tuned", p]), np.stack(acc[f, "scratch", p]), p)
        out.append(r)
    return {"rows": out, "pretraining": info, "physics_mae": {p: float(c.losses("physics", "nsrdb", p).mean()) for p in PARTS}, "note": "Hidden inputs are chosen only among values that really exist. Rows with real gaps are removed before masking. Validation labels are used for early stopping in every variant."}


def e21_detectors(c: Context) -> dict:
    """More detectors on the same days, faults and alarm budget as experiment 8, plus delay for lasting faults."""
    from .detectors import NetScore, OneClass, PCAScore, change_points, cusum
    det = studies.DayDetectors(c, nets=False)
    tr, va, ca = (studies.day_table(c, c.part(k, True), det.models) for k in ("train", "validation", "calibration"))
    t = studies.day_table(c, pd.concat([c.part(p, True) for p in PARTS]), det.models)
    z, zv = (det.sc.transform(det._shape(x)) for x in (tr, va))
    extra = {"One-class SVM": OneClass().fit(z), "PCA reconstruction": PCAScore().fit(z), "Variational autoencoder": NetScore("vae").fit(z, zv), "LSTM autoencoder": NetScore("lstm").fit(z, zv)}
    def score(x):
        q = det.sc.transform(det._shape(x))
        return {k: v for k, v in det.scores(x).items() if k in ("Shortfall against NSRDB model", "Shortfall against Ground sensors model", "Isolation forest")} | {k: m.score(q) for k, m in extra.items()}
    th = {k: float(np.quantile(v, .95)) for k, v in score(ca).items()}
    s0, rng = score(t), np.random.default_rng(zoo.SEED)
    out = {"days": len(t), "baseline_alert_pct": {k: float((v > th[k]).mean() * 100) for k, v in s0.items()}, "faults": {}}
    for ft in ("5% loss", "10% loss", "20% loss", "30% loss", "50% loss", "complete shutdown", "intermittent"):
        s1 = score(studies._inject(t, ft, rng))
        r = {}
        for k in s1:
            tpr, fpr = float((s1[k] > th[k]).mean()), float((s0[k] > th[k]).mean())
            lab, val = np.r_[np.zeros(len(t)), np.ones(len(t))], np.r_[s0[k], s1[k]]
            from sklearn.metrics import average_precision_score, roc_auc_score
            r[k] = {"recall_pct": tpr * 100, "missed_pct": (1 - tpr) * 100, "ci": studies.wilson(int((s1[k] > th[k]).sum()), len(t)), "roc_auc": float(roc_auc_score(lab, val)), "pr_auc_if_half_the_days_are_faulty": float(average_precision_score(lab, val)),
                    "precision_pct_if_5pct_of_days_are_faulty": .05 * tpr / max(.05 * tpr + .95 * fpr, 1e-9) * 100, "f1_if_5pct": 2 * .05 * tpr / max(.05 * tpr + .95 * fpr + .05, 1e-9)}
        out["faults"][ft] = r
    base = det._ratio(t)
    cal = det._ratio(ca)
    delays = {str(p): {"CUSUM on daily shortfall": [], "Three alarms in five days": []} for p in (5, 10, 20, 30)}
    false = 0
    for st in range(0, len(t) - 60, 15):
        w = base[st:st + 60]
        false += bool(cusum(w[:30], float(np.median(cal)), float(cal.std())))
        for p in (5, 10, 20, 30):
            x = np.r_[w[:30], 1 - (1 - w[30:]) * (1 - p / 100)]
            hit = [i for i in cusum(x, float(np.median(cal)), float(cal.std())) if i >= 30]
            delays[str(p)]["CUSUM on daily shortfall"].append(hit[0] - 29 if hit else None)
            al = x > th["Shortfall against NSRDB model"]
            k = next((i for i in range(30, 60) if al[max(0, i - 4):i + 1].sum() >= 3), None)
            delays[str(p)]["Three alarms in five days"].append(k - 29 if k is not None else None)
    out["lasting_loss_delay_days"] = {p: {k: {"median": float(np.median([31 if v is None else v for v in x])), "found_pct": float(np.mean([v is not None for v in x]) * 100)} for k, x in q.items()} for p, q in delays.items()}
    out["cusum_false_alarm_in_30_normal_days_pct"] = false / len(range(0, len(t) - 60, 15)) * 100
    ix = pd.DatetimeIndex(pd.to_datetime(t.index))
    cp = change_points(np.stack([base, 1 - t["ground_poa_wm2"].to_numpy().sum(1) / np.maximum(t["poa_nsrdb"].to_numpy().sum(1), 1)]))
    out["change_points_in_real_record"] = [str(ix[i].date()) for i in cp]
    out["note"] = "Faults are artificial. Precision depends on how common faults are, which is unknown here; 5% is an example. Change points in the real record are places to look, not confirmed events."
    return out


def _climatology(c, cols):
    tr = c.part("train", True)
    t = tr.index.tz_convert(c.tz)
    return tr[cols].groupby([t.month, t.hour]).mean(), tr[cols].mean()


def e22_missing_inputs(c: Context) -> dict:
    """One ground input disappears. Compare filling it from past averages, from a satellite, or switching to the satellite model."""
    m = {s: [c.fit(BASE, s, sd) for sd in SEEDS] for s in ("ground", "nsrdb")}
    from .pipelines import power
    out = {}
    for p in PARTS:
        d = c.part(p)
        y, t = d.actual_ac_kw.to_numpy(), d.index.tz_convert(c.tz)
        run = lambda x, s="ground": np.stack([np.abs(k.predict(x) - y) for k in m[s]])
        ref, sat = run(d), run(d, "nsrdb")
        rows = {"All sensors working": ref, "Switch to the NSRDB model": sat}
        clim, avg = _climatology(c, ["temp_ground", "wind_ground", "poa_ground"])
        def patched(cols, how):
            x = d.copy()
            for k in cols:
                if how == "past":
                    v = clim[k].reindex(pd.MultiIndex.from_arrays([t.month, t.hour])).to_numpy()
                    x[k] = np.where(np.isfinite(v), v, avg[k])
                else:
                    x[k] = d[k.replace("ground", "nsrdb")].to_numpy()
            x["physics_ground"] = power(c.site, x.poa_ground, x.temp_ground, x.wind_ground).ac_kw.to_numpy()
            return x
        for lab, cols in (("Temperature lost", ["temp_ground"]), ("Wind lost", ["wind_ground"]), ("Temperature and wind lost", ["temp_ground", "wind_ground"]), ("Irradiance lost", ["poa_ground"])):
            rows[f"{lab}, past averages"], rows[f"{lab}, satellite value"] = run(patched(cols, "past")), run(patched(cols, "satellite"))
        out[p] = {k: {"mae": float(v.mean()), "change": None if k == "All sensors working" else c.bootstrap(v, ref, p)} for k, v in rows.items()}
    return {"results": out, "model": zoo.NAMES[BASE], "note": "Values are removed artificially from complete hours, so the true answer is known."}


def _daily_ratios(c, d, poa=None, y=None):
    a = lambda v: np.asarray(v, float)                        # plain arrays: a Series would be matched by its own index and lost
    x = pd.DataFrame({"y": a(d.actual_ac_kw if y is None else y), "e": a(c.fit(BASE, "nsrdb").predict(d)), "g": a(d.ground_poa_wm2 if poa is None else poa), "n": a(d.poa_nsrdb)}, index=c.day(d))
    g = x.groupby(level=0).sum()
    g = g[x.groupby(level=0).size() >= 6]
    return g.y / g.e.clip(lower=1), g.g / g.n.clip(lower=1)


def e23_corruption(c: Context) -> dict:
    """A wrong ground sensor: how far does it mislead the ground model, is it noticed, and is it confused with lost generation?"""
    from .detectors import classify_day
    from .pipelines import power
    ms = [c.fit(BASE, "ground", sd) for sd in SEEDS]
    ca = c.part("calibration", True)
    cm, cs = _daily_ratios(c, ca)
    low, band = float(cm.quantile(.05)), (float(cs.quantile(.025)), float(cs.quantile(.975)))
    out = {"rules": {"generation_low_if_below": low, "sensor_wrong_if_outside": band}, "results": {}, "confusion": {}}
    for p in PARTS:
        d = c.part(p)
        y, n = d.actual_ac_kw.to_numpy(), len(d)
        rng, age = np.random.default_rng(zoo.SEED), (d.index - d.index[0]).days.to_numpy() / 30.44
        g = d.ground_poa_wm2.to_numpy()
        day = c.day(d)
        first = pd.Series(g).groupby(day).transform("first").to_numpy()
        bad = {"Correct sensor": g, "Reads 2% low": g * .98, "Reads 5% low": g * .95, "Reads 10% low": g * .9, "Reads 20% low": g * .8, "Reads 10% high": g * 1.1, "Drifts down 1% a month": g * (1 - .01 * age), "Noise of 10%": g * rng.normal(1, .1, n).clip(0), "Stuck at the first morning value": first}
        ref = None
        for k, v in bad.items():
            x = d.copy()
            x["poa_ground"] = x["ground_poa_wm2"] = v
            x["physics_ground"] = power(c.site, x.poa_ground, x.temp_ground, x.wind_ground).ac_kw.to_numpy()
            pr = np.stack([m.predict(x) for m in ms])
            e = np.abs(pr - y)
            ref = e if ref is None else ref
            _, sr = _daily_ratios(c, d, v)
            out["results"].setdefault(p, {})[k] = {"mae": float(e.mean()), "bias": float((pr - y).mean()), "change": None if k == "Correct sensor" else c.bootstrap(e, ref, p), "days_noticed_pct": float(((sr < band[0]) | (sr > band[1])).mean() * 100)}
        for k, (gg, yy) in {"Nothing wrong": (g, y), "Sensor reads 20% low": (g * .8, y), "Sensor stuck at zero": (g * 0, y), "Plant loses 30%": (g, y * .7), "Plant loses 50%": (g, y * .5), "Both: sensor 20% low, plant loses 50%": (g * .8, y * .5)}.items():
            a, b = _daily_ratios(c, d, gg, yy)
            v = pd.Series([classify_day(i, j, low, band) for i, j in zip(a, b)]).value_counts(normalize=True) * 100
            out["confusion"].setdefault(p, {})[k] = {q: float(v.get(q, 0)) for q in ("normal", "generation", "sensor", "both")}
    out["note"] = "The satellite is the witness for both the meter and the ground sensor. All errors are artificial."
    return out


def e24_regularization(c: Context) -> dict:
    """Which physics penalty of the network does anything? Same architecture, budget and seeds; only the weights change."""
    off = {"w_physics": 0.0, "w_nonneg": 0.0, "w_capacity": 0.0, "w_night": 0.0}
    std = {k: zoo.DEFAULTS["physics_mlp"][k] for k in off}
    grid = {"No penalties": off, "All penalties (published)": std, **{f"Only {n}": {**off, k: std[k]} for k, n in (("w_physics", "closeness to physics"), ("w_nonneg", "no negative power"), ("w_capacity", "AC limit"), ("w_night", "darkness"))}, "All, ten times weaker": {k: v / 10 for k, v in std.items()}, "All, ten times stronger": {k: v * 10 for k, v in std.items()}}
    rows, loss, curves = [], {}, {}
    for lab, w in grid.items():
        fits = [zoo.fit("physics_mlp", "nsrdb", c.part("train", True), c.part("validation", True), c.limit, w, sd, (), c.night) for sd in SEEDS]
        r = {"variant": lab, "weights": w, "epochs": float(np.mean([f.info["epochs"] for f in fits]))}
        for p in ("validation", *PARTS):
            d = c.part(p)
            raw = np.stack([f.raw(d) for f in fits])
            loss[lab, p] = np.abs(np.clip(raw, 0, c.limit) - d.actual_ac_kw.to_numpy())
            r[p] = {"mae": float(loss[lab, p].mean()), "outside_limits_pct": float(((raw < 0) | (raw > c.limit)).mean() * 100)}
            if p != "validation" and lab != "No penalties":
                r[p]["change"] = c.bootstrap(loss[lab, p], loss["No penalties", p], p)
        nt = zoo.period(c.f[c.f.matched & (c.f.elevation < -5)], c.split["test"], c.tz)
        r["night_output_kw"] = float(np.mean([np.abs(f.raw(nt)).mean() for f in fits]))
        curves[lab] = fits[0].info["history"]
        rows.append(r)
    return {"rows": rows, "curves": curves, "seeds": list(SEEDS), "note": "This is a physics-regularized network: soft penalties are added to the loss. No differential equation is solved, so it is not a physics-informed neural network in the strict sense."}


MEMBERS = ("physics", "ridge", "forest", "svr", "hybrid_forest", "hybrid_xgboost", "hybrid_lightgbm", "hybrid_mlp", "physics_mlp")


def e25_ensembles(c: Context) -> dict:
    """Averages, weights and stacking against the strongest single model chosen on validation. Stacking uses only predictions of later, unseen folds."""
    names = [n for n in MEMBERS if zoo.available(n)]
    tr = c.part("train", True)
    cut = ["2019-07-01", "2020-01-01", "2020-07-01", "2021-01-01"]
    out = {}
    for s in ("ground", "nsrdb"):
        oof, yy = [], []
        for a, b in zip(cut, cut[1:]):
            t0, t1 = zoo.period(tr, (c.split["train"][0], a), c.tz), zoo.period(tr, (a, b), c.tz)
            fit = lambda n, t0=t0: zoo.fit(n, s, t0, t0.iloc[-max(200, len(t0) // 6):], c.limit, seed=zoo.SEED, night=c.night[c.night.index < t0.index[-1]] if n == "physics_mlp" else None)
            oof.append(np.stack([fit(n).predict(t1) for n in names], 1))
            yy.append(t1.actual_ac_kw.to_numpy())
        X, y = np.concatenate(oof), np.concatenate(yy)
        w_stack = optimize.nnls(np.r_[X / c.limit, np.full((1, len(names)), 10.0)], np.r_[y / c.limit, 10.0])[0]
        v = np.array([c.losses(n, s, "validation", SEEDS[:1]).mean() for n in names])
        w_val = (1 / v ** 2) / (1 / v ** 2).sum()
        best = int(np.argmin(v))
        reg = lambda d: np.digitize(d[f"kt_{s}"] if s != "ground" else d.poa_ground / 1000, [.4, .7])
        dv = c.part("validation")
        pick = [int(np.argmin([c.losses(n, s, "validation", SEEDS[:1])[0][reg(dv) == k].mean() for n in names])) for k in range(3)]
        r = {"members": [zoo.NAMES[n] for n in names], "best_single": zoo.NAMES[names[best]], "weights": {"Validation-weighted": dict(zip(names, map(float, w_val))), "Stacking": dict(zip(names, map(float, w_stack)))}, "regime_choice": [zoo.NAMES[names[k]] for k in pick], "out_of_fold_hours": len(y)}
        for p in PARTS:
            P = np.stack([c.predictions(n, s, p, SEEDS[:1])[0] for n in names])
            sp = P.std(0) + 1
            d = c.part(p)
            cand = {"Best single model": P[best], "Simple average": P.mean(0), "Validation-weighted": w_val @ P, "Stacking": np.clip(w_stack @ P, 0, c.limit), "Model chosen by sky condition": P[np.array(pick)[reg(d)], np.arange(P.shape[1])],
                    "Average, pulled to physics when members disagree": np.clip((P.mean(0) + (sp / 60).clip(0, 1) * .5 * (P[names.index("physics")] - P.mean(0))), 0, c.limit)}
            L = {k: _mae(c, x, p) for k, x in cand.items()}
            r[p] = {k: {"mae": float(x.mean()), "change": None if k == "Best single model" else c.bootstrap(x, L["Best single model"], p)} for k, x in L.items()}
        out[s] = r
    return {"results": out, "note": "One random seed per member. The best single model is chosen on validation data, as it would be in practice."}


def _crps_quantiles(y, q, levels):
    """CRPS approximated by the average pinball loss over a grid of quantiles, times two."""
    e = y[None] - q
    return float(2 * np.maximum(np.array(levels)[:, None] * e, (np.array(levels)[:, None] - 1) * e).mean())


def e26_uncertainty(c: Context) -> dict:
    """Six ways to make a range, at three levels, by season, brightness and hour."""
    from xgboost import XGBRegressor

    from .seqnets import Regressor
    out = {}
    for s in ("ground", "nsrdb"):
        cols = zoo.features(s, "hybrid")
        tr, va, ca = c.part("train", True), c.part("validation", True), c.part("calibration", True)
        m = c.fit(BASE, s)
        yc, pc = ca.actual_ac_kw.to_numpy(), m.predict(ca)
        qs = sorted({round(q, 4) for lv in LEVELS for q in ((1 - lv) / 2, 1 - (1 - lv) / 2)} | {.25, .5, .75})
        qr = XGBRegressor(objective="reg:quantileerror", quantile_alpha=np.array(qs), n_estimators=250, max_depth=4, learning_rate=.05, min_child_weight=20, n_jobs=zoo.THREADS, random_state=zoo.SEED, tree_method="hist").fit(tr[cols], tr.actual_ac_kw / c.limit)
        Q = lambda d: np.sort(np.clip(qr.predict(d[cols]) * c.limit, 0, c.limit), 1).T
        ens = [c.fit("physics_mlp", s, sd) for sd in SEEDS]
        E = lambda d: np.stack([e.predict(d) for e in ens])
        dn = Regressor(zoo.SEED, dropout=.1).fit(tr[cols].to_numpy(float), tr.actual_ac_kw.to_numpy() / c.limit, va[cols].to_numpy(float), va.actual_ac_kw.to_numpy() / c.limit)
        D = lambda d: np.clip(dn.predict(d[cols].to_numpy(float), 30) * c.limit, 0, c.limit)
        qc, ec, dc = Q(ca), E(ca), D(ca)
        res = {}
        for p in PARTS:
            d = c.part(p)
            y, pr = d.actual_ac_kw.to_numpy(), m.predict(d)
            cond, hr = studies.conditions(c, d), d.index.tz_convert(c.tz).hour.to_numpy()
            groups = {"season": cond["season"], "irradiance": cond["irradiance"], "hour": np.where(hr < 10, "before 10:00", np.where(hr < 15, "10:00 to 15:00", "after 15:00"))}
            q, e, dd = Q(d), E(d), D(d)
            hist = pd.concat([pd.Series(np.abs(pc - yc), ca.index), *([pd.Series(np.abs(m.predict(c.part("test", True)) - c.part("test", True).actual_ac_kw), c.part("test", True).index)] if p == "unseen" else [])])
            now = pd.Series(np.abs(pr - y), d.index).where(~d.down)
            allr = pd.concat([hist, now.dropna()]).sort_index()
            for lv in LEVELS:
                k = lambda r, n: float(np.sort(r)[min(int(np.ceil((n + 1) * lv)), n) - 1])
                b = zoo.conformal(yc, pc, lv, zoo.output_band(pc, c.limit))
                lo_i, hi_i = qs.index(round((1 - lv) / 2, 4)), qs.index(round(1 - (1 - lv) / 2, 4))
                cq = np.maximum(qc[lo_i] - yc, yc - qc[hi_i])
                scaled = lambda P0, P1: (lambda f: (P1.mean(0) - f * (P1.std(0) + 5), P1.mean(0) + f * (P1.std(0) + 5)))(k(np.abs(yc - P0.mean(0)) / (P0.std(0) + 5), len(yc)))
                day0 = d.index.tz_convert(c.tz).normalize()
                w = np.empty(len(d))
                for u in np.unique(day0):                    # rolling: only errors of the 90 days before each day
                    r = allr[(allr.index < u) & (allr.index >= u - pd.Timedelta("90D"))].to_numpy()
                    w[day0 == u] = k(r, len(r)) if len(r) >= 200 else k(np.abs(pc - yc), len(pc))
                h0 = k(np.abs(pc - yc), len(pc))
                R = {"Conformal by output level (used by the pages)": zoo.interval(pr, b, c.limit), "Conformal, one width": (pr - h0, pr + h0), "Conformal, last 90 days": (pr - w, pr + w), "Quantile model": (q[lo_i], q[hi_i]), "Quantile model + conformal": (q[lo_i] - k(cq, len(cq)), q[hi_i] + k(cq, len(cq))),
                     "Five networks, calibrated": scaled(ec, e), "Dropout, calibrated": scaled(dc, dd)}
                for name, (lo, hi) in R.items():
                    lo, hi = np.clip(lo, 0, c.limit), np.clip(hi, 0, c.limit)
                    ins = (y >= lo - 1e-6) & (y <= hi + 1e-6)
                    res.setdefault(p, {}).setdefault(str(lv), {})[name] = {"coverage_pct": float(ins.mean() * 100), "mean_width_kw": float((hi - lo).mean()), "interval_score": zoo.interval_score(y, lo, hi, lv), **{f"by_{g}": {x: float(ins[v == x].mean() * 100) for x in np.unique(v)} for g, v in groups.items()}}
            res[p]["crps_kw"] = {"Quantile model": _crps_quantiles(y, q, qs), "Five networks (raw spread)": float(np.abs(e - y).mean() - .5 * np.abs(e[:, None] - e[None]).mean()), "Single estimate (equals its MAE)": float(np.abs(pr - y).mean())}
        out[s] = res
    return {"results": out, "levels": list(LEVELS), "note": "Conformal coverage is only guaranteed when later hours behave like the calibration hours. Weather and plants change, so achieved coverage is measured, not assumed."}


def e29_retraining(c: Context) -> dict:
    """Would regular or alarm-driven retraining have helped? Each quarter from 2022 is predicted by a model that saw only earlier data."""
    from .detectors import cusum, page_hinkley, quarterly_psi
    ends = pd.date_range("2022-01-01", c.split["unseen"][1], freq="QS").strftime("%Y-%m-%d").tolist()
    ends = ends if ends[-1] == c.split["unseen"][1] else [*ends, c.split["unseen"][1]]
    use = c.pairs[~c.pairs.down]
    rng = lambda a, b: zoo.period(use, (a, b), c.tz)
    base = c.fit(BASE, "nsrdb")
    first = c.split["calibration"][0]
    e = lambda m, d: np.abs(m.predict(d) - d.actual_ac_kw.to_numpy())
    cal = pd.Series(e(base, c.part("calibration", True)), c.day(c.part("calibration", True))).groupby(level=0).mean()
    pol = {k: [] for k in ("Never retrained", "Every quarter, all past data", "Every quarter, last 24 months", "Every year, all past data", "Only after an alarm")}
    days, alarms, m_alarm, m_year, hist = [], [], base, None, list(cal)
    trained = 0
    for a, b in zip(ends, ends[1:]):
        d = zoo.period(c.pairs, (a, b), c.tz)
        grow, win = rng(c.split["train"][0], a), rng(str((pd.Timestamp(a) - pd.DateOffset(months=24)).date()), a)
        fit = lambda t: zoo.fit(BASE, "nsrdb", t, t.iloc[-500:], c.limit)
        g = fit(grow)
        if a.endswith("01-01"):
            m_year = g
        for k, m in (("Never retrained", base), ("Every quarter, all past data", g), ("Every quarter, last 24 months", fit(win)), ("Every year, all past data", m_year), ("Only after an alarm", m_alarm)):
            pol[k].append(e(m, d))
        days.append(c.day(d))
        dm = pd.Series(pol["Only after an alarm"][-1][~d.down.to_numpy()], c.day(d)[~d.down.to_numpy()]).groupby(level=0).mean()
        hit = cusum(np.r_[hist[-30:], dm], float(cal.mean()), float(cal.std()), .5, 8)
        hist += list(dm)
        if hit:
            alarms.append(b)
            m_alarm, trained = fit(rng(c.split["train"][0], b)), trained + 1
    dd = np.concatenate(days)
    L = {k: np.concatenate(v) for k, v in pol.items()}
    span = (ends[0], ends[-1])
    signed = pd.Series((base.predict(use) - use.actual_ac_kw.to_numpy()) / c.limit, c.day(use)).groupby(level=0).mean()
    late = signed[signed.index >= first]
    m0, s0 = float(late[late.index < c.split["test"][0]].mean()), float(late[late.index < c.split["test"][0]].std())
    cols = ["ghi_nsrdb", "temp_nsrdb", "wind_nsrdb", "kc_nsrdb", "poa_nsrdb"]
    b90 = c.bands(base)["0.9"]
    cov = {}
    for a, b in zip(ends, ends[1:]):
        d = zoo.period(c.pairs, (a, b), c.tz)
        lo, hi = zoo.interval(base.predict(d), b90, c.limit)
        cov[a[:7]] = float(((d.actual_ac_kw >= lo) & (d.actual_ac_kw <= hi)).mean() * 100)
    avail = {a[:7]: float(zoo.period(c.f[c.f.elevation > 0], (a, b), c.tz).ground_poa_wm2.notna().mean() * 100) for a, b in zip(ends, ends[1:])}
    return {"policies": {k: {"mae": float(v.mean()), "change": None if k == "Never retrained" else block_bootstrap(v, L["Never retrained"], dd, period=span)} for k, v in L.items()}, "retrained_after_alarm": trained, "alarm_quarters": alarms,
            "monitors": {"CUSUM on daily bias": [str(late.index[i]) for i in cusum(late.to_numpy(), m0, s0, .5, 8)], "Page-Hinkley on daily absolute bias": [str(late.index[i]) for i in page_hinkley(late.abs().to_numpy())]},
            "input_shift_psi": quarterly_psi(c.f[c.f.elevation > 0], cols, c.tz, c.split["train"]), "coverage_of_90pct_range_by_quarter": cov, "ground_sensor_availability_pct_by_quarter": avail,
            "note": "Suspected downtime is removed from the monitoring signal and from retraining data, so these alarms describe the plant when it runs. A real monitor would also have to notice downtime. No deployed model is replaced automatically: a challenger needs validation and a person's approval."}


def e36_margins(c: Context) -> dict:
    """How the substitution verdict depends on the margin. 2% stays primary whatever this shows."""
    r = studies.e05_substitution(c)
    out = {s: {p: {"extra_error": r["results"][s][p]["extra_error"], "margins": r["results"][s][p]["margin_sensitivity"], "smallest_margin_kw": r["results"][s][p]["extra_error"]["ci"][1], "smallest_margin_pct": r["results"][s][p]["extra_error"]["ci"][1] / c.limit * 100} for p in PARTS} for s in ("nsrdb", "nasa")}
    y = c.part("unseen").actual_ac_kw
    return {"results": out, "ac_limit_kw": c.limit, "mean_output_kw": float(y.mean()), "margin_as_share_of_mean_output_pct": 14.12 / float(y.mean()) * 100, "note": "The margin is an engineering choice. It should follow from the loss that must be noticed, not from this table."}


def e37_sensor_outage(c: Context) -> dict:
    """The ground sensor stops for a while. Error before, during and after when the system falls back to NSRDB, against waiting."""
    g, n = (c.predictions(CHOSEN[s], s, "test").mean(0) for s in ("ground", "nsrdb"))
    d = c.part("test")
    y, day = d.actual_ac_kw.to_numpy(), pd.DatetimeIndex(pd.to_datetime(c.day(d)))
    clim, _ = _climatology(c, ["actual_ac_kw"])
    t = d.index.tz_convert(c.tz)
    past = clim.actual_ac_kw.reindex(pd.MultiIndex.from_arrays([t.month, t.hour])).to_numpy()
    out = {}
    for k in (7, 30, 90):
        rows = []
        for st in pd.date_range("2022-01-15", "2022-09-15", freq="30D"):
            m = (day >= st) & (day < st + pd.Timedelta(days=k))
            if m.sum() < 20:
                continue
            e = lambda p, m=m: float(np.nanmean(np.abs(p[m] - y[m])))
            en = lambda p, m=m: float((np.nansum(p[m]) - y[m].sum()) / max(y[m].sum(), 1) * 100)
            rows.append({"start": str(st.date()), "hours": int(m.sum()), "sensor_kept_working": e(g), "fallback_nsrdb": e(n), "past_averages": e(past), "energy_error_sensor_pct": en(g), "energy_error_fallback_pct": en(n), "energy_error_past_pct": en(past)})
        out[str(k)] = {"windows": rows, "mean": {q: float(np.mean([abs(r[q]) for r in rows])) for q in rows[0] if q not in ("start", "hours")}}
    f = c.f[c.f.elevation > 0]
    miss = f.ground_poa_wm2.isna()
    dd = f.index.tz_convert(c.tz).strftime("%Y-%m-%d")
    whole = miss.groupby(dd).mean() > .5
    runs = (whole != whole.shift()).cumsum()[whole]
    return {"outage_days": out, "real_sensor_gaps": {"days_mostly_missing": int(whole.sum()), "number_of_gaps": int(runs.nunique()), "longest_days": int(runs.value_counts().max()) if len(runs) else 0}, "note": "Outages are simulated on hours for which the truth is known. The satellite model needs no recalibration when the sensor returns, because it never used the sensor."}


def e28_economics(c: Context, faults: dict | None = None) -> dict:
    """What is a ground sensor worth? Only its extra detection is counted. No market price is assumed: the result is a break-even cost."""
    import json

    from .config import case_dir
    if faults is None:
        p = case_dir() / "research/e08_faults.json"
        faults = json.loads(p.read_text(encoding="utf-8"))["result"] if p.exists() else studies.e08_faults(c)
    d = zoo.period(c.f, c.split["test"], c.tz)
    e_day = float(np.nansum(d.physics_nsrdb)) / 365
    rows = []
    for ft in ("10% loss", "20% loss", "30% loss", "50% loss"):
        pg, pn = (max(faults["faults"][ft][f"Shortfall against {SOURCE_NAMES[s]} model"]["detected_pct"], .5) / 100 for s in ("ground", "nsrdb"))
        loss = e_day * float(ft.split("%")[0]) / 100
        extra = (min(1 / pn, 90) - min(1 / pg, 90)) * loss
        rows.append({"loss": ft, "days_to_first_alarm_ground": min(1 / pg, 90), "days_to_first_alarm_nsrdb": min(1 / pn, 90), "extra_lost_kwh_per_event": extra, "break_even_cost_per_year": {f"{n} events": {str(t): extra * n * t for t in (.05, .10, .20)} for n in (1, 3, 6)}})
    return {"energy_per_day_kwh": e_day, "rows": rows, "unit": "currency of the tariff, per year", "note": "Read as: if ground sensors cost more per year than this, satellites are cheaper for this kind of fault. Assumes one independent chance of an alarm per day (at most 90 days), repair at once after an alarm, and detection rates from artificial faults at this plant. It leaves out contracts, warranties and other uses of a sensor."}


def e27_pareto(c: Context, cost: dict | None = None) -> dict:
    """Accuracy against computing cost. A model is on the frontier when no other is both faster and more accurate."""
    cost = cost or studies.e12_cost(c)
    out = {}
    for s in SOURCES:
        rows = [{**{k: r[k] for k in ("model", "name", "train_seconds", "predict_ms_per_1000_hours", "stored_kb")}, "validation_mae": float(c.losses(r["model"], s, "validation").mean()), **{f"{p}_mae": float(c.losses(r["model"], s, p).mean()) for p in PARTS}} for r in cost["rows"]]
        for r in rows:
            r["on_frontier"] = not any(q["train_seconds"] < r["train_seconds"] and q["validation_mae"] < r["validation_mae"] for q in rows)
        out[s] = sorted(rows, key=lambda r: r["validation_mae"])
    return {"rows": out, "note": "The frontier uses validation error and training time on this laptop."}


BLIND_PERIOD = ("2024-01-01", "2025-12-31")


def blind_context(c: Context) -> Context:
    """The development data plus the sealed period, with nothing refitted on it."""
    from . import hourly
    b = hourly.load_blind()
    if b is None:
        raise InsufficientData("The blind dataset file is not present.", "Build it with scripts/build_independent_data.py.")
    return Context(c.site, hourly.load_complete(), c.tz, pd.concat([hourly.load_holdout(), b]), {**zoo.SPLIT, "blind": BLIND_PERIOD}, c.exclusion)


def e39_blind(c: Context, tick=None) -> dict:
    """The confirmatory test of protocol 2 on 2024 and 2025. Models were trained on 2019 and 2020 and chosen before this data was opened."""
    x = blind_context(c)
    d = x.part("blind")
    months = d.index.tz_convert(x.tz).strftime("%Y-%m").nunique()
    if len(d) < 1000 or months < 6:
        raise InsufficientData(f"Only {len(d)} matched hours in {months} months; the protocol asks for 1,000 in 6.")
    r = studies.substitution(x, "blind", CHOSEN)
    first = r["nsrdb"]["non_inferior"]
    fine = np.asarray(d.index < pd.Timestamp("2024-11-02", tz=x.tz))
    out = {"period": list(BLIND_PERIOD), "matched_hours": len(d), "calendar_months": months, "coverage": studies.coverage_summary(x, "blind"), "systems": CHOSEN, "tolerance_kw": studies.TOLERANCE_PCT / 100 * x.limit,
           "confirmatory": {"question": "Is the NSRDB-only system non-inferior to the ground-sensor system?", "answer": "yes" if first else "no", "nsrdb": r["nsrdb"]}, "second_in_sequence": {"tested": first, "answer": None if not first else "yes" if r["nasa"]["non_inferior"] else "no", "nasa": r["nasa"]}, "exploratory": {}}
    ex = out["exploratory"]
    ex["by_irradiance_sampling"] = {k: studies.substitution(x, "blind", CHOSEN, mask=m, detail=False) | {"hours": int(m.sum())} for k, m in {"5-minute sensor data (to 1 November 2024)": fine, "15-minute sensor data": ~fine}.items()}
    ex["cohorts"] = {k: studies.substitution(x, "blind", CHOSEN, mask=x.cohort("blind", k), detail=False) | {"hours": int(x.cohort("blind", k).sum())} for k in studies.COHORTS if k != "all"}
    ex["daily_energy"] = studies.daily_energy(x, "blind", {s: x.predictions(CHOSEN[s], s, "blind") for s in SOURCES})
    ex["irradiance"] = {s: studies._err(d.ground_poa_wm2, d[f"poa_{s}"]) for s in ("nasa", "nsrdb")}
    rows = []
    names = [n for n in zoo.NAMES if zoo.available(n)]
    for i, n in enumerate(names):
        for s in SOURCES:
            q = studies.summarize(x, n, s, "blind")
            q["versus_physics"] = None if n == "physics" else x.bootstrap(x.losses(n, s, "blind"), x.losses("physics", s, "blind"), "blind")
            rows.append({"model": n, "name": zoo.NAMES[n], "family": zoo.FAMILY[n], "source": s, "blind": q})
        if tick:
            tick(i + 1, len(names), n)
    for s in SOURCES:
        fam = {r["model"]: r["blind"]["versus_physics"]["p_value"] for r in rows if r["source"] == s and r["model"] != "physics"}
        for m, v in evalstats.holm(fam).items():
            next(r for r in rows if r["model"] == m and r["source"] == s)["blind"]["versus_physics"]["p_holm"] = v
    ex["models"] = rows
    y = d.actual_ac_kw.to_numpy()
    ex["range_coverage_pct"] = {}
    for s in SOURCES:
        m = x.fit(BASE, s)
        b, p = x.bands(m), m.predict(d)
        ex["range_coverage_pct"][s] = {lv: float(((y >= lo) & (y <= hi)).mean() * 100) for lv in b for lo, hi in (zoo.interval(p, b[lv], x.limit),)}
    cond = studies.conditions(x, d)["sky"]
    ex["by_sky"] = {g: {"n": int((cond == g).sum()), **{s: float(x.losses(CHOSEN[s], s, "blind").mean(0)[cond == g].mean()) for s in SOURCES}} for g in np.unique(cond)}
    out["note"] = "Only the first question is confirmatory. The rest is exploratory. Protocol: docs/RESEARCH_PROTOCOL.md, version 2."
    return out


ALL = {"e39_blind": e39_blind, "e15_exclusions": e15_exclusions, "e16_complete_days": e16_complete_days, "e17_fusion": e17_fusion, "e18_seeds": e18_seeds, "e20_selfsupervised": e20_selfsupervised, "e21_detectors": e21_detectors, "e22_missing_inputs": e22_missing_inputs, "e23_corruption": e23_corruption, "e24_regularization": e24_regularization,
       "e25_ensembles": e25_ensembles, "e26_uncertainty": e26_uncertainty, "e27_pareto": e27_pareto, "e28_economics": e28_economics, "e29_retraining": e29_retraining, "e36_margins": e36_margins, "e37_sensor_outage": e37_sensor_outage, "e19_deep": e19_deep}
TITLES = {"e39_blind": "Blind test on 2024 and 2025", "e15_exclusions": "Does the outage rule favour a source?", "e16_complete_days": "Complete against partial days", "e17_fusion": "Both satellites together", "e18_seeds": "Luck of the random seed", "e19_deep": "Deep forecasting models with several seeds", "e20_selfsupervised": "Learning from weather without meter values",
          "e21_detectors": "More fault detectors", "e22_missing_inputs": "One sensor missing", "e23_corruption": "A wrong ground sensor", "e24_regularization": "Which physics penalty matters?", "e25_ensembles": "Combining models", "e26_uncertainty": "Ranges by season, brightness and hour", "e27_pareto": "Accuracy against computing cost",
          "e28_economics": "What is a ground sensor worth?", "e29_retraining": "Retraining policies and drift", "e36_margins": "How the margin decides", "e37_sensor_outage": "Ground sensor outage and recovery"}

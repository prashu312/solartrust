"""Experiments 30 to 35: a second real plant, transfer, federated training, inverter graphs, and tools for maintenance and lifetime records.

Plant 2107 (California, fixed) and plant 9068 (Colorado, single-axis tracker, CdTe) are compared through NASA POWER, the source available for both.
Power is divided by each plant's AC limit, so errors are percentages of that limit.
"""
from __future__ import annotations

import gzip
import io
import json

import numpy as np
import pandas as pd
import pvlib

from . import zoo
from .config import case_dir
from .evalstats import InsufficientData, block_bootstrap
from .studies import SEEDS

PARTS = ("test", "unseen")
FEATURES = ["sun", "kt", "temp", "wind", "elevation", "sun_azimuth", "doy_sin", "doy_cos", "hour_sin", "hour_cos", "physics", "plane"]
XGB = {"n_estimators": 300, "max_depth": 4, "learning_rate": .04, "min_child_weight": 20, "subsample": .8, "colsample_bytree": .8, "reg_lambda": 4.0}
MODULES = [f"module_{a}.{b}_kw" for a in (1, 2) for b in (1, 2, 3, 4)]


def load_9068() -> tuple[pd.DataFrame, dict]:
    p = case_dir() / "verified/plant_9068.csv.gz"
    if not p.exists():
        raise InsufficientData("The dataset of the second plant is not present.", "Build it with scripts/build_independent_data.py 9068.")
    d = pd.read_csv(io.BytesIO(gzip.decompress(p.read_bytes())), index_col=0)
    d.index = pd.to_datetime(d.index, utc=True)
    return d, json.loads(p.with_name("plant_9068.json").read_text(encoding="utf-8"))


def tracker_power(ix, ghi, temp, wind, meta, loss: float) -> tuple[np.ndarray, np.ndarray, pd.DataFrame]:
    """Physics for a horizontal north-south tracker (60 degrees, no backtracking assumed). Returns plane irradiance, AC power and sun geometry."""
    mid = ix + pd.Timedelta("30min")
    s = pvlib.solarposition.get_solarposition(mid, meta["latitude"], meta["longitude"], altitude=meta["elevation_m"])
    zen, az = s.apparent_zenith.to_numpy(), s.azimuth.to_numpy()
    ghi = np.asarray(ghi, float)
    e = pvlib.irradiance.erbs(np.nan_to_num(ghi), s.zenith.to_numpy(), mid)
    t = pvlib.tracking.singleaxis(pd.Series(zen, mid), pd.Series(az, mid), 0, 180, 60, False)
    tilt, saz = t.surface_tilt.fillna(0).to_numpy(), t.surface_azimuth.fillna(180).to_numpy()
    extra = np.asarray(pvlib.irradiance.get_extra_radiation(mid), float)
    r = pvlib.irradiance.get_total_irradiance(tilt, saz, zen, az, np.nan_to_num(e["dni"]), np.nan_to_num(ghi), np.nan_to_num(e["dhi"]), dni_extra=extra, model="haydavies")
    poa = np.where(zen < 90, np.nan_to_num(np.asarray(r["poa_global"], float)), 0)
    poa[np.isnan(ghi)] = np.nan
    tc = pvlib.temperature.sapm_cell(poa, np.asarray(temp, float), np.asarray(wind, float), **pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"]["open_rack_glass_glass"])
    dc = np.clip(meta["dc_kwp"] * poa / 1000 * (1 + meta["gamma_pdc"] * (tc - 25)) * (1 - loss), 0, None)
    lim = meta["ac_capacity_kw"]
    ac = np.clip(np.where(dc > 0, pvlib.inverter.pvwatts(np.maximum(dc, 1e-9), lim / .96, eta_inv_nom=.96), 0), 0, lim)
    return poa, np.where(np.isnan(poa), np.nan, ac), pd.DataFrame({"elevation": 90 - zen, "sun_azimuth": az, "top": np.maximum(extra * np.clip(np.cos(np.radians(zen)), 0, None), 20)}, index=ix)


def _calendar(x, tz):
    doy, h = x.index.tz_convert(tz).dayofyear.to_numpy() / 365.25 * 2 * np.pi, (x.elevation.to_numpy() * 0 + (x.index.tz_convert(tz).hour.to_numpy() + .5)) / 24 * 2 * np.pi
    x["doy_sin"], x["doy_cos"], x["hour_sin"], x["hour_cos"] = np.sin(doy), np.cos(doy), np.sin(h), np.cos(h)
    return x


def sites(c) -> dict[str, dict]:
    f = c.f
    a = pd.DataFrame({"y": f.actual_ac_kw / c.limit, "physics": f.physics_nasa / c.limit, "sun": f.nasa_ghi_wh_m2 / 1000, "kt": f.kt_nasa, "temp": f.temp_nasa, "wind": f.wind_nasa, "elevation": f.elevation, "sun_azimuth": f.sun_azimuth, "plane": f.poa_nasa / 1000}, index=f.index)
    d, meta = load_9068()
    lim = meta["ac_capacity_kw"]
    poa, ac, g = tracker_power(d.index, d.nasa_ghi_wh_m2, d.temp_c, d.wind_ms, meta, c.site.total_loss())
    b = pd.DataFrame({"y": d.meter_kw / lim, "physics": ac / lim, "sun": d.nasa_ghi_wh_m2 / 1000, "kt": np.clip(d.nasa_ghi_wh_m2 / g.top, 0, 1.3), "temp": d.temp_c, "wind": d.wind_ms, "elevation": g.elevation, "sun_azimuth": g.sun_azimuth, "plane": poa / 1000}, index=d.index)
    out = {}
    for k, x, tz, name in (("2107", a, c.tz, "2107, California, fixed tilt"), ("9068", b, meta["timezone"], "9068, Colorado, tracker")):
        x = _calendar(x, tz)
        x = x[(x.elevation > 0) & x.notna().all(axis=1)].copy()
        x["down"] = (x.elevation > 15) & (x.y <= .005)
        out[k] = {"d": x, "tz": tz, "name": name, "limit_kw": c.limit if k == "2107" else lim}
    return out


def part(s, name, clean=False, split=zoo.SPLIT):
    x = zoo.period(s["d"], split[name], s["tz"])
    return x[~x.down] if clean else x


def _day(x, tz):
    return x.index.tz_convert(tz).strftime("%Y-%m-%d").to_numpy()


def _boost(tr, seed, w=None):
    from xgboost import XGBRegressor
    return XGBRegressor(**XGB, n_jobs=zoo.THREADS, random_state=seed, tree_method="hist").fit(tr[FEATURES], tr.y - tr.physics, sample_weight=w)


_hyb = lambda m, x: np.clip(x.physics.to_numpy() + m.predict(x[FEATURES]), 0, 1)


def _scores(S, target, preds, ref):
    out = {}
    for p in PARTS:
        x = part(S[target], p)
        L = {k: np.abs(np.atleast_2d(v[p]) - x.y.to_numpy()) * 100 for k, v in preds.items()}
        out[p] = {"hours": len(x), "models": {k: {"mae_pct": float(v.mean()), "bias_pct": float((np.atleast_2d(preds[k][p]) - x.y.to_numpy()).mean() * 100), "change": None if k == ref else block_bootstrap(v, L[ref], _day(x, S[target]["tz"]), period=zoo.SPLIT[p])} for k, v in L.items()}}
    return out


def e30_other_plant(c) -> dict:
    """Does a model trained at one plant work at the other? Each plant is left out once."""
    S, out = sites(c), {}
    for t, o in (("9068", "2107"), ("2107", "9068")):
        own, oth = part(S[t], "train", True), part(S[o], "train", True)
        P = {k: {p: [] for p in PARTS} for k in ("Physics only", "Trained at the other plant", "Trained at this plant", "Trained at both")}
        for sd in SEEDS:
            m = {"Trained at the other plant": _boost(oth, sd), "Trained at this plant": _boost(own, sd), "Trained at both": _boost(pd.concat([own, oth]), sd)}
            for p in PARTS:
                x = part(S[t], p)
                for k, v in m.items():
                    P[k][p].append(_hyb(v, x))
        for p in PARTS:
            P["Physics only"][p] = [part(S[t], p).physics.to_numpy()]
        out[t] = {"plant": S[t]["name"], "trained_elsewhere_on": S[o]["name"], "ac_limit_kw": S[t]["limit_kw"], "training_hours": {"own": len(own), "other": len(oth)}, **_scores(S, t, P, "Physics only")}
    return {"plants": out, "input_source": "NASA POWER for both plants", "seeds": list(SEEDS), "excluded_plants": {"2105": "Its published meter does not follow its own light sensor (correlation -0.05), so it cannot be used.", "7333": "Its yearly files are 1 to 3.7 GB each; not used on this laptop."},
            "note": "Two plants are enough to show that transfer can fail or work, not to estimate how it does in general."}


def e31_transfer(c) -> dict:
    """How many days of its own data does a plant need? The last days before 2021 are used, as if metering had just begun."""
    S, out = sites(c), {}
    for t, o in (("9068", "2107"), ("2107", "9068")):
        oth, full, rows = part(S[o], "train", True), part(S[t], "train", True), []
        for n in (0, 7, 30, 90, 365, 730):
            own = full[full.index >= pd.Timestamp("2021-01-01", tz=S[t]["tz"]) - pd.Timedelta(days=n)] if n else full.iloc[:0]
            P = {k: {p: [] for p in PARTS} for k in ("Physics only", "Other plant only", "Own days only", "Both, own days count more", "Other plant, rescaled with own days")}
            for sd in SEEDS[:3]:
                src = _boost(oth, sd)
                loc = _boost(own, sd) if len(own) >= 50 else None
                mix = _boost(pd.concat([own, oth]), sd, np.r_[np.full(len(own), max(1.0, min(10.0, len(oth) / max(len(own), 1)))), np.ones(len(oth))]) if len(own) else src
                q = _hyb(src, own) if len(own) else None
                k = float((q @ own.y.to_numpy()) / (q @ q)) if len(own) else 1.0
                for p in PARTS:
                    x = part(S[t], p)
                    P["Other plant only"][p].append(_hyb(src, x))
                    P["Own days only"][p].append(_hyb(loc, x) if loc is not None else x.physics.to_numpy())
                    P["Both, own days count more"][p].append(_hyb(mix, x))
                    P["Other plant, rescaled with own days"][p].append(np.clip(_hyb(src, x) * k, 0, 1))
            for p in PARTS:
                P["Physics only"][p] = [part(S[t], p).physics.to_numpy()]
            r = _scores(S, t, P, "Physics only")
            rows.append({"own_days": n, "own_hours": len(own), **{p: {k: v["mae_pct"] for k, v in r[p]["models"].items()} for p in PARTS}})
        out[t] = {"plant": S[t]["name"], "rows": rows}
    return {"plants": out, "note": "With no own days, 'Own days only' is physics."}


def e32_federated(c, rounds: int = 40) -> dict:
    """Two real plants train one network without sharing hours: only weights and input averages leave a plant."""
    import copy

    import torch
    from torch import nn

    from .nets import seed_all
    S = sites(c)
    names = list(S)
    tr, va = ({k: part(S[k], p, True) for k in names} for p in ("train", "validation"))
    n = {k: len(tr[k]) for k in names}
    tot = sum(n.values())
    mean = sum(n[k] * tr[k][FEATURES].mean().to_numpy() for k in names) / tot                       # shared once: sums, not hours
    std = np.sqrt(sum(n[k] * ((tr[k][FEATURES].to_numpy() - mean) ** 2).mean(0) for k in names) / tot)
    X = lambda d: torch.as_tensor((d[FEATURES].to_numpy() - mean) / std, dtype=torch.float32)
    R = lambda d: torch.as_tensor((d.y - d.physics).to_numpy(), dtype=torch.float32)
    XT, RT, XV, RV = ({k: f(d[k]) for k in names} for f, d in ((X, tr), (R, tr), (X, va), (R, va)))
    torch.set_num_threads(1)                                  # a tiny network is faster on one thread
    net = lambda: nn.Sequential(nn.Linear(len(FEATURES), 32), nn.SiLU(), nn.Linear(32, 32), nn.SiLU(), nn.Linear(32, 1))

    def epoch(m, x, y, g):
        opt = torch.optim.AdamW(m.parameters(), lr=2e-3)
        m.train()
        for b in torch.randperm(len(x), generator=g).split(256):
            loss = ((m(x[b]).squeeze(-1) - y[b]) ** 2).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()

    def val(m, ks):
        with torch.no_grad():
            return float(np.mean([float(((m(XV[k]).squeeze(-1) - RV[k]) ** 2).mean()) for k in ks]))

    def predict(m, x):
        with torch.no_grad():
            return np.clip(x.physics.to_numpy() + m(X(x)).squeeze(-1).numpy(), 0, 1)
    res = {k: {q: {p: [] for p in PARTS} for q in ("Physics only", "Local only", "Federated", "Centralized (all hours pooled)")} for k in names}
    curve = []
    for sd in SEEDS[:3]:
        g = seed_all(sd)
        start = net()
        size = sum(p.numel() for p in start.parameters()) * 4

        def best(step, ks, start=start):
            m = copy.deepcopy(start)
            lo, st, log = val(m, ks), copy.deepcopy(m.state_dict()), []
            for _ in range(rounds):
                m = step(m)
                v = val(m, ks)
                log.append(v)
                if v < lo:
                    lo, st = v, copy.deepcopy(m.state_dict())
            m.load_state_dict(st)
            return m, log

        def local(k, g=g):
            x, y = XT[k], RT[k]
            def step(m):
                epoch(m, x, y, g)
                return m
            return step

        def fed(m, g=g):
            parts = []
            for k in names:
                q = copy.deepcopy(m)
                epoch(q, XT[k], RT[k], g)
                parts.append((n[k] / tot, q.state_dict()))
            m.load_state_dict({q: sum(w * s[q] for w, s in parts) for q in parts[0][1]})
            return m
        pool = torch.cat([XT[k] for k in names]), torch.cat([RT[k] for k in names])

        def central(m, g=g, pool=pool):
            epoch(m, *pool, g)
            return m
        f, log = best(fed, names)
        ce, _ = best(central, names)
        curve.append(log)
        for k in names:
            lo, _ = best(local(k), [k])
            for p in PARTS:
                x = part(S[k], p)
                for q, m in (("Local only", lo), ("Federated", f), ("Centralized (all hours pooled)", ce)):
                    res[k][q][p].append(predict(m, x))
                res[k]["Physics only"][p] = [x.physics.to_numpy()]
    torch.set_num_threads(zoo.THREADS)
    return {"clients": {k: {"plant": S[k]["name"], "training_hours": n[k], **_scores(S, k, res[k], "Local only")} for k in names}, "rounds": rounds, "validation_loss_by_round": np.mean(curve, 0).tolist(), "bytes_per_round": size * 2 * len(names), "total_megabytes": size * 2 * len(names) * rounds / 1e6, "bytes_if_hours_were_shared": tot * (len(FEATURES) + 1) * 4,
            "seeds": list(SEEDS[:3]), "note": "The two clients are two real plants. The exchange is simulated on one computer; no network or encryption is involved. Federated averaging with equal local epochs, weighted by training hours."}


def e33_inverter_graph(c) -> dict:
    """Can the other inverter modules expose a weak one? The graph is inferred from similarity; the real wiring is not published."""
    import torch
    from torch import nn

    from .nets import seed_all
    d, meta = load_9068()
    _, _, g = tracker_power(d.index, d.nasa_ghi_wh_m2, d.temp_c, d.wind_ms, meta, .1)
    d = d[(g.elevation > 5) & d[MODULES].notna().all(axis=1)]
    k0 = zoo.period(d, zoo.SPLIT["train"], meta["timezone"])
    k0 = k0[(k0[MODULES] > 1).all(axis=1)]
    cap = k0[MODULES].quantile(.98)
    Z = lambda q: (q[MODULES] / cap).to_numpy(np.float32)
    A = Z(k0)
    dev = A - A.mean(1, keepdims=True)
    corr = np.corrcoef(dev.T)
    near = np.argsort(-np.where(np.eye(8, dtype=bool), -9, corr), 1)[:, :4]
    adj = np.zeros((8, 8), bool)
    adj[np.repeat(np.arange(8), 4), near.ravel()] = True
    others = ~np.eye(8, dtype=bool)

    class Neighbours(nn.Module):
        """One round of message passing. A module's own reading is never an input to its own estimate."""

        def __init__(s, attention):
            super().__init__()
            s.node, s.msg, s.att, s.out = nn.Embedding(8, 6), nn.Linear(7, 16), nn.Linear(12, 1) if attention else None, nn.Sequential(nn.Linear(23, 16), nn.SiLU(), nn.Linear(16, 1))

        def forward(s, x, mask):
            e = s.node(torch.arange(8))
            m = torch.tanh(s.msg(torch.cat([x[..., None], e.expand(len(x), 8, 6)], -1)))
            if s.att is None:
                w = mask.float() / mask.sum(1, keepdim=True)
            else:
                w = torch.softmax(s.att(torch.cat([e[:, None].expand(8, 8, 6), e[None].expand(8, 8, 6)], -1)).squeeze(-1).masked_fill(~mask, float("-inf")), 1)
            level = (x @ w.T)[..., None]
            return level.squeeze(-1) + s.out(torch.cat([torch.einsum("ij,njk->nik", w, m), e.expand(len(x), 8, 6), level], -1)).squeeze(-1)

    def train(att, mask, seed):
        gen = seed_all(seed)
        m, X, M = Neighbours(att), torch.as_tensor(A), torch.as_tensor(mask)
        opt = torch.optim.AdamW(m.parameters(), lr=3e-3)
        for _ in range(25):
            for b in torch.randperm(len(X), generator=gen).split(256):
                loss = (m(X[b], M) - X[b]).abs().mean()
                opt.zero_grad()
                loss.backward()
                opt.step()
        return lambda q: m(torch.as_tensor(q), M).detach().numpy()
    est = {"Median of the other modules": lambda q: np.stack([np.median(q[:, others[i]], 1) for i in range(8)], 1), "Graph convolution, inferred graph": train(False, adj, zoo.SEED), "Graph attention, all modules": train(True, others, zoo.SEED)}
    day = lambda q: q.index.tz_convert(meta["timezone"]).strftime("%Y-%m-%d").to_numpy()

    def ratios(q, x, f):
        p = pd.DataFrame(f(x)).groupby(day(q)).sum()
        return 1 - pd.DataFrame(x).groupby(day(q)).sum().to_numpy() / np.maximum(p.to_numpy(), .1)
    cal = zoo.period(d, zoo.SPLIT["calibration"], meta["timezone"])
    te = pd.concat([zoo.period(d, zoo.SPLIT[p], meta["timezone"]) for p in PARTS])
    xt, rng = Z(te), np.random.default_rng(zoo.SEED)
    who = rng.integers(0, 8, len(set(day(te))))
    code = pd.factorize(day(te), sort=True)[0]
    out = {}
    pm = xt.mean(1)
    for name, f in est.items():
        th = np.quantile(ratios(cal, Z(cal), f), .95, axis=0)
        r0 = ratios(te, xt, f)
        row = {"error_pct_of_module_capacity": float(np.abs(f(xt) - xt).mean() * 100), "false_alarm_pct_of_module_days": float((r0 > th).mean() * 100), "detected_pct": {}, "right_module_pct": {}}
        for loss in (5, 10, 20, 30, 50):
            x = xt.copy()
            x[np.arange(len(x)), who[code]] *= 1 - loss / 100
            r = ratios(te, x, f)
            hit = r[np.arange(len(r)), who] > th[who]
            row["detected_pct"][f"{loss}%"], row["right_module_pct"][f"{loss}%"] = float(hit.mean() * 100), float(((r - th).argmax(1) == who).mean() * 100)
        out[name] = row
    return {"methods": out, "days": len(who), "module_hours": int(xt.size), "inferred_edges": [[MODULES[i][7:10], [MODULES[j][7:10] for j in near[i]]] for i in range(8)], "effect_on_whole_plant": {f"{x}%": float(x / 8) for x in (5, 10, 20, 30, 50)}, "mean_output_pct": float(pm.mean() * 100),
            "note": "Plant 9068, eight real inverter modules. One random module per day is reduced on a copy. The graph is a statistical one built from training correlations; it is not the electrical wiring. A 20% loss of one module is only 2.5% of the plant, which plant-level monitoring cannot see."}


# ------------------------------------------------------------------ tools for records that this project does not have
def interrupted_series(index_by_day: pd.Series, event: str, days: int = 60, gap: int = 1) -> dict:
    """Change of a weather-corrected index after a dated event: segmented regression with Newey-West errors."""
    import statsmodels.api as sm
    x = index_by_day.dropna()
    t = (x.index - pd.Timestamp(event)).days.to_numpy()
    k = (np.abs(t) <= days) & ((t < 0) | (t >= gap))
    if (t[k] < 0).sum() < 15 or (t[k] >= 0).sum() < 15:
        raise InsufficientData("Fewer than 15 usable days on one side of the event.", "Choose another event or a longer window.")
    after = (t[k] >= 0).astype(float)
    m = sm.OLS(x.to_numpy()[k], np.c_[np.ones(k.sum()), t[k] / 30, after]).fit(cov_type="HAC", cov_kwds={"maxlags": 7})
    lo, hi = m.conf_int()[2]
    return {"level_change": float(m.params[2]), "ci": [float(lo), float(hi)], "p_value": float(m.pvalues[2]), "days_before": int((t[k] < 0).sum()), "days_after": int((t[k] >= 0).sum())}


def difference_in_differences(treated: pd.Series, control: pd.Series, event: str, days: int = 60) -> dict:
    """The same event test on treated minus control, so that causes shared by both plants cancel."""
    d = (treated - control).dropna()
    pre = d[(d.index < event) & (d.index >= pd.Timestamp(event) - pd.Timedelta(days=days))]
    slope = float(np.polyfit(np.arange(len(pre)) / 30, pre, 1)[0]) if len(pre) > 15 else None
    return interrupted_series(d, event, days) | {"trend_difference_before_per_month": slope}


def survival(records: pd.DataFrame) -> dict:
    """Kaplan-Meier and Weibull from equipment records with columns equipment_id, start, end, failed (1 failure, 0 still working or replaced for another reason)."""
    from scipy import optimize
    need = {"equipment_id", "start", "end", "failed"}
    if not need <= set(records):
        raise ValueError("The file needs the columns " + ", ".join(sorted(need)))
    t = (pd.to_datetime(records.end) - pd.to_datetime(records.start)).dt.days.to_numpy(float) / 365.25
    f = records.failed.astype(int).to_numpy()
    if (t <= 0).any() or not set(f) <= {0, 1}:
        raise ValueError("Every end date must be after its start, and failed must be 0 or 1.")
    if f.sum() < 5:
        raise InsufficientData(f"Only {int(f.sum())} failures are recorded; at least 5 are needed.", "Add records, including equipment that is still working.")
    s, var, rows = 1.0, 0.0, []
    for u in np.unique(t[f == 1]):
        n, d = int((t >= u).sum()), int(((t == u) & (f == 1)).sum())
        s *= 1 - d / n
        var += d / (n * (n - d)) if n > d else 0
        h = 1.96 * s * np.sqrt(var)
        rows.append({"years": float(u), "at_risk": n, "failures": d, "survival": s, "ci": [max(0.0, s - h), min(1.0, s + h)]})
    nll = lambda p: -(f * (p[0] - p[1] + (np.exp(p[0]) - 1) * (np.log(t) - p[1])) - np.exp(np.exp(p[0]) * (np.log(t) - p[1]))).sum()
    q = optimize.minimize(nll, [0.0, np.log(t.mean() * len(t) / f.sum())], method="Nelder-Mead", options={"xatol": 1e-6, "fatol": 1e-8, "maxiter": 4000})
    shape, scale = float(np.exp(q.x[0])), float(np.exp(q.x[1]))
    out = {"units": len(t), "failures": int(f.sum()), "still_working": int((f == 0).sum()), "kaplan_meier": rows, "weibull": {"shape": shape, "scale_years": scale, "median_life_years": scale * np.log(2) ** (1 / shape), "wear_out": shape > 1}}
    extra = [k for k in records if k not in need and pd.api.types.is_numeric_dtype(records[k]) and records[k].nunique() > 1]
    if extra and f.sum() >= 10 * len(extra):
        from statsmodels.duration.hazard_regression import PHReg
        z = (records[extra] - records[extra].mean()) / records[extra].std()
        m = PHReg(t, z, status=f).fit()
        out["cox"] = {k: {"hazard_ratio_per_sd": float(np.exp(b)), "p_value": float(p)} for k, b, p in zip(extra, m.params, m.pvalues)}
    return out


def e34_causal(c) -> dict:
    """No maintenance dates are published for this plant, so no effect can be estimated. What can be tested is how often the method raises a false effect."""
    from .studies import daily_index
    x = daily_index(c, "nsrdb")
    rng, hits, n = np.random.default_rng(zoo.SEED), 0, 0
    size = []
    for d in rng.choice(x.index[90:-90], 200, replace=False):
        try:
            r = interrupted_series(x, str(pd.Timestamp(d).date()))
        except InsufficientData:
            continue
        n += 1
        hits += r["p_value"] < .05
        size.append(r["ci"][1] - r["ci"][0])
    return {"status": "BLOCKED_BY_DATA", "missing": "Dated cleaning, repair or replacement records for the plant.", "placebo": {"random_dates": n, "false_effects_pct": hits / max(n, 1) * 100, "expected_pct": 5.0, "median_interval_width": float(np.median(size)) if size else None},
            "note": "The placebo test uses random dates on which nothing is known to have happened. If far more than 5% look like effects, a single before-and-after comparison must not be trusted at this plant without a control."}


def e35_lifetime(c) -> dict:
    return {"status": "BLOCKED_BY_DATA", "missing": "Equipment identifiers with commissioning, failure or replacement dates, and which units still work.", "implemented": ["Kaplan-Meier with 95% bands", "Weibull maximum likelihood with censoring", "Cox proportional hazards when there are at least ten failures per variable"], "note": "A falling power trend is not a lifetime. No remaining useful life is stated for this plant."}


ALL = {"e30_other_plant": e30_other_plant, "e31_transfer": e31_transfer, "e32_federated": e32_federated, "e33_inverter_graph": e33_inverter_graph, "e34_causal": e34_causal, "e35_lifetime": e35_lifetime}
TITLES = {"e30_other_plant": "A model from another plant", "e31_transfer": "How many own days are needed?", "e32_federated": "Learning together without sharing hours", "e33_inverter_graph": "Inverters checking each other", "e34_causal": "Maintenance effect (placebo test only)", "e35_lifetime": "Equipment lifetime (needs records)"}

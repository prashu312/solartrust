"""Untouched-test evaluation, rule comparison and controlled injection experiments."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import events as ev
from . import ml
from .analysis import add_predictions, build_frame

RULES = ("fixed_pct", "physics_band", "ml_band")


def _healthy_days(f: pd.DataFrame, tz: str) -> list:
    """Complete days whose energy is within 15% of the learned estimate. Disclosed as a screening choice, not a label."""
    c = f[f.lit]
    day = c.index.tz_convert(tz).date
    g = c.groupby(day)
    s = pd.DataFrame({"cov": g.comparable.mean(), "m": g.measured_kw.sum(), "p": g.ml_kw.sum(), "n": g.alertable.sum()})
    ok = s[(s["cov"] == 1) & (s.n >= 12) & ((s.m / s.p - 1).abs() <= 0.15)]
    return list(ok.index)


def injection_experiment(f: pd.DataFrame, tz: str, minutes: int, n_days: int = 80, seed: int = ml.SEED) -> dict:
    """Change measured values on copies of healthy test days, 10:00-16:00 local, and score each rule against the injected label."""
    days = _healthy_days(f, tz)
    rng = np.random.default_rng(seed)
    pick = sorted(rng.choice(len(days), min(n_days, len(days)), replace=False))
    local = f.index.tz_convert(tz)
    out: dict = {"healthy_days_available": len(days), "days_tested": len(pick), "window": "10:00-16:00 local", "selection_seed": seed, "cases": {}}
    base_alert = {r: 0 for r in RULES}
    stats = {k: {r: {"hit": 0, "delay": []} for r in RULES} for k in ("reduction_30pct", "complete_outage", "missing_readings")}
    gaps_seen = 0
    for i in pick:
        d = f[local.date == days[i]]
        dl = d.index.tz_convert(tz)
        win = (dl.hour >= 10) & (dl.hour < 16)
        t0 = d.index[win][0]
        for r, m in ev.rule_masks(d).items():
            base_alert[r] += bool(ev.group_events(d, m))
        for case in stats:
            c = d.copy()
            if case == "reduction_30pct":
                c.loc[win, "measured_kw"] *= 0.7
            elif case == "complete_outage":
                c.loc[win, "measured_kw"] = 0.0
            else:
                c.loc[win, "measured_kw"] = np.nan
                c.loc[win, "meter_status"] = "missing"
                c.loc[win, ["comparable", "alertable"]] = False
                gaps_seen += any(g["start"] == t0 for g in ev.sensor_gaps(c, minutes))
            for r, m in ev.rule_masks(c).items():
                hits = [s for s in ev.group_events(c, m) if c.index[s[1]] >= t0 and win[s[0]:s[1] + 1].any()]
                if hits:
                    stats[case][r]["hit"] += 1
                    conf = max(c.index[hits[0][2]], t0)
                    stats[case][r]["delay"].append((conf - t0).total_seconds() / 60 + minutes)
    n = len(pick)
    out["alerts_before_injection_pct"] = {r: 100 * base_alert[r] / n for r in RULES}
    for case, s in stats.items():
        out["cases"][case] = {r: {"flagged_pct": 100 * v["hit"] / n, "median_delay_min": float(np.median(v["delay"])) if v["delay"] else None}
                              for r, v in s.items()}
    out["cases"]["missing_readings"]["reported_as_sensor_gap_pct"] = 100 * gaps_seen / n
    return out


def detection_by_size(f: pd.DataFrame, tz: str, percents=(10, 20, 30, 40, 50), n_days: int = 80, seed: int = ml.SEED) -> dict:
    """Share of healthy test days on which the learned rule flags a 10:00-16:00 loss of each size."""
    days = _healthy_days(f, tz)
    pick = sorted(np.random.default_rng(seed).choice(len(days), min(n_days, len(days)), replace=False))
    local, out = f.index.tz_convert(tz), {}
    for p in percents:
        n = 0
        for i in pick:
            c = f[local.date == days[i]].copy()
            hour = c.index.tz_convert(tz).hour
            win = (hour >= 10) & (hour < 16)
            c.loc[win, "measured_kw"] *= 1 - p / 100
            n += any(win[a:b + 1].any() for a, b, _ in ev.group_events(c, ev.rule_masks(c)["ml_band"]))
        out[str(p)] = 100 * n / len(pick)
    return out


def alert_frequency(f: pd.DataFrame, tz: str) -> dict:
    lit_days = len(set(f.index[f.lit].tz_convert(tz).date))
    out = {}
    for r, m in ev.rule_masks(f).items():
        spans = ev.group_events(f, m)
        days = set()
        for a, b, _ in spans:
            days |= set(f.index[a:b + 1][((m == 1) & f.alertable).iloc[a:b + 1]].tz_convert(tz).date)
        out[r] = {"events": len(spans), "days_with_alert": len(days), "alert_days_per_100": 100 * len(days) / max(lit_days, 1)}
    return out


def evaluate(f: pd.DataFrame, tz: str, minutes: int, limit: float, split: dict, labels: list[dict] | None = None) -> dict:
    """f: test-period frame with predictions. labels: independently corroborated outages (local dates, inclusive)."""
    s, e = (pd.Timestamp(split[k], tz=tz) for k in ("cal_end", "test_end"))
    f = f[(f.index >= s) & (f.index < e)]
    v = f[f.comparable & f.lit]
    lab = pd.Series(False, index=f.index)
    for x in labels or []:
        lab |= (f.index >= pd.Timestamp(x["start"], tz=tz)) & (f.index < pd.Timestamp(x["end"], tz=tz) + pd.Timedelta("1D"))

    def pair(d):
        y = d.measured_kw.to_numpy()
        return {"physics": ml.metrics(y, d.physics_kw.to_numpy(), d.physics_lo.to_numpy(), d.physics_hi.to_numpy()),
                "ml": ml.metrics(y, d.ml_kw.to_numpy(), d.ml_lo.to_numpy(), d.ml_hi.to_numpy())}
    out = {"test_period": [split["cal_end"], split["test_end"]], "all_daylight": pair(v), "excluding_labelled_outage": pair(v[~lab[v.index]]),
           "by_quarter": {f"Q{q}": pair(d) for q, d in v[~lab[v.index]].groupby(v[~lab[v.index]].index.tz_convert(tz).quarter)},
           "observed_alert_frequency": alert_frequency(f, tz), "injection": injection_experiment(f[~lab], tz, minutes),
           "detection_by_loss_pct": detection_by_size(f[~lab], tz)}
    known = []
    for x in labels or []:
        a, b = pd.Timestamp(x["start"], tz=tz), pd.Timestamp(x["end"], tz=tz) + pd.Timedelta("1D")
        row = {**x, "rules": {}}
        for r, m in ev.rule_masks(f).items():
            hits = [k for k in ev.group_events(f, m) if f.index[k[1]] >= a and f.index[k[0]] < b]
            row["rules"][r] = {"detected": bool(hits), "first_confirmed": str(f.index[hits[0][2]].tz_convert(tz) + pd.Timedelta(f"{minutes}min")) if hits else None}
        known.append(row)
    out["labelled_outages"] = known
    out["observed_alert_frequency_outside_labels"] = alert_frequency(f[~lab], tz)
    return out


def full_frame(meter, weather, spec, split, tz):
    s, e = (pd.Timestamp(split[k], tz=tz).tz_convert("UTC") for k in ("train_start", "test_end"))
    return build_frame(meter, weather, spec, s, e)


def run_all(meter, weather, spec, split, tz, labels) -> tuple[dict, dict, pd.DataFrame]:
    f, minutes = full_frame(meter, weather, spec, split, tz)
    fitted = ml.train(f, tz, spec.ac_limit_kw, split)
    test = f[f.index >= pd.Timestamp(split["cal_end"], tz=tz)]
    p = add_predictions(test, fitted, tz, spec.ac_limit_kw)
    return fitted, evaluate(p, tz, minutes, spec.ac_limit_kw, split, labels), p

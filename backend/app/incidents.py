"""Incident detection on the hourly record, the real-data investigation, and controlled fault injection on isolated copies."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import select

from . import studies, zoo
from .db import Incident, now
from .insight import clean
from .pipelines import SOURCE_NAMES, SOURCES
from .service import Problem
from .workspace import MIN_RUN, Workspace, group, rule_frame

STATUSES = {"new": "New", "acknowledged": "Acknowledged", "investigating": "Under investigation", "maintenance_requested": "Maintenance requested", "confirmed_fault": "Confirmed fault", "false_alarm": "False alarm", "unresolved": "Unresolved", "resolved": "Resolved"}


def detectors(w: Workspace) -> studies.DayDetectors:
    if "det" not in w.memo:
        w.memo["det"] = studies.DayDetectors(w.c, nets=False)
    return w.memo["det"]


def describe(w: Workspace, r: pd.DataFrame, span) -> dict:
    a, b, c = span
    x = r.iloc[a:b + 1]
    v = x[x.alertable]
    d = w.f.loc[x.index]
    gap = float((v.expected_kw - v.measured_kw).sum())
    share = gap / float(v.expected_kw.sum()) if len(v) else 0
    zero = float((v.measured_kw <= .01 * v.expected_kw).mean())
    typical = 4000 * w.site.dc_kwp / 892.8
    sev = "high" if gap > typical or (zero > .8 and gap > .25 * typical) else "medium" if gap > .2 * typical or share > .5 else "low"
    lit = d.elevation > 0
    ground = float(d.ground_poa_wm2[lit].notna().mean() * 100)
    ev = [f"Measured {float(v.measured_kw.sum()):,.0f} kWh against {float(v.expected_kw.sum()):,.0f} kWh expected from satellite weather.", f"Satellite irradiance in the panel plane averaged {float(d.poa_nsrdb[lit].mean()):.0f} W/m2.",
          f"The ground sensor was available for {ground:.0f}% of these daylight hours."]
    con = []
    if ground > 20:
        g, n = float(d.ground_poa_wm2[lit].mean()), float(d.poa_nsrdb[lit & d.ground_poa_wm2.notna()].mean())
        (ev if g > .75 * n else con).append(f"The ground sensor averaged {g:.0f} W/m2, against {n:.0f} from the satellite.")
        gp = d.pred_ground[lit].notna()
        gs = float(d.pred_ground[lit][gp].sum() - d.actual_ac_kw[lit][gp].sum())
        (ev if gs > .4 * gap else con).append(f"The ground-sensor model puts the gap at {gs:,.0f} kWh.")
    if d.nsrdb_flagged[lit].mean() > .5:
        con.append("Most satellite samples here were filled by the provider, so the expected value is less certain.")
    hyp = []
    if zero > .8:
        hyp += [("Whole-plant shutdown or grid interruption", "Output is zero across the site", "Check grid, breaker and inverter event logs"), ("Meter or data-logger failure", "A dead meter also reads zero", "Compare inverter readings and the utility meter")]
    else:
        hot = float(d.nsrdb_temp_c[lit].max()) > 35
        hyp += [("Some inverters offline", f"Output is {share * 100:.0f}% low while sunlight is present", "Look for inverters with no output"), ("Soiling or partial shading", "Loss is partial", "Inspect the modules; compare before and after cleaning")]
        if hot:
            hyp.append(("Thermal derating", f"Air temperature reached {float(d.nsrdb_temp_c[lit].max()):.0f} degC", "Check inverter temperatures and derating logs"))
        if float(d.nsrdb_ghi_wm2[lit].std() / max(d.nsrdb_ghi_wm2[lit].mean(), 1)) > .6 or con:
            hyp.append(("Satellite missed local cloud or smoke", "Weather estimates vary or disagree here", "Compare the ground sensor or a sky camera"))
    return clean({"rule": f"At least {MIN_RUN} daylight hours in a row on one day below the 90% range of the satellite model", "start": x.index[0].isoformat(), "end": (x.index[-1] + pd.Timedelta("1h")).isoformat(), "confirmed_at": (r.index[c] + pd.Timedelta("1h")).isoformat(), "hours": len(v), "expected_kwh": float(v.expected_kw.sum()), "measured_kwh": float(v.measured_kw.sum()),
                  "gap_kwh": gap, "gap_pct": share * 100, "gap_low_kwh": max(0.0, float((v.lo - v.measured_kw).sum())), "gap_high_kwh": float((v.hi - v.measured_kw).sum()), "zero_pct": zero * 100, "anomaly_score": float(((v.expected_kw - v.measured_kw) / (v.expected_kw - v.lo).clip(lower=1)).mean()), "kind": "zero output" if zero > .8 else "low output", "severity": sev,
                  "evidence": ev, "conflicting": con, "hypotheses": [{"cause": a, "why": b, "check": c} for a, b, c in hyp], "ranking_note": "Causes are listed by how well they fit the observations. No probabilities are given because there are no labelled faults to estimate them from."})


def detect(w: Workspace) -> list[dict]:
    """Incidents over the whole record, plus which daily detectors agree. Hours before July 2021 were used to build the models."""
    r = rule_frame(w, w.f)
    out = [(s, describe(w, r, s)) for s in group(r)]
    det = detectors(w)
    days = {}
    tab = studies.day_table(w.c, w.c.pairs, det.models)
    fl = det.flags(tab)
    for i, k in enumerate(tab.index):
        days[k] = [n for n, v in fl.items() if v[i]]
    for _, d in out:
        ks = pd.date_range(pd.Timestamp(d["start"]).tz_convert(w.tz).normalize(), pd.Timestamp(d["end"]).tz_convert(w.tz).normalize(), freq="D").strftime("%Y-%m-%d")
        seen = [k for k in ks if k in days]
        d["algorithms"] = sorted({n for k in seen for n in days[k]})
        d["algorithm_days"] = len(seen)
        d["model_period"] = "in-sample" if pd.Timestamp(d["start"]) < pd.Timestamp(zoo.SPLIT["test"][0], tz=w.tz) else "held out"
    return [d for _, d in out]


def store(s, w: Workspace) -> int:
    n = 0
    have = {(i.start_ts, i.end_ts) for i in s.scalars(select(Incident).where(Incident.plant_id == w.plant_id, ~Incident.simulated))}
    for d in detect(w):
        a, b = (int(pd.Timestamp(d[k]).timestamp()) for k in ("start", "end"))
        if (a, b) not in have:
            s.add(Incident(plant_id=w.plant_id, start_ts=a, end_ts=b, severity=d["severity"], detail=d, history=[]))
            n += 1
    return n


def view(i: Incident) -> dict:
    return {"id": i.id, "severity": i.severity, "status": i.status, "status_label": STATUSES[i.status], "simulated": i.simulated, "history": i.history, **i.detail}


def act(i: Incident, status: str | None, note: str, who: str) -> None:
    if status and status not in STATUSES:
        raise Problem(422, "bad_status", "Unknown incident status.")
    if not status and not note.strip():
        raise Problem(422, "empty_action", "Choose a status or write a note.")
    i.history = [*i.history, {"at": now(), "by": who, "from": i.status, "to": status or i.status, "note": note.strip()}]
    if status:
        i.status = status


def investigate(w: Workspace) -> dict:
    """The two groups of real observations that need judgement, recalculated from the records with context."""
    f = w.f
    zero = f[f.check_zero_ac_sunny]
    over = f[f.check_meter_over_662kw]
    prim = f.index < pd.Timestamp("2023-01-01", tz=w.tz)
    day = lambda d: d.index.tz_convert(w.tz).strftime("%Y-%m-%d")
    z = []
    for k, g in zero.groupby(day(zero)):
        near = f.loc[(f.index >= g.index[0] - pd.Timedelta("3h")) & (f.index <= g.index[-1] + pd.Timedelta("3h"))]
        z.append({"day": k, "hours": len(g), "first": g.index[0].tz_convert(w.tz).isoformat(), "last": g.index[-1].tz_convert(w.tz).isoformat(), "mean_ground_poa": float(g.ground_poa_wm2.mean()), "mean_nsrdb_poa": float(g.poa_nsrdb.mean()), "expected_kwh": float(g.pred_nsrdb.sum()), "output_before": float(near.actual_ac_kw.iloc[0]), "output_after": float(near.actual_ac_kw.iloc[-1])})
    v = over.actual_ac_kw
    h = np.histogram(f.actual_ac_kw[f.actual_ac_kw > 600], bins=np.arange(600, 725, 5))
    return clean({"zero_output": {"count": len(zero), "count_2019_2022": int((f.check_zero_ac_sunny & prim).sum()), "days": z, "reading": "Both the ground sensor and the satellite saw strong sun, so weather does not explain the zeros. Whole-site shutdown, grid loss and meter failure remain possible. The data alone cannot separate them."},
                  "over_nominal": {"count": len(over), "count_2019_2022": int((f.check_meter_over_662kw & prim).sum()), "nominal_kw": 662.4, "highest_kw": float(v.max()), "median_kw": float(v.median()), "share_within_700_710_pct": float(((f.actual_ac_kw > 690)).sum() / max(len(over), 1) * 100), "by_year": {str(k): int(n) for k, n in over.groupby(over.index.tz_convert(w.tz).year).size().items()},
                                   "histogram": {"edges": h[1].tolist(), "counts": h[0].tolist()}, "mean_temp_c": float(over.nsrdb_temp_c.mean()),
                                   "reading": "Readings pile up just below 710 kW and never pass it. That pattern fits inverters that may exceed their nominal rating by about 7%, not random meter error. SolarTrust therefore uses 706 kW as the limit and reports results for 662.4 and 720 kW as well."}})


FAULT_KINDS = ("reduction", "shutdown", "intermittent", "meter_bias", "gradual", "sensor_disconnection", "missing")


def inject(w: Workspace, start: str, end: str, kind: str, percent: float, from_hour: int, to_hour: int, seed: int = zoo.SEED) -> dict:
    """Change a copy of the measured series and rerun every detector. The stored record is never touched."""
    if kind not in FAULT_KINDS:
        raise Problem(422, "bad_fault", "Unknown fault type.")
    d = w.window(start, end).copy()
    before = d.actual_ac_kw.copy()
    loc = d.index.tz_convert(w.tz)
    sel = (loc.hour >= from_hour) & (loc.hour < to_hour) & d.actual_ac_kw.notna().to_numpy()
    if not sel.any():
        raise Problem(409, "nothing_to_change", "There are no meter readings in the chosen hours.")
    rng, k = np.random.default_rng(seed), percent / 100
    y = d.actual_ac_kw.to_numpy().copy()
    if kind == "reduction":
        y[sel] *= 1 - k
    elif kind == "shutdown":
        y[sel] = 0
    elif kind == "intermittent":
        y[sel] = np.where(rng.random(sel.sum()) < .5, y[sel] * (1 - k), y[sel])
    elif kind == "meter_bias":
        y[sel] *= 1 + k
    elif kind == "gradual":
        t = np.linspace(0, 1, sel.sum())
        y[sel] *= 1 - k * t
    elif kind == "missing":
        y[sel] = np.nan
    if kind == "sensor_disconnection":
        d.loc[sel, "ground_poa_wm2"] = 0.0
        d.loc[sel, "poa_ground"] = 0.0
        d["pred_ground"] = w.models["ground"].predict(d)
    d["actual_ac_kw"] = y
    r0, r1 = rule_frame(w, d, measured=before), rule_frame(w, d)
    s0, s1 = group(r0), group(r1)
    det = detectors(w)
    full = d[zoo.paired(d) | (d.ground_poa_wm2.notna() & d.actual_ac_kw.notna() & (d.elevation > 0))]
    algos = []
    tab = studies.day_table(w.c, full, det.models)
    if len(tab):
        base = full.copy()
        base["actual_ac_kw"] = before.reindex(full.index)
        t0 = studies.day_table(w.c, base, det.models)
        f0, f1 = det.flags(t0), det.flags(tab)
        algos = [{"name": n, "days_flagged_before": int(f0[n].sum()) if n in f0 else None, "days_flagged_after": int(f1[n].sum()), "days": len(tab)} for n in f1]
    changed = int((~np.isclose(np.nan_to_num(y, nan=-1), np.nan_to_num(before.to_numpy(), nan=-1))).sum())
    new = [describe(w, r1, s) for s in s1 if s not in s0]
    return clean({"kind": kind, "percent": percent, "window": [start, end], "hours": f"{from_hour}:00-{to_hour}:00", "readings_changed": changed, "energy_before_kwh": float(np.nansum(before)), "energy_after_kwh": float(np.nansum(y)), "incidents_before": len(s0), "incidents_after": len(s1), "incidents": new,
                  "delay_hours": None if not new else (pd.Timestamp(new[0]["confirmed_at"]) - d.index[sel][0]).total_seconds() / 3600, "algorithms": algos, "missing_daylight_hours": int(((d.elevation > 0) & np.isnan(y)).sum()),
                  "series": {"time": [int(t) * 1000 for t in d.index.as_unit("s").asi8], "original": before.tolist(), "altered": y.tolist(), "expected": d.pred_nsrdb.tolist(), "lo": d["lo0.9_nsrdb"].tolist(), "hi": d["hi0.9_nsrdb"].tolist()}, "simulated": True})


def drift(w: Workspace) -> dict:
    return studies.e14_drift(w.c)


__all__ = ["SOURCES", "SOURCE_NAMES"]

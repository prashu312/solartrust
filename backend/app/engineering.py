"""Digital twin, what-if simulation, Monte Carlo, finance, degradation outlook, sensor-cost comparison and maintenance planning."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import optimize, stats

from .pipelines import MET, SOURCES, Site, geometry, plane_of_array, power, source_poa
from .service import Problem

NEUTRAL = {"tilt": None, "azimuth": None, "capacity_pct": 0.0, "irradiance_pct": 0.0, "temperature_c": 0.0, "wind_pct": 0.0, "soiling_pct": 0.0, "shading_pct": 0.0, "degradation_pct": 0.0, "module_power_pct": 0.0, "inverter_efficiency": None, "ac_limit_kw": None, "downtime_days": 0.0, "downtime_mode": "spread", "downtime_start": None, "downtime_seed": 1}


def modified(site: Site, m: dict) -> Site:
    """Permanent changes to the plant. Soiling, shading and ageing act on irradiance or DC power later, once each."""
    kw = {k: m[k] for k in ("tilt", "azimuth", "inverter_efficiency", "ac_limit_kw") if m.get(k) is not None}
    f = (1 + m.get("capacity_pct", 0) / 100)
    if f != 1 and "ac_limit_kw" not in kw:
        kw["ac_limit_kw"] = site.ac_limit_kw * f              # inverters are expanded with the array
    return site.but(dc_kwp=site.dc_kwp * f * (1 + m.get("module_power_pct", 0) / 100) * (1 - m.get("degradation_pct", 0) / 100), **kw)


def twin(site: Site, when: pd.DatetimeIndex, d: pd.DataFrame | None, source: str, m: dict, manual: dict | None = None) -> pd.DataFrame:
    """Plant state for each hour in `when`. source: ground, nasa, nsrdb (rows of d) or manual (GHI, temperature, wind)."""
    new = modified(site, m)
    beam = diff = None
    if source == "manual":
        n = len(when)
        ghi = np.full(n, float(manual["ghi"]))
        t, w = np.full(n, float(manual["temp_c"])), np.full(n, float(manual["wind_ms"]))
        g = plane_of_array(new, when, ghi)
        poa, beam, diff = g.poa.to_numpy(), g.beam.to_numpy(), (g.diffuse + g.ground_reflected).to_numpy()
        lit = geometry(new, when).extra_ghi.to_numpy() > 0
        poa = np.where(lit, poa, 0)
    else:
        d = d.reindex(when)
        t, w = (d[c].to_numpy(float) for c in MET[source])
        if source == "ground":
            poa = d.ground_poa_wm2.to_numpy(float)
            if new.tilt != site.tilt or new.azimuth != site.azimuth:
                a, b = (source_poa(x, d, "nsrdb").to_numpy() for x in (new, site))       # a tilted sensor reading cannot be re-tilted directly
                poa = poa * np.divide(a, b, out=np.ones_like(a), where=b > 5)
        else:
            args = (d.nasa_ghi_wh_m2.to_numpy(float),) if source == "nasa" else tuple(d[f"nsrdb_{k}_wm2"].to_numpy(float) for k in ("ghi", "dni", "dhi"))
            g = plane_of_array(new, when, *args)
            poa, beam, diff = g.poa.to_numpy(), g.beam.to_numpy(), (g.diffuse + g.ground_reflected).to_numpy()
    k = 1 + m.get("irradiance_pct", 0) / 100
    clean = poa * k
    keep = (1 - m.get("soiling_pct", 0) / 100) * (1 - m.get("shading_pct", 0) / 100)
    t, w = t + m.get("temperature_c", 0), w * (1 + m.get("wind_pct", 0) / 100)
    p, unshaded = power(new, clean * keep, t, w), power(new, clean, t, w)
    geo = geometry(new, when)
    out = pd.DataFrame({"elevation": geo.elevation.to_numpy(), "sun_azimuth": geo.sun_azimuth.to_numpy(), "poa": clean, "poa_after_dirt_and_shade": clean * keep, "temp_c": t, "wind_ms": w, "cell_temp_c": p.cell_temp.to_numpy(), "dc_kw": p.dc_kw.to_numpy(), "ac_kw": p.ac_kw.to_numpy(),
                        "thermal_loss_kw": (p.dc_raw_kw / (1 + new.gamma_pdc * (p.cell_temp - 25)) - p.dc_raw_kw).to_numpy() * (1 - new.total_loss()), "dirt_and_shade_loss_kw": (unshaded.ac_kw - p.ac_kw).to_numpy(), "clipped": p.clipped.to_numpy()}, index=when)
    if beam is not None:
        out["beam"], out["diffuse"] = beam * k, diff * k
    return out


AVAILABILITY = ("spread", "block", "random")


def availability(index: pd.DatetimeIndex, tz: str, days: float, mode: str = "spread", start: str | None = None, seed: int = 1) -> np.ndarray:
    """A(t): share of each hour in which the plant can run. Whole plant-local days are taken out; a fraction of a day lowers one day.

    spread  evenly through the period     block  consecutive days from `start`     random  different days for each seed, repeatable
    """
    loc = index.tz_convert(tz)
    code, uniq = pd.factorize(loc.strftime("%Y-%m-%d"), sort=True)
    n = len(uniq)
    k = float(np.clip(days, 0, n))
    whole, frac = int(k), k - int(k)
    m = whole + (frac > 1e-9)
    if m == 0:
        return np.ones(len(index))
    if mode == "spread":
        pick = np.unique(np.floor((np.arange(m) + .5) * n / m).astype(int))
    elif mode == "random":
        pick = np.random.default_rng(seed).choice(n, m, replace=False)
    elif mode == "block":
        i0 = int(np.searchsorted(uniq, start)) if start else (n - m) // 2
        if start and (start < uniq[0] or start > uniq[-1]):
            raise Problem(422, "bad_downtime", f"The downtime must start between {uniq[0]} and {uniq[-1]}.")
        if i0 + m > n:
            raise Problem(422, "bad_downtime", f"{days:g} days from {start} would run past the end of the simulated period, {uniq[-1]}.")
        pick = np.arange(i0, i0 + m)
    else:
        raise Problem(422, "bad_downtime", f"Choose one of: {', '.join(AVAILABILITY)}")
    a = np.ones(n)
    a[pick] = 0.0
    if frac > 1e-9:
        a[pick[-1]] = 1 - frac
    return a[code]


def intervals(site: Site, d: pd.DataFrame, source: str, m: dict, tz: str) -> pd.DataFrame:
    """The single hourly result from which every daily, monthly and annual number is taken. Each loss acts once; availability acts last."""
    m = {**NEUTRAL, **m}
    x = twin(site, d.index, d, source, m)
    a = availability(d.index, tz, m.get("downtime_days") or 0, m.get("downtime_mode") or "spread", m.get("downtime_start"), int(m.get("downtime_seed") or 1))
    x["ac_available_kw"], x["availability"] = x.ac_kw * a, a
    return x


def annual(site: Site, d: pd.DataFrame, source: str, m: dict, tz: str = "UTC") -> dict:
    """Totals of one simulated period, grouped by plant-local month."""
    x = intervals(site, d, source, m, tz)
    loc = x.index.tz_convert(tz)
    a, e = x.availability, x.ac_available_kw
    mo = [float(v) for v in e.groupby(loc.month).sum().reindex(range(1, 13), fill_value=0.0)]
    day = e.groupby(loc.strftime("%Y-%m-%d")).sum()
    kwp, total = modified(site, m).dc_kwp, float(sum(mo))
    return {"energy_kwh": total, "monthly_kwh": mo, "daily_kwh": {"day": list(day.index), "kwh": day.tolist()}, "days": len(day), "hours": int(x.ac_kw.notna().sum()), "missing_hours": int(x.ac_kw.isna().sum()), "clipped_hours": int((x.clipped & (a > 0)).sum()), "peak_kw": float(np.nanmax(e)) if e.notna().any() else 0.0,
            "specific_yield": total / kwp if kwp else 0.0, "thermal_loss_kwh": float(np.nansum(x.thermal_loss_kw * a)), "dirt_and_shade_loss_kwh": float(np.nansum(x.dirt_and_shade_loss_kw * a)), "downtime_loss_kwh": float(np.nansum(x.ac_kw * (1 - a))), "days_offline": float(((1 - a).groupby(loc.strftime("%Y-%m-%d")).mean()).sum())}


def simulate(site: Site, d: pd.DataFrame, source: str, m: dict, tariff: float, measured_kwh: float | None, tz: str = "UTC") -> dict:
    a, b = annual(site, d, source, {}, tz), annual(site, d, source, m, tz)
    ratio = b["energy_kwh"] / a["energy_kwh"] if a["energy_kwh"] else 1
    return {"baseline": a, "modified": b, "energy_change_kwh": b["energy_kwh"] - a["energy_kwh"], "energy_change_pct": (ratio - 1) * 100, "value_change": (b["energy_kwh"] - a["energy_kwh"]) * tariff, "tariff": tariff,
            "anchored_kwh": None if measured_kwh is None else measured_kwh * ratio, "measured_kwh": measured_kwh, "basis": "Physics model on archived weather. The percentage change is more reliable than the absolute energy."}


MC = {"irradiance_sd_pct": 4.0, "temperature_sd_c": 1.0, "degradation_mean_pct": 0.5, "degradation_sd_pct": 0.3, "efficiency_sd_pct": 1.5, "tariff_sd_pct": 5.0, "opex_sd_pct": 10.0, "downtime_mean_days": 3.0}


def monte_carlo(base_kwh: float, tariff: float, opex: float, p: dict, years: int = 1, n: int = 5000, seed: int = 1, gamma: float = -0.0044) -> dict:
    """Independent draws around a physics baseline. Every spread is a user assumption, not a measurement."""
    p, rng = {**MC, **p}, np.random.default_rng(seed)
    x = {"Irradiance": rng.normal(1, p["irradiance_sd_pct"] / 100, n), "Temperature": 1 + gamma * rng.normal(0, p["temperature_sd_c"], n), "Equipment efficiency": rng.normal(1, p["efficiency_sd_pct"] / 100, n),
         "Degradation": (1 - np.clip(rng.normal(p["degradation_mean_pct"], p["degradation_sd_pct"], n), -1, 5) / 100) ** (years / 2), "Downtime": 1 - np.clip(rng.exponential(max(p["downtime_mean_days"], 1e-9), n), 0, 365) / 365}
    energy = base_kwh * np.prod(list(x.values()), axis=0)
    x["Tariff"], x["Operating cost"] = np.clip(rng.normal(1, p["tariff_sd_pct"] / 100, n), 0, None), np.clip(rng.normal(1, p["opex_sd_pct"] / 100, n), 0, None)
    net = energy * tariff * x["Tariff"] - opex * x["Operating cost"]

    def summary(v):
        q = np.quantile(v, [.05, .1, .5, .9])
        h, e = np.histogram(v, 30)
        return {"mean": float(v.mean()), "median": float(q[2]), "p10": float(q[1]), "p50": float(q[2]), "p90": float(q[3]), "worst_5pct_mean": float(v[v <= q[0]].mean()), "histogram": {"edges": e.tolist(), "counts": h.tolist()}}
    rank = sorted(({"factor": k, "rank_correlation": float(stats.spearmanr(v, net).statistic) if np.std(v) > 0 else 0.0} for k, v in x.items()), key=lambda r: -abs(r["rank_correlation"]))
    return {"draws": n, "seed": seed, "assumptions": p, "energy_kwh": summary(energy), "net_income": summary(net), "sensitivity": rank, "percentiles": "ordinary quantiles: 10% of draws fall below P10. In solar finance P90 often means the value exceeded with 90% probability, which is P10 here.", "note": "P10 is the value that 10% of draws fall below (solar finance often calls that P90, exceeded in 90% of cases). All spreads are assumptions you can change, and draws are independent."}


FIN = {"currency": "USD", "tariff": 0.10, "export_tariff": 0.05, "self_consumption_pct": 100.0, "installation_cost": 900000.0, "annual_maintenance": 9000.0, "loan_share_pct": 0.0, "loan_rate_pct": 7.0, "loan_years": 10, "discount_rate_pct": 6.0, "inflation_pct": 2.0, "years": 25, "degradation_pct": 0.5}


def finance(cfg: dict, year_kwh: float) -> dict:
    """Level annual energy, declining with degradation. Cash flows are nominal; costs and prices grow with inflation."""
    c = {**FIN, **cfg}
    n, r, inf = int(c["years"]), c["discount_rate_pct"] / 100, c["inflation_pct"] / 100
    value = c["tariff"] * c["self_consumption_pct"] / 100 + c["export_tariff"] * (1 - c["self_consumption_pct"] / 100)
    t = np.arange(1, n + 1)
    e = year_kwh * (1 - c["degradation_pct"] / 100) ** (t - 1)
    rev, om = e * value * (1 + inf) ** (t - 1), c["annual_maintenance"] * (1 + inf) ** (t - 1)
    loan = c["installation_cost"] * c["loan_share_pct"] / 100
    i, k = c["loan_rate_pct"] / 100, int(c["loan_years"])
    pay = (loan * i / (1 - (1 + i) ** -k) if i > 0 else loan / k) if loan > 0 else 0.0
    debt = np.where(t <= k, pay, 0.0)
    cash = np.r_[-(c["installation_cost"] - loan), rev - om - debt]
    disc = cash / (1 + r) ** np.r_[0, t]
    cum, dcum = np.cumsum(cash), np.cumsum(disc)

    def payback(cs, flow):
        j = np.flatnonzero(cs >= 0)
        if not len(j) or j[0] == 0:
            return None if not len(j) else 0.0
        a = j[0]
        return float(a - 1 + -cs[a - 1] / flow[a])
    npv = lambda q: float((cash / (1 + q) ** np.r_[0, t]).sum())
    irr = None
    if cash[0] < 0 and npv(-.9) > 0 > npv(1.0):
        irr = float(optimize.brentq(npv, -.9, 1.0) * 100)
    cost0 = c["installation_cost"]
    lcoe = float((cost0 + (om / (1 + r) ** t).sum()) / (e / (1 + r) ** t).sum())
    total = float((rev - om).sum())
    return {"inputs": c, "energy_value_per_kwh": value, "year_one_kwh": year_kwh, "year_one_income": float(rev[0]), "npv": float(disc.sum()), "irr_pct": irr, "simple_payback_years": payback(cum, cash), "discounted_payback_years": payback(dcum, disc), "lcoe_per_kwh": lcoe,
            "roi_pct": (total - cost0) / cost0 * 100 if cost0 else None, "cash_flow": [{"year": int(y), "cash": float(a), "cumulative": float(b), "discounted_cumulative": float(q)} for y, a, b, q in zip(np.r_[0, t], cash, cum, dcum)],
            "tariff_sensitivity": [], "degradation_sensitivity": []}


def finance_full(cfg: dict, year_kwh: float) -> dict:
    out = finance(cfg, year_kwh)
    c = out["inputs"]
    out["tariff_sensitivity"] = [{"change_pct": p, "npv": finance({**c, "tariff": c["tariff"] * (1 + p / 100), "export_tariff": c["export_tariff"] * (1 + p / 100)}, year_kwh)["npv"]} for p in (-30, -20, -10, 0, 10, 20, 30)]
    out["degradation_sensitivity"] = [{"degradation_pct": p, "npv": finance({**c, "degradation_pct": p}, year_kwh)["npv"]} for p in (0, .25, .5, 1, 1.5, 2)]
    return out


def exposure(expected_kwh: float, measured_kwh: float, value: float) -> dict:
    gap = expected_kwh - measured_kwh
    return {"expected_kwh": expected_kwh, "measured_kwh": measured_kwh, "signed_gap_kwh": gap, "shortfall_kwh": max(0.0, gap), "gap_pct": gap / expected_kwh * 100 if expected_kwh > 1e-9 else None, "exposure": max(0.0, gap) * value}


def sensor_cost(p: dict, extra_error_kw: float | None = None) -> dict:
    """Life-cycle cost of ground sensors against a satellite-only setup. All prices come from the user; none are assumed."""
    need = ("sensor_purchase", "sensor_install", "calibration_cost", "calibration_every_years", "sensor_maintenance_per_year", "logger_per_year", "satellite_api_per_year", "computing_per_year", "years", "discount_rate_pct", "missed_loss_kwh_per_year", "tariff")
    lack = [k for k in need if p.get(k) is None]
    if lack:
        raise Problem(422, "prices_needed", "Enter your own quotes for: " + ", ".join(k.replace("_", " ") for k in lack) + ". SolarTrust does not assume market prices.")
    r, t = p["discount_rate_pct"] / 100, np.arange(1, int(p["years"]) + 1)
    d = (1 + r) ** -t.astype(float)
    cal = np.where(t % max(int(p["calibration_every_years"]), 1) == 0, p["calibration_cost"], 0)
    ground = p["sensor_purchase"] + p["sensor_install"] + float(((cal + p["sensor_maintenance_per_year"] + p["logger_per_year"]) * d).sum())
    risk = float((np.full(len(t), p["missed_loss_kwh_per_year"] * p["tariff"]) * d).sum())
    sat = float(((p["satellite_api_per_year"] + p["computing_per_year"]) * np.ones(len(t)) * d).sum())
    return {"ground_total": ground, "satellite_total": sat, "satellite_uncertainty_cost": risk, "satellite_total_with_risk": sat + risk, "difference": ground - sat - risk, "extra_error_kw": extra_error_kw,
            "break_even_missed_kwh_per_year": (ground - sat) / (p["tariff"] * d.sum()) if p["tariff"] > 0 else None, "inputs": p}


def degradation_outlook(monthly: list[dict], slope_pct: float, ci: list[float], threshold_pct: float, base: float | None = None) -> dict:
    """When would the index cross a threshold if the trend continued? A projection of performance, not a failure date."""
    v = [m["index"] for m in monthly if m["index"] is not None]
    now = float(np.median(v[-12:]))
    start = base or float(np.median(v[:12]))
    target = start * threshold_pct / 100

    def cross(s):
        if s >= 0:
            return None
        return max(0.0, (target / now - 1) * 100 / s) if now > target else 0.0
    return {"start_index": start, "current_index": now, "threshold_index": target, "years_to_threshold": cross(slope_pct), "earliest_years": cross(ci[0]), "latest_years": cross(ci[1]), "justified": ci[1] < 0,
            "note": "A crossing date is shown as justified only when the whole 95% interval is negative. Generation history alone cannot predict when equipment will fail."}


# ------------------------------------------------------------------ maintenance planning
def plan(tasks: list[dict], days: list[dict], budget: float, hours_per_day: float, technicians: int, tariff: float, horizon_days: int = 180) -> dict:
    """Mixed-integer plan: choose tasks and days to maximise recovered value minus cost and downtime.

    x[i,j] = 1 if task i is done on day j.
    maximise  sum x[i,j] * (recovery_i * tariff * (horizon - j) - cost_i - downtime_ij * tariff)
    subject to each task at most once, daily labour hours, total budget, and no work on days marked unsuitable.
    """
    n, k = len(tasks), len(days)
    if not n or not k:
        raise Problem(409, "nothing_to_plan", "Add at least one open maintenance task first.")
    cap = hours_per_day * technicians
    val = np.zeros((n, k))
    for i, t in enumerate(tasks):
        for j, d in enumerate(days):
            down = d["expected_kwh"] * t["downtime_fraction"] * min(t["hours"] / 8, 1)
            val[i, j] = t["recovery_kwh_per_day"] * tariff * (horizon_days - j) - t["cost"] - down * tariff
    once = np.zeros((n, n * k))
    for i in range(n):
        once[i, i * k:(i + 1) * k] = 1
    labour = np.zeros((k, n * k))
    for j in range(k):
        labour[j, j::k] = [t["hours"] for t in tasks]
    cost = np.repeat([t["cost"] for t in tasks], k)[None]
    ub = np.array([0 if (not d["suitable"] or t["hours"] > cap) else 1 for t in tasks for d in days])
    r = optimize.milp(-val.ravel(), constraints=[optimize.LinearConstraint(once, 0, 1), optimize.LinearConstraint(labour, 0, cap), optimize.LinearConstraint(cost, 0, budget)], integrality=1, bounds=optimize.Bounds(0, ub))
    if r.x is None:
        raise Problem(409, "no_plan", "No schedule satisfies these limits.")
    x = np.round(r.x).reshape(n, k).astype(int)

    def report(x):
        items = [{"task_id": tasks[i]["id"], "title": tasks[i]["title"], "day": days[j]["day"], "hours": tasks[i]["hours"], "cost": tasks[i]["cost"], "net_value": float(val[i, j])} for i, j in zip(*np.nonzero(x))]
        return {"items": sorted(items, key=lambda q: q["day"]), "net_value": float((x * val).sum()), "cost": float(sum(q["cost"] for q in items)), "hours": float(sum(q["hours"] for q in items)), "tasks_done": len(items)}
    # Simple comparison: do tasks in the order they were entered, on the first day with room
    y, room, left = np.zeros((n, k), int), np.full(k, cap, float), budget
    for i, t in enumerate(tasks):
        j = next((j for j in range(k) if days[j]["suitable"] and room[j] >= t["hours"]), None)
        if j is not None and t["cost"] <= left:
            y[i, j], room[j], left = 1, room[j] - t["hours"], left - t["cost"]
    a, b = report(x), report(y)
    done = {q["task_id"] for q in a["items"]}
    return {"optimized": a, "first_come_first_served": b, "gain": a["net_value"] - b["net_value"], "not_scheduled": [{"task_id": t["id"], "title": t["title"], "why": "Its cost is higher than its estimated recovery, or the limits leave no room."} for t in tasks if t["id"] not in done],
            "objective": "Maximise recovered energy value over the horizon, minus task cost and the value of energy lost while working", "constraints": [f"Each task at most once ({n} tasks)", f"Labour up to {cap:g} hours a day", f"Total cost up to {budget:g}", "Only on suitable days"], "horizon_days": horizon_days, "solver": "HiGHS mixed-integer solver through SciPy", "status": r.message}


def day_plan_inputs(w, start: str, n: int, max_expected_pct: float = 100.0) -> list[dict]:
    """Expected generation for each planning day, from the same calendar days in the archived satellite record."""
    f = w.f
    loc = f.index.tz_convert(w.tz)
    by = f.pred_nsrdb.groupby([loc.year, loc.strftime("%m-%d")]).sum(min_count=20).groupby(level=1).mean()
    out = []
    for i in range(n):
        d = pd.Timestamp(start) + pd.DateOffset(days=i)
        out.append({"day": str(d.date()), "expected_kwh": float(by.get(d.strftime("%m-%d"), by.mean())), "suitable": d.dayofweek < 5})
    hi = np.quantile([x["expected_kwh"] for x in out], max_expected_pct / 100)
    for x in out:
        x["suitable"] = bool(x["suitable"] and x["expected_kwh"] <= hi + 1e-9)
    return out


__all__ = ["SOURCES"]

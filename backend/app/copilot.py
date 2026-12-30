"""Evidence copilot. Numbers always come from the tools below; a local language model, if present, may only rephrase them."""
from __future__ import annotations

import json
import os
import re
from urllib.parse import urlsplit

import httpx
import numpy as np
import pandas as pd
from sqlalchemy import select

from . import explain, insight, provenance, zoo
from .config import ROOT, case_dir
from .db import FinancialConfig, Incident, MaintenanceTask, Study, session
from .engineering import FIN, annual, exposure
from .evalstats import InsufficientData
from .pipelines import SOURCE_NAMES, SOURCES
from .service import Problem
from .workspace import Workspace

EXAMPLES = ["How much electricity was generated on June 15, 2019?", "Which satellite data source performed better?", "Which source performed best in 2022?", "Which model performed best during cloudy conditions?", "Which month had the largest comparable energy gap?", "Which AI model achieved the lowest test RMSE?", "Which model has the lowest computational cost?", "Which days had incomplete observations in March 2022?", "Show the five most important anomalies.", "Why did generation decrease in February 2022?", "How many readings were excluded?",
            "How much revenue is potentially being lost in 2022?", "What happens if the panels are cleaned?", "Which maintenance action has the highest benefit?", "How confident are the predictions?", "Is the plant degrading?", "Can satellites replace the ground sensors?", "Summarize my latest research experiment.", "Generate an explanation for my final-year presentation."]
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def load_result(name: str) -> dict | None:
    p = case_dir() / "research" / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def period(q: str, w: Workspace, ctx: dict) -> tuple[str, str]:
    """A date, month, year or two dates in the question; otherwise the dates chosen in the application."""
    q = q.lower()
    iso = re.findall(r"\b(20\d\d)-(\d\d)-(\d\d)\b", q)
    d = [f"{a}-{b}-{c}" for a, b, c in iso]
    for m, dd, y in re.findall(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d)\b", q):
        d.append(f"{y}-{MONTHS[m]:02d}-{int(dd):02d}")
    for dd, m, y in re.findall(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(20\d\d)\b", q):
        d.append(f"{y}-{MONTHS[m]:02d}-{int(dd):02d}")
    try:
        for x in d:
            pd.Timestamp(x)
    except ValueError as e:
        raise Problem(422, "bad_date", "That date does not exist.") from e
    if d:
        return min(d), max(d)
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(20\d\d)\b", q)
    if m:
        a = pd.Timestamp(int(m[2]), MONTHS[m[1]], 1)
        return str(a.date()), str((a + pd.offsets.MonthEnd(0)).date())
    m = re.search(r"\b(20\d\d)\b", q)
    if m:
        return f"{m[1]}-01-01", f"{m[1]}-12-31"
    return ctx.get("start") or "2022-01-01", ctx.get("end") or "2022-12-31"


# ------------------------------------------------------------------ tools (read-only, fixed arguments)
def get_plant_performance(w, a, b):
    d = insight.dashboard(w, a, b)
    return {k: d[k] for k in ("start", "end", "measured_kwh", "meter_hours", "hours", "specific_yield_kwh_per_kwp", "capacity_factor_pct", "performance_ratio", "estimates", "common_hours", "common_measured_kwh", "quality")}


def get_observations(w, a, b, group):
    cols = {"meter": ["actual_ac_kw"], "ground": ["ground_poa_wm2", "ground_temp_c", "ground_wind_ms"], "nasa": ["nasa_ghi_wh_m2", "merra2_temp_c"], "nsrdb": ["nsrdb_ghi_wm2", "nsrdb_dni_wm2", "nsrdb_dhi_wm2"]}[group]
    d = w.window(a, b)
    return {c: {"mean": float(d[c].mean()), "max": float(d[c].max()), "hours": int(d[c].notna().sum())} for c in cols}


def get_anomalies(plant_id, a=None, b=None, n=5):
    with session() as s:
        q = select(Incident).where(Incident.plant_id == plant_id, ~Incident.simulated)
        rows = [i for i in s.scalars(q)]
    lo, hi = (int(pd.Timestamp(x, tz="UTC").timestamp()) if x else None for x in (a, b))
    rows = [i for i in rows if (lo is None or i.end_ts >= lo) and (hi is None or i.start_ts <= hi + 86400)]
    return sorted(rows, key=lambda i: -i.detail["gap_kwh"])[:n], len(rows)


def _tariff(plant_id, w=None):
    with session() as s:
        f = s.scalar(select(FinancialConfig).where(FinancialConfig.plant_id == plant_id).order_by(FinancialConfig.id.desc()))
    c = {**FIN, **(f.values if f else {})}
    return c["tariff"], c["currency"], f is not None


def _fmt(x, d=0):
    return f"{x:,.{d}f}"


PERIOD = {"test": "2022", "unseen": "January to October 2023"}
LIMITS = ["One plant in one climate.", "The ground sensor has no published calibration record, so it is a reference and not the truth.", "January to October 2023 has been examined several times and is not a blind test.", "There are no confirmed fault labels, so detection is measured on artificial faults.", "The data is archived, not live."]


def benchmark(w: Workspace, name: str) -> tuple[dict | None, dict]:
    """A stored experiment, only if it was made from this plant's data. Returns the result and a label that says what it is."""
    x = load_result(name)
    if not x or x.get("dataset_sha256") not in {d["sha256"] for d in w.datasets}:
        return None, {}
    a = provenance.assess(x)
    return x["result"], {"experiment": name, "experiment_id": name.split("_")[0].upper(), "run_id": (x.get("manifest") or {}).get("run_id"), "result_status": a["status"], "benchmark": "Fixed research benchmark for PVDAQ 2107, 2019 to October 2023. It does not change with the dates chosen in the application."}


def better(names: dict[str, float], ci=None, rel: float = 0.002) -> tuple[str, str]:
    """Winner from computed numbers (lower is better). Says so when values tie or the interval includes zero."""
    o = sorted(names, key=names.get)
    if names[o[1]] - names[o[0]] <= rel * max(names[o[1]], 1e-9):
        return "tie", f"{o[0]} and {o[1]} are practically equal"
    if ci is not None and ci[0] <= 0 <= ci[1]:
        return "uncertain", f"{o[0]} had the lower error, but the difference is not certain because its 95% interval includes zero"
    return o[0], f"{o[0]} performed better"


def _satellites(w, a, b):
    """NASA against NSRDB in the panel plane on the chosen dates, calculated now."""
    d = w.window(a, b)
    d = d[zoo.paired(d)]
    if len(d) < 24:
        raise InsufficientData(f"Only {len(d)} hours between {a} and {b} have every source.")
    e = {s: (d[f"poa_{s}"] - d.ground_poa_wm2) for s in ("nasa", "nsrdb")}
    day = d.index.tz_convert(w.tz).strftime("%Y-%m-%d").to_numpy()
    boot = zoo.block_bootstrap(e["nasa"].abs().to_numpy(), e["nsrdb"].abs().to_numpy(), day) if len(set(day)) >= 21 else None
    return {s: {"mae": float(v.abs().mean()), "bias": float(v.mean())} for s, v in e.items()}, boot, len(d)


def ask(w: Workspace, question: str, ctx: dict) -> dict:
    """Deterministic answer with evidence."""
    try:
        return _ask(w, question, ctx)
    except InsufficientData as e:
        return {"intent": "insufficient_data", "answer": f"{e.reason} {e.action}", "tool": None, "evidence": e.as_dict(), "links": [], "plant_id": w.plant_id, "plant": w.name, "value": None, "limitations": []}


def _ask(w: Workspace, question: str, ctx: dict) -> dict:
    q = question.lower()
    has = lambda *t: any(x in q for x in t)
    a, b = period(question, w, ctx)
    span = a if a == b else f"{a} to {b}"
    dated = bool(re.search(r"20\d\d", q))
    ref = {"dataset": [d["name"] for d in w.datasets], "period": span}

    def out(intent, text, tool, facts, links=(), **k):
        x = {"plant_id": w.plant_id, "plant": w.name, "period": {"start": a, "end": b}, "metric": None, "value": None, "unit": None, "confidence_interval": None, "sample_size": None, "method": None, "experiment_id": facts.get("experiment_id"), "limitations": LIMITS[:1]} | k
        if facts.get("benchmark"):
            x["period"], x["benchmark"] = {"start": "2019-01-01", "end": "2023-10-31"}, facts["benchmark"]
        return {"intent": intent, "answer": text, "tool": tool, "evidence": insight.clean({**ref, **facts}), "links": list(links), **insight.clean(x)}

    def missing(what):
        return out("missing_result", f"There is no stored {what} experiment for this plant's data, so I cannot answer that. Run one on the Research laboratory page.", "get_research_results", {}, ["/research-lab?tab=new"])
    if has("limitation", "cannot prove", "weakness"):
        return out("limitations", "The main limits are:\n" + "\n".join(f"{i + 1}. {x}" for i, x in enumerate(LIMITS)), "get_research_results", {}, ["/research-lab"], limitations=LIMITS)
    if has("presentation", "final-year", "final year", "elevator", "replace", "substitut", "instead of", "without sensors", "eliminate", "inferior", "margin", "nsrdb conclusion"):
        r, meta = benchmark(w, "e05_substitution")
        if not r:
            return missing("substitution")
        v, tol = r["availability"], r["tolerance_kw"]
        line = lambda s: (lambda x: f"{SOURCE_NAMES[s]} added {_fmt(x['extra_error']['difference'], 1)} kW of error (95% interval {_fmt(x['extra_error']['ci'][0], 1)} to {_fmt(x['extra_error']['ci'][1], 1)}), so it is {'within' if x['non_inferior'] else 'not within'} the {_fmt(tol, 1)} kW margin")(r["results"][s]["unseen"])
        yes = [SOURCE_NAMES[s] for s in ("nsrdb", "nasa") if r["results"][s]["unseen"]["non_inferior"]]
        n = r["results"]["nsrdb"]["unseen"]
        head = f"SolarTrust asks whether public satellite data can stand in for on-site sunlight sensors when judging a {w.site.dc_kwp:.0f} kWp plant. It combines revenue-meter readings, a photovoltaic physics model and machine learning. " if has("presentation", "final", "elevator") else ""
        text = f"{head}In January to October 2023, {line('nsrdb')}; {line('nasa')}. " + (f"By this rule {' and '.join(yes)} can stand in for the ground sensor at this plant. " if yes else "By this rule neither satellite source can stand in for the ground sensor at this plant. ")
        text += f"In suspected downtime the ground sensor was available {_fmt(v['ground_available_in_downtime_pct'])}% of the time and the satellites {_fmt(v['satellite_available_in_downtime_pct'])}%. An allowed increase in error is not equal accuracy, and one plant does not prove a general rule."
        return out("presentation" if head else "substitution", text, "compare_environmental_sources", {**meta, "results": {s: {k: r["results"][s]["unseen"][k] for k in ("ground_mae", "satellite_mae", "extra_error", "non_inferior")} for s in ("nsrdb", "nasa")}}, ["/research-lab"],
                   metric="extra mean absolute error of NSRDB over the ground model", value=n["extra_error"]["difference"], unit="kW", confidence_interval=n["extra_error"]["ci"], sample_size=n["extra_error"].get("hours"), method="Paired bootstrap over 7-day calendar blocks, losses averaged over five random seeds", limitations=LIMITS[:3])
    if has("cloud", "clear sky", "sunny weather", "overcast", "winter", "summer", "spring", "autumn", "season", "weather condition"):
        r, meta = benchmark(w, "e09_conditions")
        if not r:
            return missing("weather condition")
        part = "test" if "2022" in q else "unseen"
        kind = "season" if has("winter", "summer", "spring", "autumn", "season") else "sky"
        want = next((g for g in r[part][kind] if g.lower() in q or (g == "cloudy" and has("cloud", "overcast")) or (g == "clear" and has("clear", "sunny"))), None)
        g = {want: r[part][kind][want]} if want else r[part][kind]
        lines = [f"{k}: {better({SOURCE_NAMES[s]: x[s] for s in SOURCES})[1]} ({', '.join(f'{SOURCE_NAMES[s]} {_fmt(x[s], 1)} kW' for s in SOURCES)}; {_fmt(x['n'])} hours)" for k, x in g.items()]
        x0 = next(iter(g.values()))
        return out("conditions", f"Average error by {kind} in {PERIOD[part]}, lower is better:\n" + "\n".join(lines) + "\nThese compare the chosen model of each source, not the sources alone.", "get_research_results", {**meta, "groups": g}, ["/research-lab"], metric="mean absolute error", value={s: x0[s] for s in SOURCES}, unit="kW", sample_size=x0["n"])
    if has("computational", "fastest", "cheapest model", "training time", "accuracy and cost", "lowest cost", "inference"):
        r, meta = benchmark(w, "e12_cost")
        m, _ = benchmark(w, "e03_04_models")
        if not r or not m:
            return missing("computing cost")
        err = {x["model"]: x["unseen"]["mae"] for x in m["rows"] if x["source"] == "nsrdb"}
        rows = [x | {"mae": err[x["model"]]} for x in r["rows"] if x["model"] in err and x["model"] != "physics"]
        fast, best = min(rows, key=lambda x: x["train_seconds"]), min(rows, key=lambda x: x["mae"])
        near = min((x for x in rows if x["mae"] <= best["mae"] * 1.05), key=lambda x: x["train_seconds"])
        return out("cost", f"{fast['name']} is quickest to train ({_fmt(fast['train_seconds'], 2)} s, {_fmt(fast['mae'], 1)} kW error with NSRDB in 2023). {best['name']} has the lowest error ({_fmt(best['mae'], 1)} kW, {_fmt(best['train_seconds'], 1)} s). Within 5% of that error, {near['name']} trains fastest ({_fmt(near['train_seconds'], 2)} s, {_fmt(near['mae'], 1)} kW). Physics alone needs no training. Times were measured on the development laptop.",
                   "compare_models", {**meta, "models": len(rows)}, ["/research-lab"], metric="training time", value=fast["train_seconds"], unit="s")
    if has("which satellite", "nasa and nsrdb", "nasa vs", "nasa or nsrdb", "satellite data source", "compare nasa", "nsrdb and nasa", "which source", "source performed"):
        if dated:
            e, boot, n = _satellites(w, a, b)
            meta = {}
        else:
            r, meta = benchmark(w, "e01_sources")
            if not r:
                e, boot, n = _satellites(w, a, b)
            else:
                e, boot, n = {s: r["sources"][s]["overall"] for s in ("nasa", "nsrdb")}, r["nasa_minus_nsrdb"], r["sources"]["nasa"]["overall"]["n"]
        _, verdict = better({SOURCE_NAMES[s]: e[s]["mae"] for s in ("nsrdb", "nasa")}, boot["ci"] if boot else None)
        when = "Over the whole benchmark (2019 to October 2023)" if meta else f"For {span}"
        ci = f" The difference is {_fmt(boot['difference'], 1)} W/m² (95% interval {_fmt(boot['ci'][0], 1)} to {_fmt(boot['ci'][1], 1)})." if boot else " The period is too short for an interval."
        return out("source_comparison", f"{when}, {verdict}: average error against the ground sensor in the plane of the panels was {_fmt(e['nsrdb']['mae'], 1)} W/m² for NSRDB and {_fmt(e['nasa']['mae'], 1)} for NASA POWER, over {_fmt(n)} hours with every source.{ci} Average bias: NSRDB {e['nsrdb']['bias']:+.1f}, NASA {e['nasa']['bias']:+.1f} W/m².",
                   "compare_environmental_sources", {**meta, "nasa": e["nasa"], "nsrdb": e["nsrdb"]}, ["/geospatial", "/research-lab"], metric="mean absolute error of plane irradiance, NASA minus NSRDB", value=e["nasa"]["mae"] - e["nsrdb"]["mae"], unit="W/m²", confidence_interval=boot["ci"] if boot else None, sample_size=n, method="Same hours for both sources; 7-day calendar block bootstrap", limitations=LIMITS[:2])
    if has("which ai", "which model", "lowest", "best model", "compare model", "rmse", "algorithm"):
        r, meta = benchmark(w, "e03_04_models")
        if not r:
            return missing("model comparison")
        k, part = "rmse" if "rmse" in q else "mae", "unseen" if "2023" in q else "test"
        lines, val = [], {}
        for s in SOURCES:
            o = sorted((x for x in r["rows"] if x["source"] == s), key=lambda x: x[part][k])
            tie = [x["name"] for x in o[1:4] if x[part][k] - o[0][part][k] <= .01 * o[0][part][k]]
            val[s] = o[0][part][k]
            lines.append(f"{SOURCE_NAMES[s]}: {o[0]['name']}, {_fmt(o[0][part][k], 1)} kW" + (f" (within 1%: {', '.join(tie)})" if tie else ""))
        return out("model_ranking", f"Lowest {k.upper()} in {PERIOD[part]}, averaged over random seeds:\n" + "\n".join(lines) + "\nMany of these gaps are smaller than their uncertainty, so this ranking does not prove that one model is always best.", "compare_models", {**meta, "models": len(r["rows"]) // 3}, ["/research-lab"], metric=k.upper(), value=val, unit="kW", sample_size=r["hours"][part], method="Mean over seeds, identical daylight hours")
    if has("which month", "largest gap", "biggest gap", "largest comparable"):
        d = insight.dashboard(w, *((a, b) if dated else ("2019-01-01", "2023-10-31")))["daily"]
        m = pd.DataFrame({"m": d["nsrdb_paired_measured_kwh"], "e": d["nsrdb_paired_expected_kwh"], "h": d["nsrdb_paired_hours"]}, index=[x[:7] for x in d["day"]], dtype=float).groupby(level=0).sum()
        g = (m.e - m.m).sort_values(ascending=False)
        if not len(g) or g.iloc[0] <= 0:
            return out("month_gap", "No month in these dates was below the expectation.", "get_generation_history", {}, ["/dashboard"])
        top = g.index[0]
        return out("month_gap", f"{pd.Timestamp(top + '-01'):%B %Y} had the largest comparable gap: {_fmt(g.iloc[0])} kWh below the NSRDB model, {_fmt(g.iloc[0] / m.e[top] * 100, 1)}% of what was expected in {_fmt(m.h[top])} hours with a meter reading." + (f" Next was {pd.Timestamp(g.index[1] + '-01'):%B %Y} with {_fmt(g.iloc[1])} kWh." if len(g) > 1 and g.iloc[1] > 0 else "") + " Hours without a reading are left out of both sides.",
                   "get_generation_history", {"months": {k: float(v) for k, v in g.head(5).items()}}, [f"/dashboard?start={top}-01&end={(pd.Timestamp(top + '-01') + pd.offsets.MonthEnd(0)).date()}"], metric="net energy gap", value=float(g.iloc[0]), unit="kWh", sample_size=int(m.h[top]))
    if has("incomplete", "partial day", "complete day"):
        t = w.c.coverage((a, str((pd.Timestamp(b) + pd.Timedelta("1D")).date())))
        bad = t.index[~t.complete]
        return out("incomplete_days", f"Between {a} and {b}, {_fmt(len(bad))} of {_fmt(len(t))} days lack at least one daylight hour from at least one source; {_fmt(int((t.matched == 0).sum()))} of them have none at all. " + ("The first are " + ", ".join(bad[:8]) + ("." if len(bad) <= 8 else " and more.") if len(bad) else "Every day is complete."), "get_meter_readings", {"days": list(bad[:60])}, ["/integrations"], metric="days with incomplete daylight coverage", value=len(bad), unit="days", sample_size=len(t))
    if has("latest", "my experiment", "last experiment", "research experiment"):
        with session() as s:
            st = s.scalar(select(Study).where(Study.plant_id == w.plant_id, Study.result.is_not(None)).order_by(Study.created_at.desc()))
        if not st:
            return out("latest_experiment", "You have no finished experiments yet. Create one on the Research laboratory page. The published results are already available there.", "get_research_results", {}, ["/research-lab"])
        r, extra = st.result, ""
        if st.task == "estimation":
            m = min(r["rows"], key=lambda x: x["test"]["mae"])
            extra = f" The lowest test error was {_fmt(m['test']['mae'], 1)} kW from {m['name']} on {SOURCE_NAMES[m['source']]}."
        elif st.task == "tuning":
            extra = f" The search improved validation error from {_fmt(r['default_validation_mae'], 1)} to {_fmt(r['best_validation_mae'], 1)} kW in {len(r['trials'])} trials."
        return out("latest_experiment", f"“{st.name}” ({st.created_at[:10]}) finished in {r['seconds']} seconds.{extra} Its inputs are frozen under recipe {st.recipe_sha256[:12]}.", "get_research_results", {"experiment_id": st.id}, [f"/research-lab?study={st.id}"])
    if has("anomal", "incident", "fault"):
        top, n = get_anomalies(w.plant_id, *((a, b) if re.search(r"20\d\d", q) else (None, None)))
        if not top:
            return out("anomalies", f"No incident overlaps {span}.", "get_anomalies", {}, ["/fault-detection"])
        t = "\n".join(f"{i + 1}. {pd.Timestamp(x.detail['start']).tz_convert(w.tz):%d %b %Y %H:%M} to {pd.Timestamp(x.detail['end']).tz_convert(w.tz):%d %b %Y %H:%M}: {x.detail['kind']}, about {_fmt(x.detail['gap_kwh'])} kWh below expectation, severity {x.severity}." for i, x in enumerate(top))
        return out("anomalies", f"The {len(top)} largest of {n} incidents, by missing energy:\n{t}\nThese are detections to check, not confirmed faults.", "get_anomalies", {"incident_ids": [x.id for x in top]}, ["/fault-detection"])
    if has("exclud", "missing", "how many reading", "how many ground", "coverage", "rejected"):
        if dated:
            d = w.window(a, b)
            lit = d.elevation > 0
            n = {k: int(d[c][lit].isna().sum()) for k, c in (("meter", "actual_ac_kw"), ("ground irradiance", "ground_poa_wm2"), ("NASA", "nasa_ghi_wh_m2"), ("NSRDB", "nsrdb_ghi_wm2"))}
            return out("coverage", f"Between {a} and {b} there were {_fmt(int(lit.sum()))} daylight hours. Missing in daylight: " + ", ".join(f"{k} {_fmt(v)}" for k, v in n.items()) + ". Missing readings are never filled in or counted as lost energy.", "get_meter_readings", {"missing_daylight_hours": n}, ["/integrations"], metric="missing daylight hours", value=n, unit="hours", sample_size=int(lit.sum()))
        x = insight.quality(w)["acceptance"]
        return out("coverage", f"From 2019 to 2022 there are {_fmt(x['hours'])} hours. The meter is complete in {_fmt(x['actual_ac_kw'])} and the ground irradiance sensor in {_fmt(x['ground_poa_wm2'])}, mostly because night readings are absent from 2020 onward. {_fmt(x['matched'])} hours have every source and are used for paired comparison, and {_fmt(x['strict'])} remain if hours with provider-filled NSRDB samples are also left out. Missing readings are never filled in or counted as lost energy.", "get_meter_readings", {"acceptance": x}, ["/integrations"])
    if has("confiden", "uncertain", "interval", "range", "sure"):
        r, meta = benchmark(w, "e10_uncertainty")
        if not r:
            return missing("uncertainty")
        t = "; ".join(f"{SOURCE_NAMES[s]} {_fmt(r[s]['unseen']['0.9']['conformal']['coverage_pct'], 1)}%" for s in SOURCES)
        return out("uncertainty", f"Every estimate has 80, 90 and 95% ranges, set from errors in July to December 2021. In January to October 2023 the 90% range contained the real value this often: {t}. For the NSRDB model that range is {_fmt(r['nsrdb']['unseen']['0.9']['conformal']['mean_width_kw'])} kW wide on average, so single hours are uncertain while daily and monthly totals are much steadier.", "get_research_results", meta, ["/research-lab"])
    if has("degrad", "ageing", "aging", "getting worse", "over time"):
        r, meta = benchmark(w, "e11_degradation")
        if not r:
            return missing("degradation")
        r = r["sources"]
        falls = [SOURCE_NAMES[s] for s in SOURCES if r[s]["year_on_year_ci"][1] < 0]
        verdict = f"A decline is supported with {' and '.join(falls)}" if falls else "No decline can be shown from 2019 to 2023"
        t = "; ".join(f"{SOURCE_NAMES[s]} {r[s]['year_on_year_pct']:+.1f}% a year (95% interval {r[s]['year_on_year_ci'][0]:+.1f} to {r[s]['year_on_year_ci'][1]:+.1f})" for s in SOURCES)
        return out("degradation", f"{verdict}. Weather-corrected output changed by: {t}. Soiling, cleaning and sensor drift can hide slow ageing, so this does not prove the panels are not ageing.", "get_research_results", meta, ["/degradation"])
    if has("clean", "dust", "soil"):
        d = w.window("2022-01-01", "2022-12-31")
        x, y = annual(w.site, d, "nsrdb", {"soiling_pct": 5.0}, w.tz), annual(w.site, d, "nsrdb", {}, w.tz)
        t, cur, _ = _tariff(w.plant_id, w)
        g = y["energy_kwh"] - x["energy_kwh"]
        return out("cleaning", f"If dust were removing 5% of the sunlight, cleaning would add about {_fmt(g)} kWh in a year like 2022, {_fmt(g / x['energy_kwh'] * 100, 1)}% more energy, worth {_fmt(g * t)} {cur} at {t} per kWh. The 5% is an example. The real soiling of this plant is not measured, so try other values on the What-If Simulator page.", "run_what_if_scenario", {"soiling_pct": 5, "weather_year": 2022}, ["/simulator"])
    if has("maintenance", "action", "repair", "inspect"):
        with session() as s:
            ts = s.scalars(select(MaintenanceTask).where(MaintenanceTask.plant_id == w.plant_id, MaintenanceTask.status.in_(["open", "scheduled"]))).all()
        t, cur, _ = _tariff(w.plant_id, w)
        if not ts:
            return out("maintenance", "There are no open maintenance tasks. Create one from an incident on the Fault Detection page, with your own cost and expected recovery.", "get_maintenance_recommendations", {}, ["/fault-detection", "/maintenance"])
        best = max(ts, key=lambda x: x.fields["recovery_kwh_per_day"] * t * 180 - x.fields["cost"])
        v = best.fields["recovery_kwh_per_day"] * t * 180 - best.fields["cost"]
        return out("maintenance", f"“{best.title}” has the highest estimated benefit: {_fmt(v)} {cur} over 180 days after its cost of {_fmt(best.fields['cost'])}. This rests on the recovery you entered, {_fmt(best.fields['recovery_kwh_per_day'])} kWh a day, not on a measured result.", "get_maintenance_recommendations", {"task_id": best.id}, ["/maintenance"])
    if has("revenue", "money", "lost", "losing", "financial", "exposure", "cost"):
        p = get_plant_performance(w, a, b)
        e = p["estimates"]["hybrid_nsrdb"]
        t, cur, mine = _tariff(w.plant_id, w)
        x = exposure(e["expected_kwh"], e["measured_kwh"], t)
        rows, n = get_anomalies(w.plant_id, a, b, 10 ** 6)
        inc = sum(i.detail["gap_kwh"] for i in rows)
        return out("exposure", f"For {span}, the satellite model expected {_fmt(e['expected_kwh'])} kWh over the {_fmt(e['hours'])} hours with a meter reading and {_fmt(e['measured_kwh'])} kWh was measured. The net shortfall is {_fmt(x['shortfall_kwh'])} kWh, worth {_fmt(x['exposure'])} {cur} at {t} per kWh ({'your tariff' if mine else 'an assumed tariff'}). "
                   f"Counting only the {n} incidents, {_fmt(inc)} kWh was missing, worth {_fmt(inc * t)} {cur}. These are estimates of missing generation, not proven billing losses.", "get_financial_summary", {"tariff": t, "currency": cur, **x}, ["/financial"])
    if has("explain", "why was", "prediction") and not has("decrease", "drop", "low"):
        at = ctx.get("at")
        t = pd.Timestamp(at).tz_convert("UTC").floor("h") if at else w.window(a, a).index[12]
        r = explain.local(w, "nsrdb", t)
        c = r["contributions"][:3]
        return out("explanation", f"For {t.tz_convert(w.tz):%d %b %Y %H:%M}, physics alone gives {_fmt(r['physics_kw'] or 0)} kW from satellite weather. The learned correction changes it to {_fmt(r['prediction_kw'])} kW. The inputs with the largest effect on the correction are " + ", ".join(f"{x['label'].lower()} ({x['kw']:+.0f} kW)" for x in c) + ". They describe the model, not a physical cause.", "get_prediction_explanation", {"at": t.isoformat(), "contributions": c}, ["/explainability"])
    if has("decrease", "drop", "low", "why", "fall", "fell", "reduc"):
        p = get_plant_performance(w, a, b)
        e = p["estimates"]["hybrid_nsrdb"]
        d = w.window(a, b)
        ds = (pd.Timestamp(b) - pd.Timestamp(a)).days + 1
        md = pd.Index(d.index.tz_convert(w.tz).strftime("%m-%d"))
        allm = pd.Index(w.f.index.tz_convert(w.tz).strftime("%m-%d"))
        norm = float(w.f.poa_nsrdb[allm.isin(md.unique())].mean())
        sun = float(d.poa_nsrdb.mean() / norm * 100)
        rows, n = get_anomalies(w.plant_id, a, b, 3)
        verdict = "Output was in line with the sunlight." if abs(e["gap_pct"] or 0) < 10 else f"Output was {_fmt(abs(e['gap_pct']))}% {'below' if e['gap_pct'] > 0 else 'above'} what the sunlight explains."
        inc = "" if not rows else f" The largest incident in this period was {rows[0].detail['kind']} from {pd.Timestamp(rows[0].detail['start']).tz_convert(w.tz):%d %b} to {pd.Timestamp(rows[0].detail['end']).tz_convert(w.tz):%d %b %Y}, missing about {_fmt(rows[0].detail['gap_kwh'])} kWh. Possible causes to check: " + "; ".join(h["cause"].lower() for h in rows[0].detail["hypotheses"][:2]) + "."
        return out("decrease", f"For {span} ({ds} days), sunlight was {_fmt(sun)}% of normal for these calendar days. {verdict}{inc} The data does not prove a cause.", "get_generation_history", {"sunlight_pct_of_normal": sun, "gap_pct": e["gap_pct"], "incidents": n}, ["/dashboard", "/fault-detection"])
    if has("generat", "electric", "energy", "produce", "output", "kwh"):
        p = get_plant_performance(w, a, b)
        x = p["estimates"]
        return out("generation", f"The meter recorded {_fmt(p['measured_kwh'], 2 if a == b else 0)} kWh for {span}, from {p['meter_hours']} of {p['hours']} hours. Expected on the hours each source covers: " + "; ".join(f"{SOURCE_NAMES[s]} {_fmt(x[f'hybrid_{s}']['expected_kwh'])} kWh" for s in SOURCES) + ".", "get_plant_performance", {"measured_kwh": p["measured_kwh"]}, [f"/dashboard?start={a}&end={b}"], metric="measured energy", value=p["measured_kwh"], unit="kWh", sample_size=p["meter_hours"], method="Sum of hourly mean power", limitations=[])
    hits = retrieve(question)
    if hits and hits[0]["score"] > .12:
        return out("documents", "From the project documents:\n" + "\n\n".join(h["text"] for h in hits[:2]), "document_search", {"passages": [{"file": h["file"], "heading": h["heading"], "score": h["score"]} for h in hits[:2]]})
    return {"intent": "unknown", "answer": "I can answer from this plant's records, the stored research results and the project documents. Try one of the suggested questions.", "tool": None, "evidence": ref, "links": [], "suggestions": EXAMPLES[:6], "plant_id": w.plant_id, "plant": w.name, "value": None, "limitations": []}


# ------------------------------------------------------------------ document retrieval (TF-IDF vectors, fully local)
_index = None


def _passages():
    out = []
    for p in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]:
        if not p.exists() or p.name == "VIVA_QUESTIONS.md":
            continue
        head, buf = p.stem, []
        for line in [*p.read_text(encoding="utf-8").splitlines(), "# end"]:
            if line.startswith("#"):
                t = "\n".join(buf).strip()
                if len(t) > 60:
                    out.append({"file": p.relative_to(ROOT).as_posix(), "heading": head, "text": re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)[:900]})
                head, buf = line.lstrip("# ").strip(), []
            else:
                buf.append(line)
    p = ROOT / "docs/VIVA_QUESTIONS.md"
    if p.exists():
        for m in re.finditer(r"\*\*(\d+)\.\s+(.+?)\*\*\s*\n(.+?)(?=\n\*\*\d+\.|\n#|\Z)", p.read_text(encoding="utf-8"), re.S):
            out.append({"file": "docs/VIVA_QUESTIONS.md", "heading": m[2], "text": f"{m[2]}\n{m[3].strip()}"[:900]})
    return out


def retrieve(q: str, k: int = 3) -> list[dict]:
    global _index
    from sklearn.feature_extraction.text import TfidfVectorizer
    if _index is None:
        ps = _passages()
        if not ps:
            return []
        v = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
        _index = (ps, v, v.fit_transform([f"{p['heading']} {p['heading']} {p['text']}" for p in ps]))
    ps, v, m = _index
    s = (m @ v.transform([q]).T).toarray().ravel()
    return [{**ps[i], "score": float(s[i])} for i in np.argsort(-s)[:k]]


# ------------------------------------------------------------------ optional local language model
def ollama() -> dict:
    url = os.environ.get("SOLARTRUST_OLLAMA_URL", "http://127.0.0.1:11434")
    if urlsplit(url).hostname not in ("127.0.0.1", "localhost", "::1", "host.docker.internal"):
        return {"available": False, "reason": "Only a language model on this computer is allowed."}
    try:
        r = httpx.get(f"{url}/api/tags", timeout=.6)
        names = [m["name"] for m in r.json().get("models", [])]
        return {"available": bool(names), "models": names, "url": url, "reason": None if names else "Ollama is running but has no model."}
    except (httpx.HTTPError, ValueError, KeyError):
        return {"available": False, "reason": "Ollama is not running on this computer."}


def numbers(t: str) -> set[str]:
    return {x.replace(",", "").rstrip(".").lstrip("+-") for x in re.findall(r"[+-]?\d[\d,]*\.?\d*", t)}


def rephrase(question: str, facts: str, o: dict) -> str | None:
    """Accept the model's wording only if it introduces no number that is not in the calculated answer."""
    try:
        r = httpx.post(f"{o['url']}/api/generate", timeout=60, json={"model": o["models"][0], "stream": False, "options": {"temperature": .2}, "prompt": "Rewrite the FACTS as a short, clear answer to the QUESTION. Use only the facts. Keep every number exactly. Do not add causes or advice.\n"
                       f"QUESTION: {question}\nFACTS: {facts}\nANSWER:"})
        t = r.json()["response"].strip()
    except (httpx.HTTPError, ValueError, KeyError):
        return None
    return t if t and numbers(t) <= numbers(facts) else None


def respond(w: Workspace, question: str, ctx: dict, use_llm: bool) -> dict:
    a = ask(w, question, ctx)
    a["mode"], a["mode_label"] = "deterministic", "Offline analytical assistant (no language model)"
    if use_llm:
        o = ollama()
        t = rephrase(question, a["answer"], o) if o["available"] else None
        if t:
            a |= {"calculated_answer": a["answer"], "answer": t, "mode": "ollama", "mode_label": f"Local language model {o['models'][0]}, wording only; numbers checked"}
        else:
            a["mode_note"] = o.get("reason") or "The language model changed or added a number, so the calculated answer is shown instead."
    return a



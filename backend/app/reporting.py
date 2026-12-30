"""Reports: content is calculated once, stored, and rendered unchanged to screen, PDF, Excel or CSV."""
from __future__ import annotations

import io

import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Spacer
from sqlalchemy import select

from . import engineering, hourly, insight, workspace, zoo
from .config import code_version
from .copilot import _tariff, get_anomalies, load_result
from .db import FinancialConfig, ForecastRecord, Incident, MaintenanceTask, SavedScenario, Study, session
from .incidents import investigate
from .pipelines import SOURCE_NAMES, SOURCES
from .reports import CB, H1, H2, MEAS, MLC, MUTE, PHYS, SUN, P, S, table
from .service import Problem

KINDS = {"executive": "Executive summary", "performance": "Plant performance", "ground": "Ground sensor analysis", "nasa": "NASA POWER assessment", "nsrdb": "NSRDB assessment", "satellites": "Comparative satellite assessment", "forecast": "Generation forecast", "anomalies": "Anomaly investigation", "financial": "Financial intelligence",
         "maintenance": "Maintenance schedule", "degradation": "Degradation analysis", "twin": "Digital twin simulation", "research": "Research experiment", "models": "Model comparison", "quality": "Data quality", "authenticity": "Dataset authenticity"}
n0 = lambda x, d=0: "Unavailable" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:,.{d}f}"


def sec(title, text=None, table=None, chart=None):
    return {"title": title, "text": text or [], "table": table, "chart": chart}


def chart(kind, labels, series, unit):
    return {"kind": kind, "labels": [str(x) for x in labels], "series": [{"name": n, "values": [None if v is None or not np.isfinite(v) else round(float(v), 3) for v in vs]} for n, vs in series], "unit": unit}


def _local(w, t):
    """Incidents are stored in UTC; readers think in plant time."""
    return pd.Timestamp(t).tz_convert(w.tz).strftime("%Y-%m-%d %H:%M")


def _energy(w, a, b):
    d = insight.dashboard(w, a, b)
    e, q = d["estimates"], d["quality"]
    t = [["Estimate", "Hours", "Expected kWh", "Measured kWh", "Gap kWh", "Gap"]] + [[f"{SOURCE_NAMES[s]}, {'physics' if k == 'physics' else 'physics + learned correction'}", n0(x["hours"]), n0(x["expected_kwh"]), n0(x["measured_kwh"]), f"{x['gap_kwh']:+,.0f}", "Unavailable" if x["gap_pct"] is None else f"{x['gap_pct']:+.1f}%"] for s in SOURCES for k in ("physics", "hybrid") for x in (e[f"{k}_{s}"],)]
    dy = d["daily"]
    days = dy["day"]
    ser = [("Measured", dy["measured_kwh"]), *[(SOURCE_NAMES[s], dy[f"{s}_kwh"]) for s in SOURCES]]
    if len(days) > 70:
        m = pd.DataFrame({n: [np.nan if v is None else v for v in vs] for n, vs in ser}).groupby([x[:7] for x in days]).mean().where(lambda v: v.notna())
        ch = chart("line", m.index, [(c, m[c]) for c in m], "kWh a day")
    else:
        ch = chart("line", days, ser, "kWh a day")
    pr = "; ".join(f"{SOURCE_NAMES[s]} {n0(None if v is None else v * 100, 1)}%" for s, v in d["performance_ratio"].items())
    return d, [sec("Energy", [f"The meter recorded {n0(d['measured_kwh'])} kWh in {n0(d['meter_hours'])} of {n0(d['hours'])} hours. Specific yield was {n0(d['specific_yield_kwh_per_kwp'], 1)} kWh/kWp and capacity factor {n0(d['capacity_factor_pct'], 1)}% of the AC limit.",
                              f"Performance ratio, by irradiance source: {pr}.", "Each row compares only hours in which that estimate and the meter both exist, so rows are not directly comparable with each other."], t, ch)], [sec("Data coverage", [f"Meter complete in {n0(q['meter_pct'], 1)}% of daylight hours, ground irradiance in {n0(q['ground_pct'], 1)}%, satellites in {n0(q['satellite_pct'], 1)}%. NSRDB samples were provider-filled in {n0(q['flagged_pct'], 1)}% of daylight hours."])]


def _source(w, a, b, s):
    c = insight.compare(w, a, b)
    r = c["sources"]
    t = [["Source", "Mean W/m²", "Bias W/m²", "Mean abs. error W/m²", "Correlation"]] + [[SOURCE_NAMES[k], n0(r[k]["poa_mean"], 1), f"{r[k]['poa_bias']:+.1f}", n0(r[k]["poa_mae"], 1), n0(r[k]["poa_correlation"], 3)] for k in s]
    u = [["Source", "Physics error kW", "Hybrid error kW", "Physics bias kW", "Hybrid bias kW", "Hybrid R²"]] + [[SOURCE_NAMES[k], n0(r[k]["physics"]["mae"], 1), n0(r[k]["hybrid"]["mae"], 1), f"{r[k]['physics']['bias']:+.1f}", f"{r[k]['hybrid']['bias']:+.1f}", n0(r[k]["hybrid"]["r2"], 3)] for k in s]
    note = ["Satellite values are converted from horizontal to the panel plane before comparison. The ground sensor is the reference, but its calibration record is not published."]
    if pd.Timestamp(a) < pd.Timestamp(zoo.SPLIT["test"][0]):
        note.append("Part of this period was used to train or calibrate the learned correction, so the hybrid errors look better than on new data.")
    return [sec("Irradiance in the plane of the panels", [f"{n0(c['hours'])} paired daylight hours.", *note], t), sec("Estimated power against the meter", None, u, chart("bar", [SOURCE_NAMES[k] for k in s], [("Physics", [r[k]["physics"]["mae"] for k in s]), ("Physics + learned correction", [r[k]["hybrid"]["mae"] for k in s])], "mean absolute error, kW"))]


def _models():
    r = load_result("e03_04_models")["result"]["rows"]
    t = [["Model", "Family", "Source", "2022 MAE", "2022 RMSE", "2023 MAE", "2023 RMSE", "2023 R²"]] + [[x["name"], x["family"], SOURCE_NAMES[x["source"]], n0(x["test"]["mae"], 1), n0(x["test"]["rmse"], 1), n0(x["unseen"]["mae"], 1), n0(x["unseen"]["rmse"], 1), n0(x["unseen"]["r2"], 3)] for x in r]
    names = list(dict.fromkeys(x["name"] for x in r))
    ch = chart("bar", names, [(SOURCE_NAMES[s], [next(x["unseen"]["mae"] for x in r if x["name"] == n and x["source"] == s) for n in names]) for s in SOURCES], "mean absolute error, January to October 2023, kW")
    return [sec("Model comparison", ["All models use identical daylight hours. 2022 is a retrospective test year; January to October 2023 was not opened until the models were fixed.", "On ground data the learned models clearly beat physics. On satellite data the average gain over physics in 2023 is within its uncertainty."], t, ch)]


def _sub():
    r = load_result("e05_substitution")["result"]
    t = [["Source", "Period", "Ground model kW", "Satellite model kW", "Extra error kW (95% interval)", "Within margin"]] + [[SOURCE_NAMES[s], {"test": "2022", "unseen": "2023"}[p], n0(x["ground_mae"], 1), n0(x["satellite_mae"], 1), f"{x['extra_error']['difference']:.1f} ({x['extra_error']['ci'][0]:.1f} to {x['extra_error']['ci'][1]:.1f})", "Yes" if x["non_inferior"] else "No"] for s, v in r["results"].items() for p, x in v.items()]
    return [sec("Can a satellite stand in for the ground sensor?", [f"The margin was fixed in advance at {r['tolerance_kw']:.1f} kW, {r['tolerance_pct_of_ac_limit']}% of the AC limit. The answer applies to this plant only."], t)]


def build(plant_id: int, kind: str, a: str | None, b: str | None, params: dict) -> tuple[dict, bool]:
    """Returns stored content and whether it describes a simulation."""
    if kind not in KINDS:
        raise Problem(422, "bad_report", "Unknown report type.")
    w = workspace.get(plant_id)
    a, b = a or "2022-01-01", b or "2022-12-31"
    sim, s, act, tail = False, [], [], []
    t, cur, own = _tariff(plant_id, w)
    if kind in ("executive", "performance"):
        d, s, tail = _energy(w, a, b)
        e = d["estimates"]["hybrid_nsrdb"]
        x = engineering.exposure(e["expected_kwh"], e["measured_kwh"], t)
        top, n = get_anomalies(plant_id, a, b, 5)
        s.append(sec("Incidents", [f"{n} detected in this period." + (" The largest are listed." if n > 5 else "")], [["Start (plant time)", "End", "Type", "Severity", "Missing kWh", "Status"]] + [[_local(w, i.detail["start"]), _local(w, i.detail["end"]), i.detail["kind"], i.severity, n0(i.detail["gap_kwh"]), i.status.replace("_", " ")] for i in top] if top else None))
        s.append(sec("Estimated exposure", [f"Shortfall against the satellite model: {n0(x['shortfall_kwh'])} kWh, worth {n0(x['exposure'], 2)} {cur} at {t} per kWh ({'your tariff' if own else 'assumed tariff'})."]))
        act = [f"Check the {i.detail['kind']} period starting {i.detail['start'][:10]}: {i.detail['hypotheses'][0]['check'].lower()}." for i in top[:3]] or ["No incident needs follow-up in this period."]
        if kind == "executive":
            s += _sub()
    elif kind in ("ground", "nasa", "nsrdb"):
        s = _source(w, a, b, [kind] if kind == "ground" else ["ground", kind])
        s.append(sec("Coverage by month", None, [["Month", "Ground %", "Satellite %", "Filled by provider %"]] + [[m["month"], n0(m["ground"]), n0(m["nsrdb"]), n0(m["flagged"])] for m in insight.quality(w)["months"] if a[:7] <= m["month"] <= b[:7]]))
        act = ["Ask the site owner for the irradiance sensor's calibration date and cleaning record."] if kind == "ground" else ["Use this source together with the ground sensor where one exists; disagreement between them is itself a useful check."]
    elif kind == "satellites":
        s = _source(w, a, b, list(SOURCES)) + _sub()
        act = ["Prefer NSRDB over NASA POWER for this plant.", "Repeat the comparison at another plant before relying on it elsewhere."]
    elif kind == "models":
        s = _models()
        r = load_result("e10_uncertainty")["result"]
        s.append(sec("Prediction ranges", ["Share of hours from January to October 2023 that fell inside each range."], [["Source", "80% range", "90% range", "95% range"]] + [[SOURCE_NAMES[k], *[f"{r[k]['unseen'][lv]['conformal']['coverage_pct']:.1f}%" for lv in ("0.8", "0.9", "0.95")]] for k in SOURCES]))
        act = ["Use the hybrid XGBoost model where explanations matter, and the network or random forest where the last kilowatt of accuracy matters."]
    elif kind == "quality":
        q = insight.quality(w)
        s = [sec("Record counts", ["Calculated from the stored records. Expected values come from the dataset's documentation."], [["Quantity", "Found", "Expected", "Match"]] + [[k.replace("_", " "), n0(q["acceptance"][k]), n0(v), "Yes" if q["acceptance"][k] == v else "NO"] for k, v in hourly.EXPECTED.items()]),
             sec("Coverage of daylight hours", None, None, chart("line", [m["month"] for m in q["months"]], [(n, [m[k] for m in q["months"]]) for n, k in (("Meter", "meter"), ("Ground sensor", "ground"), ("Satellites", "nsrdb"))], "%"))]
        act = ["Do not fill missing readings. Report them as gaps."]
    elif kind == "authenticity":
        c = hourly.verify_package()
        s = [sec("Checksums", [f"Package SHA-256: {c['package_sha256']}", f"{c['files_ok']} of {c['files']} files inside match their published checksums. The hourly table was also rebuilt from the raw files and compared value by value (tests/backend/test_dataset.py)."]),
             sec("Original sources", None, [["Data", "Address"]] + [[k, v] for k, v in insight.URLS.items()]), sec("Processing", list(insight.inspect(w, "2019-06-15T12:00")["transformations"]))]
        act = ["Pick any hour in the Data Authenticity Inspector and compare it with the original files."]
    elif kind == "anomalies":
        with session() as q:
            rows = [i for i in q.scalars(select(Incident).where(Incident.plant_id == plant_id, ~Incident.simulated)) if _local(w, i.detail["start"])[:10] <= b and _local(w, i.detail["end"])[:10] >= a]
            if params.get("incident_id"):
                rows = [i for i in rows if i.id == int(params["incident_id"])]
        rows.sort(key=lambda i: -i.detail["gap_kwh"])
        if not rows:
            s = [sec("Incidents", ["No incident was detected in this period."])]
        for i in rows[:8]:
            d = i.detail
            s.append(sec(f"Incident {i.id}: {d['kind']}, {_local(w, d['start'])} plant time", [f"Severity {i.severity}, status {i.status.replace('_', ' ')}. {d['hours']} daylight hours, {n0(d['gap_kwh'])} kWh below expectation ({n0(d['gap_low_kwh'])} to {n0(d['gap_high_kwh'])}).", *d["evidence"], *[f"Against: {x}" for x in d["conflicting"]]], [["Possible cause", "Why", "What to check"]] + [[h["cause"], h["why"], h["check"]] for h in d["hypotheses"]]))
        z = insight.clean(investigate(w))
        s.append(sec("Observations that need judgement", [f"{z['zero_output']['count']} hours with zero output under strong sun. {z['zero_output']['reading']}", f"{z['over_nominal']['count']} hours above the 662.4 kW nominal rating, highest {n0(z['over_nominal']['highest_kw'], 1)} kW. {z['over_nominal']['reading']}"]))
        act = ["Compare each incident with inverter logs before calling it a fault.", "Record the outcome on the Fault Detection page."]
    elif kind == "financial":
        with session() as q:
            c = q.scalar(select(FinancialConfig).where(FinancialConfig.plant_id == plant_id).order_by(FinancialConfig.id.desc()))
        y = insight.dashboard(w, a, b)
        yr = insight.representative_year(w, y["estimates"])
        if yr["kwh"] is None:
            raise Problem(409, "too_short", yr["basis"])
        f = engineering.finance_full(c.values if c else {}, yr["kwh"])
        i = f["inputs"]
        s = [sec("Investment results", [("These use your saved values." if c else "No values are saved for this plant, so every input below is an assumption for illustration."), f"Annual energy: {n0(f['year_one_kwh'])} kWh. {yr['basis']}"], [["Result", "Value"], ["Net present value", f"{n0(f['npv'])} {i['currency']}"], ["Internal rate of return", "Not reached" if f["irr_pct"] is None else f"{f['irr_pct']:.1f}%"], ["Simple payback", "Not reached" if f["simple_payback_years"] is None else f"{f['simple_payback_years']:.1f} years"], ["Discounted payback", "Not reached" if f["discounted_payback_years"] is None else f"{f['discounted_payback_years']:.1f} years"], ["Levelized cost of electricity", f"{f['lcoe_per_kwh']:.4f} {i['currency']} per kWh"]], chart("line", [x["year"] for x in f["cash_flow"]], [("Cumulative", [x["cumulative"] for x in f["cash_flow"]]), ("Discounted", [x["discounted_cumulative"] for x in f["cash_flow"]])], i["currency"])),
             sec("Inputs", None, [["Input", "Value"]] + [[k.replace("_", " "), str(v)] for k, v in i.items()])]
        s.append(sec("Exposure by data source", ["Shortfall is counted only on hours that have a meter reading and that estimate."], [["Source", "Shortfall kWh", f"Exposure {cur}"]] + [[SOURCE_NAMES[k], n0(max(0, y["estimates"][f"hybrid_{k}"]["gap_kwh"])), n0(max(0, y["estimates"][f"hybrid_{k}"]["gap_kwh"]) * t, 2)] for k in SOURCES]))
        act = ["Replace assumed prices with contract values before using these figures in a decision."]
    elif kind == "maintenance":
        with session() as q:
            ts = q.scalars(select(MaintenanceTask).where(MaintenanceTask.plant_id == plant_id)).all()
        s = [sec("Tasks", ["Recovery values are estimates entered by the user, not measured results." if ts else "No maintenance tasks have been created."], [["Task", "Status", "Scheduled", "Hours", "Cost", "Recovery kWh/day"]] + [[x.title, x.status, x.scheduled_for or "Not scheduled", str(x.fields["hours"]), n0(x.fields["cost"]), n0(x.fields["recovery_kwh_per_day"])] for x in ts] if ts else None)]
        act = ["After each task, compare weather-corrected output before and after to measure the real benefit."]
    elif kind == "degradation":
        r = load_result("e11_degradation")["result"]
        q = r["sources"]
        s = [sec("Trend of weather-corrected output, 2019 to October 2023", [r["note"]], [["Source", "Year on year, % a year (95% interval)", "Theil-Sen", "Huber", "Days"]] + [[SOURCE_NAMES[k], f"{q[k]['year_on_year_pct']:+.2f} ({q[k]['year_on_year_ci'][0]:+.2f} to {q[k]['year_on_year_ci'][1]:+.2f})", f"{q[k]['theil_sen_pct']:+.2f}", f"{q[k]['huber_pct']:+.2f}", str(q[k]["days"])] for k in SOURCES], chart("line", [m["month"] for m in q["nsrdb"]["monthly"]], [(SOURCE_NAMES[k], [m["index"] for m in q[k]["monthly"]]) for k in SOURCES], "measured / expected"))]
        s.append(sec("Reading", ["All year-on-year intervals include zero, so no decline is shown."] if all(q[k]["year_on_year_ci"][0] < 0 < q[k]["year_on_year_ci"][1] for k in SOURCES) else ["At least one source shows a trend that excludes zero."]))
        act = ["Record cleaning dates. Without them, soiling and ageing cannot be told apart."]
    elif kind == "forecast":
        with session() as q:
            f = q.scalar(select(ForecastRecord).where(ForecastRecord.plant_id == plant_id).order_by(ForecastRecord.id.desc()))
        if f:
            dd = f.data["daily"]
            s = [sec("Latest forecast", [f"Issued {f.issued_at} from {f.weather_source}. {f.data['note']}"], [["Day", "Forecast kWh", "Peak kW"]] + [[x["day"], n0(x["kwh"]), n0(x["peak_kw"])] for x in dd], chart("line", [x["day"] for x in dd], [("Forecast", [x["kwh"] for x in dd])], "kWh a day"))]
        else:
            s = [sec("Latest forecast", ["No forecast has been issued yet. Run one on the Energy Forecasting page."])]
        r = load_result("e13_forecasting")["result"]["scores"]["unseen"]["24"]
        s.append(sec("How accurate are day-ahead forecasts?", ["Measured on January to October 2023, daylight hours, without knowing future weather."], [["Method", "Error kW", "Better than same hour yesterday"]] + [[x["model"], n0(x["mae"], 1), f"{x['skill_vs_naive_pct']:+.0f}%"] for x in r if x["weather"] == "none"]))
        act = ["Treat the prediction range as model error only. Weather-forecast error comes on top."]
    elif kind == "twin":
        sim = True
        with session() as q:
            x = q.get(SavedScenario, int(params["scenario_id"])) if params.get("scenario_id") else q.scalar(select(SavedScenario).where(SavedScenario.plant_id == plant_id).order_by(SavedScenario.id.desc()))
        if not x:
            raise Problem(409, "no_scenario", "Save a scenario on the What-If Simulator page first.")
        r = x.result
        s = [sec(f"Scenario: {x.name}", ["Simulated. " + r["basis"], "Changes: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in x.changes.items() if v not in (None, 0, 0.0))], [["", "Baseline", "Scenario"], ["Annual energy kWh", n0(r["baseline"]["energy_kwh"]), n0(r["modified"]["energy_kwh"])], ["Peak kW", n0(r["baseline"]["peak_kw"]), n0(r["modified"]["peak_kw"])], ["Hours at the AC limit", n0(r["baseline"]["clipped_hours"]), n0(r["modified"]["clipped_hours"])]], chart("bar", ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], [("Baseline", r["baseline"]["monthly_kwh"]), ("Scenario", r["modified"]["monthly_kwh"])], "kWh a month"))]
        act = ["Check a scenario against a real measurement before spending money on it."]
    elif kind == "research":
        with session() as q:
            x = q.get(Study, params["study_id"]) if params.get("study_id") else q.scalar(select(Study).where(Study.plant_id == plant_id, Study.result.is_not(None)).order_by(Study.created_at.desc()))
        if x and x.result:
            from .lab import flat
            rows = flat(x.result)
            if rows and "model" in rows[0]:
                tb = [["Model", "Source", "2022 MAE kW", "2022 RMSE kW", "2023 MAE kW"]] + [[r["model"], r["source"], n0(r.get("test_mae"), 1), n0(r.get("test_rmse"), 1), n0(r.get("unseen_mae"), 1)] for r in rows]
            else:
                tb = [["Quantity", "Value"]] + [[r["path"], n0(r["value"], 3) if isinstance(r["value"], (int, float)) and not isinstance(r["value"], bool) else str(r["value"])[:120]] for r in rows[:70]]
            s = [sec(x.name, [x.description or "No description.", f"Experiment {x.id}, recipe {x.recipe_sha256}. Inputs are frozen."], tb)]
        else:
            s = _models() + _sub()
        act = ["Repeat the experiment from its recipe to confirm the numbers."]
    facts = [["Plant", w.name], ["Location", f"{w.site.latitude}, {w.site.longitude} ({w.tz})"], ["Size", f"{w.site.dc_kwp:g} kWp DC, {w.site.ac_limit_kw:g} kW AC limit"], ["Orientation", f"Tilt {w.site.tilt:g}°, azimuth {w.site.azimuth:g}°"], ["Period", f"{a} to {b} (local dates)"], *[["Dataset", f"{d['name']}, SHA-256 {d['sha256'][:24]}…"] for d in w.datasets],
             *[["Model", f"{SOURCE_NAMES[k]}: {r['name']} version {r['version']}, SHA-256 {r['sha256'][:16]}…"] for k, r in w.records.items()], ["Program version", code_version()]]
    return insight.clean({"sections": s + tail, "actions": act, "facts": facts, "method": ["Irradiance is converted to the panel plane (Hay-Davies; NASA is first split with the Erbs model). Cell temperature uses the SAPM model, power the PVWatts equations with listed losses and an AC limit.", "The learned correction is a gradient-boosted model trained on 2019 and 2020. Ranges come from July to December 2021."],
                    "assumptions": [f"Losses {w.site.total_loss() * 100:.1f}% in total; temperature coefficient {w.site.gamma_pdc * 100:.2f}% per °C.", "Meter labels mark the start of each interval.", "The AC limit of 706 kW was taken from readings before the study period; the nameplate total is 662.4 kW."],
                    "limitations": ["Results come from one plant. Satellite cells cover several kilometres and can miss local cloud or smoke.", "Generation value is not a billing record. Detected incidents are not confirmed faults."]}), sim


def _draw(c, height=165):
    from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
    from reportlab.pdfbase.pdfmetrics import stringWidth

    from .reports import W
    pal = [MEAS, PHYS, MLC, SUN]
    d, x0, y0, wd, ht = Drawing(W, height), 46, 30, W - 54, height - 52
    vals = [v for s in c["series"] for v in s["values"] if v is not None]
    if not vals:
        return d
    lo, hi = min(0, *vals), max(0, *vals)
    if c["kind"] == "line" and lo >= 0 and min(vals) > .5 * hi:
        lo = min(vals) * .95
    raw = (hi - lo) / 4 or 1
    mag = 10 ** np.floor(np.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    lo, hi = np.floor(lo / step) * step, np.ceil(hi / step) * step
    Y = lambda v: y0 + (v - lo) / (hi - lo) * ht
    for k in np.arange(lo, hi + step / 2, step):
        d.add(Line(x0, Y(k), x0 + wd, Y(k), strokeColor=colors.HexColor("#d5dce3"), strokeWidth=.4))
        d.add(String(x0 - 4, Y(k) - 2.5, f"{k:,.3g}" if abs(hi) < 10 else f"{k:,.0f}", fontName="Noto", fontSize=6.5, textAnchor="end", fillColor=MUTE))
    n = len(c["labels"])
    every = max(1, int(np.ceil(n / (7 if max(map(len, c["labels"])) > 12 else 13))))
    for i in range(0, n, every):
        lab = c["labels"][i]
        fs = 6.2 if len(lab) > 12 else 6.5
        room = wd / n * every - 2
        while stringWidth(lab, "Noto", fs) > room and len(lab) > 4:
            lab = lab[:-2].rstrip() + "…" if not lab.endswith("…") else lab[:-2].rstrip() + "…"
        d.add(String(x0 + (i + .5) / n * wd, y0 - 10, lab, fontName="Noto", fontSize=fs, textAnchor="middle", fillColor=MUTE))
    lx = x0
    for k, s in enumerate(c["series"]):
        col = pal[k % 4]
        if c["kind"] == "bar":
            bw = wd / n * .78 / len(c["series"])
            for i, v in enumerate(s["values"]):
                if v is not None:
                    a, b = sorted((Y(0), Y(v)))
                    d.add(Rect(x0 + (i + .11) / n * wd + k * bw, a, bw * .92, max(b - a, .4), fillColor=col, strokeColor=None))
            d.add(Rect(lx, height - 12, 9, 7, fillColor=col, strokeColor=None))
            lx += 13
        else:
            dash, seg = [None, [4, 2], [1.2, 1.6], [6, 2, 1, 2]][k % 4], []
            for i, v in enumerate([*s["values"], None]):
                if v is not None:
                    seg += [x0 + (i + .5) / n * wd, Y(v)]
                elif seg:
                    d.add(PolyLine(seg if len(seg) > 2 else [seg[0] - 1.5, seg[1], seg[0] + 1.5, seg[1]], strokeColor=col, strokeWidth=1.1, strokeDashArray=dash))
                    seg = []
            d.add(Line(lx, height - 8, lx + 18, height - 8, strokeColor=col, strokeWidth=1.4, strokeDashArray=dash))
            lx += 22
        d.add(String(lx, height - 10.5, s["name"], fontName="Noto", fontSize=7, fillColor=MEAS))
        lx += stringWidth(s["name"], "Noto", 7) + 12
    d.add(String(x0, 6, c["unit"], fontName="Noto", fontSize=6.8, fillColor=MUTE))
    return d


def pdf(r) -> bytes:
    c = r.content
    st = [P(r.title, H1), P(f"{KINDS[r.kind]}  |  report {r.id}  |  {r.created_at[:16].replace('T', ' ')} UTC", S), Spacer(1, 6)]
    if r.simulated:
        st.append(P("SIMULATED. This report describes a calculation, not measured performance.", CB))
    st.append(P("Screening evidence. It does not prove a fault, a loss or anyone's responsibility.", S))

    def tab(t):
        n = len(t[0])
        ln = [max(6, min(60, max(len(str(row[i])) for row in t))) for i in range(n)]
        tot = sum(x ** .75 for x in ln)
        return table(t, [x ** .75 / tot for x in ln])
    for x in c["sections"]:
        head = [P(x["title"], H2), *[P(t) for t in x["text"]]]
        if x["chart"]:
            st += [KeepTogether([*head, Spacer(1, 4), _draw(x["chart"])])]
            head = []
        if x["table"]:
            st += [*head, Spacer(1, 3), tab(x["table"])]
        else:
            st += head
    st += [P("Suggested next actions", H2), *[P(f"{i}. {t}") for i, t in enumerate(c["actions"], 1)], P("Provenance", H2), table([["Item", "Value"], *c["facts"]], [.2, .8]), P("Method", H2), *[P(t) for t in c["method"]], P("Assumptions", H2), *[P(t) for t in c["assumptions"]], P("Limitations", H2), *[P(t) for t in c["limitations"]]]
    buf = io.BytesIO()

    def deco(cv, doc):
        cv.saveState()
        if r.simulated:
            cv.setFont("Noto-Bold", 58)
            cv.setFillColor(colors.HexColor("#b91c1c"), alpha=.13)
            cv.translate(A4[0] / 2, A4[1] / 2)
            cv.rotate(52)
            cv.drawCentredString(0, 0, "SIMULATED DATA")
            cv.restoreState()
            cv.saveState()
        cv.setFont("Noto", 7)
        cv.setFillColor(MUTE)
        cv.drawString(18 * mm, 10 * mm, f"SolarTrust AI  |  report {r.id}" + ("  |  SIMULATED" if r.simulated else ""))
        cv.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        cv.restoreState()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm, title=r.title, author="SolarTrust AI").build(st, onFirstPage=deco, onLaterPages=deco)
    return buf.getvalue()


def tables(r) -> list[tuple[str, list]]:
    out = [(x["title"], x["table"]) for x in r.content["sections"] if x["table"]]
    for x in r.content["sections"]:
        if x["chart"]:
            c = x["chart"]
            out.append((x["title"] + " (chart data)", [["", *[s["name"] for s in c["series"]]]] + [[lab, *[s["values"][i] for s in c["series"]]] for i, lab in enumerate(c["labels"])]))
    return [*out, ("Provenance", [["Item", "Value"], ["Report", r.id], ["Simulated", "Yes" if r.simulated else "No"], *r.content["facts"]])]


def csv(r) -> bytes:
    import csv as c

    from .ingest import safe_cell
    b = io.StringIO()
    w = c.writer(b, lineterminator="\r\n")
    for t, rows in tables(r):
        w.writerow([safe_cell(t)])
        w.writerows([safe_cell(x) for x in row] for row in rows)
        w.writerow([])
    return b.getvalue().encode("utf-8-sig")


def xlsx(r) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from .ingest import safe_cell
    wb = Workbook()
    wb.remove(wb.active)
    for i, (t, rows) in enumerate(tables(r), 1):
        s = wb.create_sheet(f"{i} " + "".join(ch for ch in t if ch.isalnum() or ch == " ")[:26])
        for row in rows:
            s.append([safe_cell(x) for x in row])
        for cell in s[1]:
            cell.font = Font(bold=True)
        for col in s.columns:
            s.column_dimensions[col[0].column_letter].width = min(60, max(len(str(x.value or "")) for x in col) + 2)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()



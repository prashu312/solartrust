"""Local evidence assistant: keyword intent -> structured query -> templated answer with citations. No language model."""
from __future__ import annotations

import re

import pandas as pd

from .views import frame, run_view

EXAMPLES = ["Why was this day flagged?", "How much revenue is at risk?", "Which readings were excluded?", "How do the two models compare?",
            "How uncertain is this?", "Where does the data come from?", "Was sunlight also low?"]
CUR = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}


def money(v: float, cur: str) -> str:
    return f"{CUR.get(cur, cur + ' ')}{v:,.2f}"


def local(ts, tz) -> str:
    return pd.Timestamp(ts).tz_convert(tz).strftime("%d %b %Y %H:%M")


def _date(q: str, view: dict):
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", q)
    if m:
        return m[1]
    m = re.search(r"\b(\d{1,2})\s+([a-z]{3})[a-z]*(?:\s+(\d{4}))?\b", q) or None
    if m:
        try:
            return str(pd.Timestamp(f"{m[1]} {m[2]} {m[3] or view['start'][:4]}").date())
        except ValueError:
            return None
    return None


def answer(s, run, question: str, day: str | None = None) -> dict:
    v = run_view(s, run)
    r, tz, cur = v["result"], v["timezone"], v["financial"].get("currency") or ""
    q = question.lower().strip()
    d = _date(q, v) or day
    prim = r["models"][r["primary_model"]]
    cites = [{"run_id": v["id"], "label": f"Run {v['id']}, {v['start']} to {v['end']}"}]
    if v["simulated"]:
        cites.append({"run_id": v["id"], "label": "Simulated data: not a statement about the real plant"})

    def cite_event(e):
        cites.append({"run_id": v["id"], "label": f"Event {e['rank']}", "start": e["start"], "end": e["end"]})
    has = lambda *w: any(x in q for x in w)
    if has("exclud", "reject", "missing reading", "left out"):
        ql = r["quality"]
        parts = [f"{ql['comparable_daylight']} of {ql['daylight_intervals']} daylight intervals were compared ({ql['coverage_pct']:.1f}% coverage)."]
        names = {"missing_meter": "had no meter reading", "partial_meter": "had only part of their readings", "implausible_reading": "had an implausible reading",
                 "missing_weather": "had no weather value", "low_light": "were too dim for percentage alerts (still counted in energy totals)"}
        parts += [f"{n} {names[k]}." for k, n in ql["status_counts"].items() if k in names]
        parts.append(f"{ql['night_intervals']} night intervals never raise alerts.")
        for g in r["sensor_gaps"][:5]:
            cites.append({"run_id": v["id"], "label": f"Gap: {g['reason']}", "start": g["start"], "end": g["end"]})
        rej = v["feeds"]["meter"]["rejected_count"]
        if rej:
            parts.append(f"{rej} rows of the source file were rejected at import, for example: {v['feeds']['meter']['rejected'][0]['reason']}.")
        return _out("exclusions", " ".join(parts), cites)
    if has("revenue", "money", "cost", "financ", "tariff", "exposure", "risk"):
        if prim["revenue_exposure"] is None:
            return _out("exposure", "No tariff is set for this run, so exposure cannot be estimated.", cites)
        t = (f"Estimated exposure is {money(prim['revenue_exposure'], cur)}: a shortfall of {prim['shortfall_kwh']:,.0f} kWh against the "
             f"{'learned' if r['primary_model'] == 'ml' else 'physics'} estimate, times a tariff of {money(v['financial']['tariff'], cur)} per kWh.")
        if prim["exposure_range"]:
            t += f" The 90% range is {money(prim['exposure_range'][0], cur)} to {money(prim['exposure_range'][1], cur)}."
        t += " This values generation, not billed export, and is not a proven loss."
        return _out("exposure", t, cites)
    if has("sun", "cloud", "weather", "irradiance"):
        f = frame(run)
        f = f[f.lit.astype(bool)]
        days = f.groupby(f.index.tz_convert(tz).strftime("%Y-%m-%d"))
        if not d or d not in days.groups:
            tot = days.ghi.sum()
            d = tot.idxmin()
        x = f.loc[days.groups[d]]
        h = r["interval_minutes"] / 60
        cites.append({"run_id": v["id"], "label": f"Weather rows for {d}", "start": x.index[0].isoformat(), "end": x.index[-1].isoformat()})
        med = float(days.ghi.sum().median())
        t = (f"On {d} the weather feed gave {x.ghi.sum() * h / 1000:.2f} kWh/m² of sunlight, {x.ghi.sum() / med * 100:.0f}% of the median day in this window. "
             f"Physics expected {x.physics_kw.sum() * h:,.0f} kWh and the meter recorded {x.measured_kw.sum() * h:,.0f} kWh.")
        return _out("weather", t, cites)
    if has("why", "flag", "event", "alert"):
        ev = r["events"]
        if d:
            a, b = pd.Timestamp(d, tz=tz), pd.Timestamp(d, tz=tz) + pd.Timedelta("1D")
            ev = [e for e in ev if pd.Timestamp(e["start"]) < b and pd.Timestamp(e["end"]) > a]
        if not ev:
            return _out("why_flagged", f"No review event covers {d or 'this window'}. The rule needs {v['params']['min_run']} consecutive valid daylight intervals below the lower bound.", cites)
        e = ev[0]
        cite_event(e)
        ref = {"ml_band": "the learned model's 90% lower bound", "physics_band": "the physics 90% lower bound"}.get(e["rule"], f"{100 - v['params']['fixed_pct']:.0f}% of the physics estimate")
        t = (f"From {local(e['start'], tz)} to {local(e['end'], tz)} output stayed below {ref} for {e['intervals']} valid daylight intervals. "
             f"Expected {e['expected_kwh']:,.0f} kWh, measured {e['measured_kwh']:,.0f} kWh, a gap of {e['gap_kwh']:,.0f} kWh, while sunlight averaged {e['mean_ghi']:.0f} W/m². "
             f"Next check: {e['next_check']} The data does not show the cause.")
        if len(ev) > 1:
            t += f" {len(ev) - 1} more event(s) match."
        return _out("why_flagged", t, cites)
    if has("compare", "model", "physics", "learned", "ml"):
        t = [f"{ {'physics': 'Physics', 'ml': 'Learned'}[k]} estimate: {m['expected_kwh']:,.0f} kWh, signed gap {m['signed_gap_kwh']:+,.0f} kWh ({m['relative_gap_pct']:+.1f}%)." for k, m in r["models"].items()]
        if r.get("ml_suppressed_reason"):
            t.append("Learned estimate not shown: " + r["ml_suppressed_reason"])
        return _out("models", " ".join(t) + f" Measured: {prim['measured_kwh']:,.0f} kWh.", cites)
    if has("uncertain", "confiden", "sure", "range", "accura"):
        rg = prim["expected_range_kwh"]
        t = (f"The expected total is {prim['expected_kwh']:,.0f} kWh with a 90% range of {rg[0]:,.0f} to {rg[1]:,.0f} kWh, taken from errors over similar-length windows in the calibration year. "
             "Seasons or faults unlike that year can fall outside it." if rg else "No calibrated range is available because there is not enough earlier data for this plant.")
        return _out("uncertainty", t, cites)
    if has("source", "data come", "where", "satellite", "licen", "meter"):
        fm, fw = v["feeds"]["meter"], v["feeds"]["weather"]
        return _out("sources", f"Meter: {fm['source']} ({fm['evidence_type']}). Weather: {fw['source']} ({fw['evidence_type']}). Common interval: {r['interval_minutes']} minutes.", cites)
    return _out("unknown", "I can only answer from this run's stored results. Try one of the suggested questions.", [], EXAMPLES)


def _out(intent, text, cites, suggestions=None):
    return {"intent": intent, "answer": text, "citations": cites, "method": "Local rules and stored results; no language model", "suggestions": suggestions or []}

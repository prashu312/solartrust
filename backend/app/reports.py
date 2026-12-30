"""PDF evidence report and CSV interval export."""
from __future__ import annotations

import io
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import pandas as pd
from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .assistant import local, money
from .ingest import safe_cell
from .views import frame, run_view

ASSETS = Path(__file__).parent / "assets"
pdfmetrics.registerFont(TTFont("Noto", ASSETS / "NotoSans-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Noto-Bold", ASSETS / "NotoSans-Bold.ttf"))
pdfmetrics.registerFontFamily("Noto", normal="Noto", bold="Noto-Bold", italic="Noto", boldItalic="Noto-Bold")
INK, MUTE, RULE = colors.HexColor("#17212b"), colors.HexColor("#55616d"), colors.HexColor("#c9d1d8")
MEAS, PHYS, MLC, FLAG, SUN = colors.HexColor("#111827"), colors.HexColor("#b45309"), colors.HexColor("#1d4ed8"), colors.HexColor("#fbd5d5"), colors.HexColor("#0f766e")
B = ParagraphStyle("b", fontName="Noto", fontSize=9, leading=13, textColor=INK)
S = ParagraphStyle("s", parent=B, fontSize=7.6, leading=10.4, textColor=MUTE)
H1 = ParagraphStyle("h1", parent=B, fontName="Noto-Bold", fontSize=18, leading=23)
H1K = ParagraphStyle("h1k", parent=H1, keepWithNext=1)
H2 = ParagraphStyle("h2", parent=B, fontName="Noto-Bold", fontSize=12, leading=16, spaceBefore=9, spaceAfter=4, keepWithNext=1)
C = ParagraphStyle("c", parent=B, fontSize=8, leading=10.6)
CB = ParagraphStyle("cb", parent=C, fontName="Noto-Bold")
W = A4[0] - 36 * mm

RULE_TEXT = {"ml_band": "the learned estimate's 90% lower bound", "physics_band": "the physics 90% lower bound", "fixed_pct": "a fixed percentage of the physics estimate"}


def P(t, st=B):
    return Paragraph(escape(str(t)), st)


def table(rows, widths, head=True):
    t = Table([[P(c, CB if (head and i == 0) else C) if not hasattr(c, "wrap") else c for c in r] for i, r in enumerate(rows)],
              colWidths=[W * x for x in widths], repeatRows=1 if head else 0)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), .4, RULE), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 3)] + ([("LINEBELOW", (0, 0), (-1, 0), .9, INK)] if head else [])))
    return t


def chart(f, series, unit, tz, height, events=()):
    d = Drawing(W, height)
    x0, y0, w, h = 34, 24, W - 42, height - 42
    ymax = max(float(np.nanmax(f[c].to_numpy(float))) if f[c].notna().any() else 0 for c, *_ in series)
    step = next((s for s in (5, 10, 20, 25, 50, 100, 200, 250, 500, 1000) if ymax / s <= 5), 2000)
    top = max(step, np.ceil(ymax / step) * step)
    t = f.index.as_unit("s").asi8.astype(float)
    X = lambda s: x0 + (s - t[0]) / max(t[-1] - t[0], 1) * w
    Y = lambda v: y0 + v / top * h
    for e in events:
        a, b = pd.Timestamp(e["start"]).timestamp(), pd.Timestamp(e["end"]).timestamp()
        a, b = X(max(a, t[0])), X(min(b, t[-1]))
        d.add(Rect(a, y0, max(b - a, 1.2), h, fillColor=FLAG, strokeColor=None))
    for k in range(int(top / step) + 1):
        y = Y(k * step)
        d.add(Line(x0, y, x0 + w, y, strokeColor=RULE, strokeWidth=.4))
        d.add(String(x0 - 4, y - 2.5, f"{k * step:g}", fontName="Noto", fontSize=6.5, textAnchor="end", fillColor=MUTE))
    lt = f.index.tz_convert(tz)
    mids = [i for i in range(len(f)) if lt[i].hour == 0 and lt[i].minute < 1]
    every = max(1, int(np.ceil(len(mids) / 9)))
    for i in mids[::every]:
        d.add(Line(X(t[i]), y0, X(t[i]), y0 - 3, strokeColor=MUTE, strokeWidth=.5))
        if X(t[i]) < x0 + w - 12:
            d.add(String(X(t[i]), y0 - 11, lt[i].strftime("%d %b"), fontName="Noto", fontSize=6.5, textAnchor="middle", fillColor=MUTE))
    d.add(String(x0 + w / 2, 2, f"Plant local date ({tz})", fontName="Noto", fontSize=6.5, textAnchor="middle", fillColor=MUTE))
    lx = x0
    for col, name, color, dash, width in series:
        v = f[col].to_numpy(float)
        seg: list[float] = []
        for i in range(len(v) + 1):
            if i < len(v) and not np.isnan(v[i]):
                seg += [X(t[i]), Y(v[i])]
            elif seg:
                if len(seg) >= 4:
                    d.add(PolyLine(seg, strokeColor=color, strokeWidth=width, strokeDashArray=dash))
                seg = []
        d.add(Line(lx, height - 8, lx + 18, height - 8, strokeColor=color, strokeWidth=width + .3, strokeDashArray=dash))
        d.add(String(lx + 21, height - 10.5, name, fontName="Noto", fontSize=7, fillColor=INK))
        lx += 21 + pdfmetrics.stringWidth(name, "Noto", 7) + 12
    if events:
        d.add(Rect(lx, height - 11, 10, 7, fillColor=FLAG, strokeColor=None))
        d.add(String(lx + 13, height - 10.5, "review event", fontName="Noto", fontSize=7, fillColor=INK))
    d.add(String(x0 + w, height - 10.5, unit, fontName="Noto", fontSize=7, textAnchor="end", fillColor=MUTE))
    return d


def next_actions(v: dict) -> list[str]:
    r = v["result"]
    out = [f"Event {e['rank']} ({local(e['start'], v['timezone'])}): {e['next_check']}" for e in r["events"][:5]]
    if r["sensor_gaps"]:
        out.append(f"Recover {sum(g['intervals'] for g in r['sensor_gaps'])} daylight intervals without a usable reading from the logger or the meter's own memory.")
    if not out:
        out.append("No review event was raised in this window. No inspection is suggested by this screening alone.")
    return out


def pdf(s, run) -> bytes:
    v = run_view(s, run)
    r, tz, fin = v["result"], v["timezone"], v["financial"]
    cur = fin.get("currency") or ""
    f = frame(run)
    kwh = lambda x: "Unavailable" if x is None else f"{x:,.1f} kWh"
    rng = lambda x, fmt: "Unavailable" if not x else f"{fmt(x[0])} to {fmt(x[1])}"
    mny = lambda x: "Unavailable" if x is None else money(x, cur)
    st: list = [P("Solar generation assessment", H1), P(f"{v['plant_name']}  |  {v['start']} to {v['end']} (local dates)  |  {v['mode_label']}"),
                P(f"Run {v['id']}  |  created {v['created_at']}  |  code {v['code_version']}  |  plant version {v['plant_version']}", S), Spacer(1, 6)]
    if v["simulated"]:
        why = "The meter series was altered on purpose." if v["mode"] == "scenario" else "Both feeds are computer generated."
        st.append(P(f"SIMULATED. {why} This report says nothing about the real plant's performance.", CB))
    st.append(P("This is screening evidence. It does not diagnose a fault, prove a loss, or establish wrongdoing."))
    st.append(P("Findings", H2))
    names = {"physics": "Physics estimate", "ml": "Learned estimate"}
    ks = list(r["models"])
    M = r["models"]
    rows = [["Measure", *[names[k] for k in ks]],
            ["Expected energy", *[kwh(M[k]["expected_kwh"]) for k in ks]], ["Expected, 90% range", *[rng(M[k]["expected_range_kwh"], kwh) for k in ks]],
            ["Measured energy (same intervals)", *[kwh(M[k]["measured_kwh"]) for k in ks]],
            ["Signed gap (expected minus measured)", *[f"{M[k]['signed_gap_kwh']:+,.1f} kWh ({M[k]['relative_gap_pct']:+.1f}%)" if M[k]["relative_gap_pct"] is not None else "Unavailable" for k in ks]],
            ["Estimated shortfall", *[kwh(M[k]["shortfall_kwh"]) for k in ks]], ["Shortfall, 90% range", *[rng(M[k]["shortfall_range_kwh"], kwh) for k in ks]],
            ["Estimated revenue exposure", *[mny(M[k]["revenue_exposure"]) for k in ks]], ["Exposure, 90% range", *[rng(M[k]["exposure_range"], mny) for k in ks]]]
    st.append(table(rows, [.38] + [.62 / len(ks)] * len(ks)))
    st.append(P(f"Tariff {mny(fin.get('tariff'))} per kWh. {fin.get('tariff_note') or ''}. Exposure values generation, not billed export.", S))
    if r.get("ml_suppressed_reason"):
        st.append(P("Learned estimate not shown. " + r["ml_suppressed_reason"], S))
    ser = [("physics_kw", "Physics", PHYS, [4, 2], .9)] + ([("ml_kw", "Learned", MLC, [1.2, 1.6], 1)] if "ml" in M else []) + [("measured_kw", "Measured", MEAS, None, 1)]
    st.append(KeepTogether([P("Generation", H2), chart(f, ser, "kW, interval mean", tz, 165, r["events"])]))
    st.append(KeepTogether([P("Sunlight used by the model", H2), chart(f, [("ghi", "Horizontal irradiance (GHI)", SUN, None, .9)], "W/m²", tz, 115)]))
    st.append(P("Review events", H2))
    if r["events"]:
        rows = [["No.", "Period (plant local time)", "Daylight", "Gap, 90% bounds", "What was seen"]]
        for e in r["events"][:20]:
            b = f" ({e['gap_low_kwh']:,.0f} to {e['gap_high_kwh']:,.0f})" if e["gap_low_kwh"] is not None else ""
            rows.append([e["rank"], f"{local(e['start'], tz)} to {local(e['end'], tz)}", f"{e['daylight_hours']:.1f} h", f"{e['gap_kwh']:,.0f} kWh{b}",
                         f"{e['flag'].replace('_', ' ').capitalize()}. Mean sunlight {e['mean_ghi']:.0f} W/m²."])
        st.append(table(rows, [.06, .33, .1, .25, .26]))
        if len(r["events"]) > 20:
            st.append(P(f"The 20 largest of {len(r['events'])} events are listed.", S))
    else:
        st.append(P(f"None. An event needs {v['params']['min_run']} consecutive valid daylight intervals below the lower bound."))
    st.append(P("Suggested next actions", H2))
    st += [P(f"{i}. {t}") for i, t in enumerate(next_actions(v), 1)]
    if r.get("scenario_changes"):
        st.append(P("Changes made in this scenario", H2))
        st.append(table([["Change", "Period (plant local time)", "Rows", "Energy before", "Energy after"]] + [
            [f"{c['kind']}" + (f" {c['percent']:g}%" if c.get("percent") else ""), f"{local(c['start'], tz)} to {local(c['end'], tz)}", c["rows_changed"],
             kwh(c["energy_before_kwh"]), kwh(c["energy_after_kwh"])] for c in r["scenario_changes"]], [.16, .4, .08, .18, .18]))
    st += [Spacer(1, 14), P("Where the numbers come from", H1K)]
    for k, title in (("meter", "Measured generation"), ("weather", "Sunlight and weather")):
        d = v["feeds"][k]
        rows = [["Source", d["source"]], ["Type", d["evidence_type"]], ["Observed", f"{d['observed_start']} to {d['observed_end']} (UTC), {d['interval_minutes']}-minute"],
                ["Retrieved", d["retrieved_at"]], ["Time convention", d["time_convention"] or "Interval start"], ["Licence", d["licence"] or "Not stated"],
                ["Citation", d["citation"] or "Not applicable"], ["Checksum", d["sha256"]]]
        if d["measurement_boundary"]:
            rows.insert(2, ["Boundary", d["measurement_boundary"]])
        st += [P(title, H2), table(rows, [.18, .82], head=False)]
    ql = r["quality"]
    st.append(P("Quality checks", H2))
    st.append(table([["Check", "Result"], ["Daylight coverage", f"{ql['coverage_pct']:.1f}% ({ql['comparable_daylight']} of {ql['daylight_intervals']} intervals)"],
                     ["Daylight interval status", ", ".join(f"{a.replace('_', ' ')}: {n}" for a, n in ql["status_counts"].items())],
                     ["Measured zero in good light", f"{ql['measured_daytime_zero']} intervals (kept as possible outage)"],
                     ["Near the AC limit", f"{ql['near_ac_limit_pct']:.1f}% of judged intervals"], ["Rows rejected at import", v["feeds"]["meter"]["rejected_count"]]], [.32, .68]))
    pl = v["plant"]
    st.append(P("Assumptions", H2))
    st.append(table([["Item", "Value"], ["Location", f"{pl['latitude']}, {pl['longitude']} ({pl['timezone']})"], ["Size", f"{pl['dc_kwp']:g} kWp DC, {pl['ac_limit_kw']:g} kW AC limit"],
                     ["Orientation", f"Tilt {pl['tilt']}°, azimuth {pl['azimuth']}° clockwise from north, {pl['mounting'].replace('_', ' ')}"],
                     ["Losses", f"{pl['total_loss_pct']:.1f}% combined: " + ", ".join(f"{'light-induced degradation' if a == 'lid' else a} {b:g}%" for a, b in pl["losses"].items())],
                     ["AC limit basis", pl.get("ac_limit_note") or "Entered by the user"],
                     ["Alert rule", f"{v['params']['min_run']} consecutive valid daylight intervals; below {RULE_TEXT[r['primary_rule']]}"]], [.2, .8]))
    st.append(P("Method", H2))
    st.append(P("Sun position at each interval midpoint and the irradiance components give plane-of-array sunlight (Hay-Davies). Cell temperature (SAPM), the PVWatts DC model, "
                "the listed losses, inverter efficiency and the AC limit give expected power. Energy is mean kW × hours. No measured generation from this period enters the physics estimate."))
    if "ml" in M:
        st.append(P("The learned estimate adds a gradient-boosted correction fitted only to earlier residuals. Its 90% range comes from a later calibration period. "
                    "Both estimates share the same weather input, so an error in the satellite estimate affects both."))
    st.append(P("Limits of this report", H2))
    st.append(P("Satellite irradiance covers several square kilometres and can miss local cloud, smoke or shade. Unusual seasons can fall outside the calibrated range. "
                "A financial audit would also need the utility bill, meter calibration certificates, inverter logs, maintenance records and curtailment instructions."))
    buf = io.BytesIO()

    def deco(c, doc):
        c.saveState()
        if v["simulated"]:
            c.setFont("Noto-Bold", 58)
            c.setFillColor(colors.HexColor("#b91c1c"), alpha=.13)
            c.translate(A4[0] / 2, A4[1] / 2)
            c.rotate(52)
            c.drawCentredString(0, 0, "SIMULATED DATA")
            c.restoreState()
            c.saveState()
        c.setFont("Noto", 7)
        c.setFillColor(MUTE)
        c.drawString(18 * mm, 10 * mm, f"SolarTrust  |  run {v['id']}" + ("  |  SIMULATED" if v["simulated"] else ""))
        c.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        c.restoreState()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                      title=f"Solar generation assessment {v['id']}", author="SolarTrust").build(st, onFirstPage=deco, onLaterPages=deco)
    return buf.getvalue()


def csv(s, run) -> bytes:
    f, tz, h = frame(run), run.inputs["plant"]["timezone"], run.result["interval_minutes"] / 60
    v = run_view(s, run)
    o = pd.DataFrame({"run_id": run.id, "data_label": "SIMULATED" if v["simulated"] else "OBSERVED", "interval_start_utc": f.index.strftime("%Y-%m-%dT%H:%M:%SZ"),
                      "interval_start_local": [t.isoformat() for t in f.index.tz_convert(tz)], "interval_minutes": run.result["interval_minutes"],
                      "status": f.status.to_numpy(), "included_in_totals": f.comparable.astype(bool).to_numpy()})
    for c in ("measured_kw", "physics_kw", "ml_kw", "ml_lo", "ml_hi"):
        o[c] = f[c].to_numpy()
    for c in ("measured", "physics", "ml"):
        o[f"{c}_kwh"] = (f[f"{c}_kw"] * h).to_numpy()
    for c in ("ghi", "poa_global", "temp_air", "cell_temp"):
        o[c] = f[c].to_numpy()
    flag = np.full(len(f), "", object)
    for e in run.result["events"]:
        flag[(f.index >= pd.Timestamp(e["start"])) & (f.index < pd.Timestamp(e["end"]))] = str(e["rank"])
    o["event"] = flag
    for c in ("run_id", "data_label", "status", "event"):
        o[c] = o[c].map(safe_cell)
    return o.to_csv(index=False, float_format="%.6g", lineterminator="\r\n").encode("utf-8-sig")

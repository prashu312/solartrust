"""Write docs/RESULTS.md and docs/figures/*.svg from the stored experiment files. Nothing is typed by hand."""
import json
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
SRC = {"ground": "Ground sensors", "nasa": "NASA POWER", "nsrdb": "NSRDB"}
COL = {"ground": "#00897b", "nasa": "#c2410c", "nsrdb": "#1d4ed8"}
INK, MUTE, RULE = "#14202e", "#4a5868", "#dce3ea"


def text(x, y, t, size=13, fill=INK, anchor="start", weight=400):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{escape(str(t))}</text>'


def svg(name, w, h, title, body):
    p = ROOT / "docs/figures"
    p.mkdir(exist_ok=True)
    (p / f"{name}.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="Noto Sans, Arial, sans-serif" role="img" aria-label="{escape(title)}"><rect width="{w}" height="{h}" fill="#fff"/>{text(20, 28, title, 16, INK, "start", 700)}{"".join(body)}</svg>\n', encoding="utf-8")


def bars(name, title, rows, unit, top, dec=1):
    """rows: (label, [(value, colour)])"""
    n = max(len(v) for _, v in rows)
    left, w, step = 270, 860, 18 * n + 14
    h, sx = 56 + step * len(rows) + 34, (w - left - 70) / top
    out = []
    for i, (lab, vs) in enumerate(rows):
        y = 50 + i * step
        out.append(text(left - 12, y + 9 * n + 4, lab, 13, INK, "end"))
        for k, (v, c) in enumerate(vs):
            out += [f'<rect x="{left}" y="{y + 18 * k}" width="{max(v * sx, 1):.1f}" height="16" rx="3" fill="{c}"/>', text(left + v * sx + 6, y + 18 * k + 13, f"{v:.{dec}f}", 12, MUTE)]
    out.append(text(left, h - 12, unit, 12, MUTE))
    if n == 3:
        out += [f'<rect x="{560 + 100 * k}" y="16" width="12" height="12" rx="3" fill="{COL[s]}"/>' + text(577 + 100 * k, 27, {"ground": "Ground", "nasa": "NASA", "nsrdb": "NSRDB"}[s], 12, MUTE) for k, s in enumerate(SRC)]
    svg(name, w, h, title, out)


def md(t):
    e = lambda x: str(x).replace("|", "/").replace("\n", " ")
    rows = ["| " + " | ".join(e(h) for h in t["head"]) + " |", "|" + "---|" * len(t["head"]), *("| " + " | ".join(e(c) for c in r) + " |" for r in t["rows"])]
    return f"**{t['title']}**\n\n" + "\n".join(rows) + (f"\n\n{t['note']}" if t["note"] else "") + "\n"


REMARKS = {"e26_uncertainty": "The quantile model with and without conformal correction gives the same numbers because the correction is exactly 0 kW: in 2% of calibration hours the predicted and the measured output are both zero, and the 90% point of the scores falls among these hours."}


def main() -> int:
    from app import provenance, tables
    rec = {n: json.loads((ROOT / f"data/research/{n}.json").read_text(encoding="utf-8")) for n in tables.ALL if (ROOT / f"data/research/{n}.json").exists()}
    o = ["# Experiment results\n", "Written by `scripts/generate_research_figures.py` from the stored files in `data/research/`; do not edit by hand. The laboratory page and the CSV files use the same tables.\n",
         "Errors are mean absolute errors (MAE) in kW unless stated. For models with randomness they are averaged over five random seeds, and the 95% intervals use the same averaged losses (paired bootstrap over 7-day calendar blocks, 2,000 resamples). Rules: [RESEARCH_PROTOCOL.md](RESEARCH_PROTOCOL.md). Only the first question of experiment 39 is confirmatory; everything else is exploratory.\n",
         "![Extra error against the margin](figures/substitution.svg)\n", "![Error of the models](figures/models.svg)\n", "![Artificial 30% losses found](figures/faults.svg)\n", "![Forecast error by horizon](figures/forecast.svg)\n"]
    for g, names in tables.GROUPS.items():
        o.append(f"## {g}\n")
        for n in names:
            if n not in rec:
                o.append(f"### {tables.TITLES[n]}\n\nNot run yet.\n")
                continue
            m = rec[n].get("manifest") or {}
            a = provenance.assess(rec[n])
            o.append(f"### {(m.get('experiment_id') or n)}: {tables.TITLES[n]}\n\n{next(iter((tables.ALL[n].__doc__ or '').strip().splitlines()), '')}\n")
            o += [md(t) for t in tables.tables(n, rec[n]["result"])]
            if n in REMARKS:
                o.append(REMARKS[n] + "\n")
            o.append(f"*Run {m.get('run_id', 'unknown')}, commit {str(m.get('git_commit'))[:8]}, {a['status'].lower().replace('_', ' ')}.*\n")
    (ROOT / "docs/RESULTS.md").write_text("\n".join(o), encoding="utf-8", newline="\n")
    R = {n: x["result"] for n, x in rec.items()}
    if "e03_04_models" in R:
        rows = R["e03_04_models"]["rows"]
        names = [r["name"] for r in sorted((r for r in rows if r["source"] == "nsrdb"), key=lambda r: r["unseen"]["mae"])]
        bars("models", "Error in January to October 2023, mean of five seeds", [(n, [(next(r["unseen"]["mae"] for r in rows if r["name"] == n and r["source"] == s), COL[s]) for s in SRC]) for n in names], "Mean absolute error, kW. Lower is better.", 72)
    if "e08_faults" in R:
        bars("faults", "Days with a 30% loss that were flagged", [(n, [(v["detected_pct"], COL["nsrdb"])]) for n, v in R["e08_faults"]["faults"]["30% loss"].items()], "Percent of days, same alarm budget for every detector", 100, 0)
    lines = []
    if "e05_substitution" in R:
        e = R["e05_substitution"]["results"]
        lines += [(f"{SRC[s]}, {y}", s, e[s][k]["extra_error"]) for s in ("nsrdb", "nasa") for k, y in (("test", "2022"), ("unseen", "2023"))]
    if "e39_blind" in R:
        b = R["e39_blind"]
        lines += [("NSRDB, 2024-2025 (blind)", "nsrdb", b["confirmatory"]["nsrdb"]["extra_error"]), ("NASA POWER, 2024-2025", "nasa", b["second_in_sequence"]["nasa"]["extra_error"])]
    if lines:
        hi = max(30, max(x["ci"][1] for _, _, x in lines) * 1.1)
        lo = min(0, min(x["ci"][0] for _, _, x in lines) * 1.1)
        X, h, body = lambda v: 245 + (v - lo) * 560 / (hi - lo), 62 + 34 * len(lines), []
        for i, (lab, s, x) in enumerate(lines):
            y = 62 + i * 34
            body += [text(230, y + 5, lab, 13, INK, "end", 700 if "blind" in lab else 400), f'<line x1="{X(x["ci"][0]):.1f}" x2="{X(x["ci"][1]):.1f}" y1="{y}" y2="{y}" stroke="{COL[s]}" stroke-width="4"/><circle cx="{X(x["difference"]):.1f}" cy="{y}" r="7" fill="{COL[s]}"/>']
        m = X(R["e05_substitution"]["tolerance_kw"] if "e05_substitution" in R else 14.12)
        body += [f'<line x1="{m:.1f}" x2="{m:.1f}" y1="42" y2="{h - 14}" stroke="{INK}" stroke-width="2" stroke-dasharray="6 5"/>', text(m + 6, 52, "Margin", 12), *(text(X(v), h + 6, v, 12, MUTE, "middle") for v in range(0, int(hi) + 1, 5)), text(245, h + 28, "Extra error over the ground sensor model, kW, with 95% intervals", 12, MUTE)]
        svg("substitution", 860, h + 42, "Satellite instead of ground sensor: extra error", body)
    if "e13_forecasting" in R:
        q = R["e13_forecasting"]["scores"]["unseen"]
        pick = [("Same hour yesterday", MUTE), ("Persistence", "#8593a3"), ("XGBoost on recent output", COL["nsrdb"]), ("Temporal Fusion Transformer", COL["nasa"]), ("Temporal transformer (small)", COL["ground"])]
        hs, body = list(q), []
        top = max(x["mae"] for h in hs for x in q[h] if x["model"] in dict(pick)) * 1.08
        X, Y = lambda i: 70 + i * 560 / (len(hs) - 1), lambda v: 330 - v / top * 270
        body += [f'<line x1="70" x2="630" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{RULE}"/>' + text(60, Y(v) + 4, v, 12, MUTE, "end") for v in range(0, int(top), 25)] + [text(X(i), 350, f"{h} h", 12, MUTE, "middle") for i, h in enumerate(hs)]
        ends = []
        for n, c in pick:
            v = [next((x["mae"] for x in q[h] if x["model"] == n), None) for h in hs]
            if None in v:
                continue
            body.append(f'<polyline fill="none" stroke="{c}" stroke-width="2.5" points="{" ".join(f"{X(i):.1f},{Y(a):.1f}" for i, a in enumerate(v))}"/>')
            ends.append([Y(v[-1]), n, c])
        ends.sort()
        for i in range(1, len(ends)):
            ends[i][0] = max(ends[i][0], ends[i - 1][0] + 17)
        body += [f'<rect x="640" y="{y - 5:.1f}" width="10" height="10" rx="2" fill="{c}"/>' + text(656, y + 4, n, 12) for y, n, c in ends] + [text(70, 372, "Forecast window. Average error over all daylight hours up to the horizon, kW, January to October 2023.", 12, MUTE)]
        svg("forecast", 860, 386, "Forecasts without knowing future weather", body)
    print(f"docs/RESULTS.md: {len(rec)} of {len(tables.ALL)} experiments, figures written")
    return 0


if __name__ == "__main__":
    sys.exit(main())

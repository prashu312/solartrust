"""Offline demonstration readiness and the choice of demonstration cases from the measured record."""
from __future__ import annotations

import json
import time

import pandas as pd
from sqlalchemy import select, text

from . import config, hourly, insight, provenance, realcase, tables, workspace, zoo
from .db import Incident, Plant, RegisteredModel, Run, engine, session
from .pipelines import SOURCES

REVISION = "0003"


def _typical() -> str:
    """How often such a loss is found, read from experiment 8 so that the sentence cannot become outdated."""
    p = config.case_dir() / "research/e08_faults.json"
    if not p.exists():
        return ""
    f = json.loads(p.read_text(encoding="utf-8"))["result"]["faults"]["30% loss"]
    return " On all test days, the daily rules found {:.0f}% of such losses with ground sensors and {:.0f}% with NSRDB.".format(*(f[f"Shortfall against {s} model"]["detected_pct"] for s in ("Ground sensors", "NSRDB")))


def quick() -> bool:
    with session() as s:
        p = s.scalar(select(Plant).where(Plant.slug == "pvdaq-2107"))
        return bool(p and len(set(s.scalars(select(RegisteredModel.source).where(RegisteredModel.plant_id == p.id, RegisteredModel.active)))) == 3 and (config.case_dir() / hourly.PACKAGE).exists())


def cases(w) -> dict:
    """Clear day, dim day, genuine unexplained loss and a healthy day for fault injection, all found by search."""
    f = w.f
    test = zoo.period(f, ("2022-01-01", "2023-01-01"), w.tz)
    k = pd.Index(test.index.tz_convert(w.tz).strftime("%Y-%m-%d"))
    lit = test.elevation > 0
    g = test[lit].groupby(k[lit])
    d = pd.DataFrame({"n": g.size(), "matched": g.matched.sum(), "flag": g.nsrdb_flagged.sum(), "sun": g.nsrdb_ghi_wm2.sum() / g.nsrdb_clearsky_ghi_wm2.sum(), "y": g.actual_ac_kw.sum(), "e": g.pred_nsrdb.sum(), "ground": g.pred_ground.sum(), "poa": g.ground_poa_wm2.sum() / 1000})
    d = d[d.matched == d.n]
    ok = d[(d.y / d.e).between(.93, 1.07) & (d.y / d.ground).between(.93, 1.07)]
    clear = ok[(ok.sun > .97)].sort_values("poa").index[-1]
    dim = d[(d.y / d.e).between(.8, 1.25)].sort_values("sun").index[0]
    strict = ok[(ok.flag == 0) & (ok.sun > .95)].index
    r = workspace.rule_frame(w, test)
    bad = {test.index[i].tz_convert(w.tz).strftime("%Y-%m-%d") for a, b, _ in workspace.group(r) for i in range(a, b + 1)}
    from .incidents import inject
    fault = None
    for day in [x for x in ok[ok.sun > .97].index if x not in bad][::-1][:40]:
        q = inject(w, day, day, "reduction", 30, 10, 16)
        if q["incidents_after"] == 1 and q["incidents_before"] == 0:
            fault = day
            break
    with session() as s:
        inc = sorted((i for i in s.scalars(select(Incident).where(Incident.plant_id == w.plant_id, ~Incident.simulated)) if i.detail["start"] >= "2022"), key=lambda i: -i.detail["gap_kwh"])
    big, part = (inc[0] if inc else None), next((i for i in inc if i.detail["kind"] == "low output"), None)
    row = lambda x: {"day": x, "measured_kwh": float(d.y[x]), "satellite_kwh": float(d.e[x]), "ground_kwh": float(d.ground[x]), "sunlight_pct_of_clear": float(d.sun[x] * 100)}
    j = insight.dashboard(w, "2019-06-15", "2019-06-15")
    return {"verified_day": {"day": "2019-06-15", "measured_kwh": j["measured_kwh"], "noon": "2019-06-15T12:00"}, "clear_day": row(clear), "dim_day": row(dim), "strict_quality_day": row(strict[len(strict) // 2]) if len(strict) else None, "fault_day": None if fault is None else row(fault),
            "outage": None if big is None else {"incident_id": big.id, **{q: big.detail[q] for q in ("start", "end", "gap_kwh", "kind")}}, "unexplained_loss": None if part is None else {"incident_id": part.id, **{q: part.detail[q] for q in ("start", "end", "gap_kwh", "gap_pct", "kind")}}, "how": "Chosen by searching the 2022 record. The fault day is a healthy day on which a 30% loss was confirmed to be detected, so it is not typical." + _typical()}


def check() -> dict:
    out, t0 = [], time.time()

    def do(name, f):
        t = time.time()
        try:
            ok, note = f()
        except Exception as e:  # a readiness report must list the failure instead of stopping at it
            ok, note = False, f"{type(e).__name__}: {e}"[:300]
        out.append({"check": name, "ok": bool(ok), "detail": note, "seconds": round(time.time() - t, 2)})
        return ok

    def migrations():
        with engine().connect() as c:
            v = c.execute(text("select version_num from alembic_version")).scalar()
        return v == REVISION, f"database version {v}, program expects {REVISION}"

    def data():
        v = hourly.verify_package()
        return v["package_matches_pin"] and not v["bad"], f"{v['files_ok']} of {v['files']} files match their checksums"

    def halfhour():
        for x in (realcase.METER, realcase.WEATHER):
            realcase.read_checked(x, config.case_dir())
        return True, "half-hour case files match the manifest"
    box = {}

    def plants():
        with session() as s:
            p = s.scalar(select(Plant).where(Plant.slug == "pvdaq-2107"))
            box["pid"] = p.id
            n = len(s.scalars(select(Run).where(Run.baseline, Run.status == "succeeded")).all())
        return n >= 3, f"plant PVDAQ 2107 present, {n} prepared assessments"

    def models():
        box["w"] = workspace.get(box["pid"])
        return set(box["w"].models) == set(SOURCES), "models load and match their registered checksums: " + ", ".join(f"{k} v{r['version']}" for k, r in box["w"].records.items())

    def counts():
        q = insight.quality(box["w"])
        return q["matches_expected"], f"{q['acceptance']['hours']:,} hours, {q['acceptance']['matched']:,} matched, {q['acceptance']['strict']:,} without fill flags"

    def june():
        r = insight.inspect(box["w"], "2019-06-15T12:00")["values"]
        e = insight.dashboard(box["w"], "2019-06-15", "2019-06-15")["measured_kwh"]
        return abs(e - 4794.24) < .01 and abs(r["actual_ac_kw"] - 612.8) < 1e-3 and abs(r["nsrdb_ghi_wm2"] - 1002.25) < 1e-3, f"15 June 2019: {e:.2f} kWh; noon {r['actual_ac_kw']:.2f} kW"

    def results():
        """Stored results must exist and be unaltered. Whether they are current is a separate statement, not the same tick."""
        st = {}
        for n in tables.ALL:
            p = config.case_dir() / "research" / f"{n}.json"
            st.setdefault(provenance.assess(json.loads(p.read_text(encoding="utf-8")) if p.exists() else None)["status"], []).append(n)
        broken = [n for k in ("FAILED", "INVALID_CHECKSUM", "STALE_DATA", "INCOMPLETE") for n in st.get(k, [])]
        return not broken, ", ".join(f"{len(v)} {k.lower().replace('_', ' ')}" for k, v in sorted(st.items())) + (f"; check {', '.join(broken)}" if broken else "")

    def replay():
        s = insight.series(box["w"], "2019-06-15", "2019-06-16")
        return len(s["time"]) == 48, "48 hourly steps for 15 and 16 June 2019"

    def report():
        from . import reporting
        from .db import ReportRecord, now
        c, sim = reporting.build(box["pid"], "executive", "2022-09-01", "2022-09-30", {})
        b = reporting.pdf(ReportRecord(id="readiness", kind="executive", title="Readiness test", content=c, simulated=sim, created_at=now(), params={}))
        return b[:5] == b"%PDF-", f"test PDF of {len(b) // 1024} KB (not stored)"

    def ui():
        p = config.static_dir()
        return (p / "index.html").exists() and any((p / "assets").glob("*.js")), str(p)
    do("Database migrations", migrations)
    do("Verified dataset checksums", data)
    do("Half-hour case files", halfhour)
    do("Demonstration records", plants)
    if do("Trained models", models):
        do("Record counts", counts)
        do("15 June 2019 reference values", june)
        do("Demonstration dates", lambda: (all(v for k, v in cases(box["w"]).items()), "clear, dim, outage, loss and fault days found"))
        do("Historical replay", replay)
        do("Report generation", report)
    do("Research results", results)
    do("Interface files", ui)
    return {"ready": all(x["ok"] for x in out), "offline_mode": config.external_disabled(), "checks": out, "seconds": round(time.time() - t0, 1)}



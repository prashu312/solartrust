"""Idempotent demo data. Run as `python -m app.seed` after `alembic upgrade head`."""
from __future__ import annotations

import json

import pandas as pd
from sqlalchemy import func, select

from . import incidents, realcase, research, service, store, studies, workspace, zoo
from .config import case_dir
from .db import DatasetVersion, Incident, MaintenanceTask, Plant, PlantVersion, RegisteredModel, Run, session
from .ingest import parse_meter_csv

REAL, SYN = "pvdaq-2107", "synthetic-bengaluru"
WINDOWS = [("2022-09-08", "2022-09-21"), ("2022-02-10", "2022-03-14")]
SYN_WINDOW = ("2024-01-08", "2024-01-21")


def _protocol_2(pid: int) -> list[str]:
    """The prepared models of an earlier version were cleaned with NSRDB. Add a version cleaned without any weather source and use it.

    Only the untouched prepared model is replaced. The old version stays in the registry for a rollback, and a model that someone chose stays active.
    """
    with session() as s:
        ms = s.scalars(select(RegisteredModel).where(RegisteredModel.plant_id == pid)).all()
        todo = [m for m in ms if m.active and m.model == studies.CHOSEN_LIGHT[m.source] and not m.recipe.get("exclusion") and not any(q.source == m.source and q.recipe.get("exclusion") for q in ms)]
        if not todo:
            return []
        ds = s.scalars(select(DatasetVersion).where(DatasetVersion.plant_id == pid).order_by(DatasetVersion.first_ts)).all()
        c = workspace.get(pid, need_models=False).c
        for m in todo:
            workspace.register(s, pid, c, m.model, m.source, None, zoo.SEED, {"ids": [v.id for v in ds], "sha256": [v.sha256 for v in ds]}, True)
        inc = s.scalars(select(Incident).where(Incident.plant_id == pid, ~Incident.simulated)).all()
        used = {t.incident_id for t in s.scalars(select(MaintenanceTask))}
        fresh = all(i.status == "new" and not i.history and i.id not in used for i in inc)
        if fresh:                                           # nobody has worked with them, so they may follow the new models
            for i in inc:
                s.delete(i)
        s.commit()
    return [f"prepared models updated to protocol 2 for {', '.join(m.source for m in todo)} (earlier versions kept)", *(["incidents found again"] if fresh and inc else [])]


def seed() -> list[str]:
    log, data = [], case_dir()
    with session() as s:
        if not s.scalar(select(Plant).where(Plant.slug == REAL)):
            man = realcase.manifest(data)
            xc = json.loads((data / "real/inverter_crosscheck.json").read_text())
            spec = {**realcase.SPEC.as_dict(), "name": "Farm Solar Array, Arbuckle CA (PVDAQ 2107)", "timezone": realcase.TZ, "tariff": 0.10, "currency": "USD",
                    "tariff_note": "Illustrative assumption, not the site's contract rate",
                    "split": realcase.SPLIT, "labels": xc["labels"], "ac_limit_note": man["site"]["ac_limit_basis"]}
            p = Plant(slug=REAL, demo=True)
            s.add(p)
            s.flush()
            s.add(PlantVersion(plant_id=p.id, version=1, spec=spec))
            pm = realcase.load_meter(data)
            store.save_snapshot(s, p.id, "meter", "archive", man["meter"]["product"], pm.readings,
                                {**man["meter"], "kind": "Ground measurement (revenue-grade meter)", "rejected_count": len(pm.rejected), "rejected": pm.rejected[:200],
                                 "parse_notes": pm.notes, "file": realcase.METER, "file_sha256": man["files"]["data/" + realcase.METER]["sha256"]},
                                (data / realcase.METER).read_bytes(), keep_raw=False, retrieved_at=man["retrieved_at"])
            w, _ = realcase.load_weather(data)
            store.save_snapshot(s, p.id, "weather", "archive", man["satellite"]["product"], w,
                                {**man["satellite"], "file": realcase.WEATHER, "file_sha256": man["files"]["data/" + realcase.WEATHER]["sha256"]},
                                (data / realcase.WEATHER).read_bytes(), keep_raw=False, retrieved_at=man["retrieved_at"])
            s.commit()
            log.append("real case loaded")
        if not s.scalar(select(Plant).where(Plant.slug == SYN)):
            spec = {"name": "Synthetic teaching rooftop, Bengaluru", "latitude": 12.97, "longitude": 77.59, "timezone": "Asia/Kolkata", "dc_kwp": 100.0,
                    "ac_limit_kw": 80.0, "tilt": 13, "azimuth": 180, "mounting": "roof_tilted", "tariff": 3.0, "currency": "INR",
                    "tariff_note": "Illustrative assumption"}
            p = Plant(slug=SYN, demo=True, synthetic=True)
            s.add(p)
            s.flush()
            s.add(PlantVersion(plant_id=p.id, version=1, spec=spec))
            raw = (data / "synthetic/meter.csv").read_bytes()
            pm = parse_meter_csv(raw, tz="Asia/Kolkata", ac_limit_kw=80)
            store.save_snapshot(s, p.id, "meter", "synthetic", "SYNTHETIC generator (scripts/make_synthetic.py)", pm.readings,
                                {"kind": "Synthetic, not a measurement", "licence": "Project file", "rejected_count": 0, "rejected": []}, raw,
                                retrieved_at="2024-01-22T00:00:00+00:00")
            raw = (data / "synthetic/weather.csv").read_bytes()
            w = pd.read_csv(data / "synthetic/weather.csv")
            w.index = pd.DatetimeIndex(pd.to_datetime(w.pop("timestamp"), utc=True)).as_unit("ns")
            w["minutes"] = 15
            store.save_snapshot(s, p.id, "weather", "synthetic", "SYNTHETIC generator (scripts/make_synthetic.py)", w,
                                {"kind": "Synthetic, not a satellite estimate", "licence": "Project file"}, raw, retrieved_at="2024-01-22T00:00:00+00:00")
            s.commit()
            log.append("synthetic fixture loaded")
        ids = {p.slug: p.id for p in s.scalars(select(Plant).where(Plant.demo))}
        # Database of an earlier version: correct every version of the built-in case (a demo reset returns to version 1) and recalculate its assessments.
        old = [v for v in s.scalars(select(PlantVersion).where(PlantVersion.plant_id == ids[REAL])) if v.spec.get("split") != realcase.SPLIT]
        if old:
            for v in old:
                v.spec = {**v.spec, "split": realcase.SPLIT}
            for r in s.scalars(select(Run).where(Run.plant_id == ids[REAL], Run.baseline)):
                r.baseline = False
            s.commit()
            log.append("case updated to the current date split")
        have = {(r.plant_id, r.inputs["start"], r.inputs["end"]) for r in s.scalars(select(Run).where(Run.baseline, Run.status == "succeeded"))}
    for slug, wins in ((REAL, WINDOWS), (SYN, [SYN_WINDOW])):
        for a, b in wins:
            if (ids[slug], a, b) not in have:
                rid, _ = service.submit_run(ids[slug], a, b, baseline=True, wait=True)
                with session() as s:
                    r = s.get(Run, rid)
                    r.baseline = True
                    s.commit()
                    if r.status != "succeeded":
                        raise SystemExit(f"Seed run {a} to {b} failed: {r.error}")
                log.append(f"baseline {slug} {a}..{b}")
    with session() as s:                     # so that the first visit to a research page is quick
        for pid in ids.values():
            research.wspace(s, pid)
        pid = ids[REAL]
        new = workspace.import_verified(s, pid)
        s.commit()
        log += new
        have = set(s.scalars(select(RegisteredModel.source).where(RegisteredModel.plant_id == pid, RegisteredModel.active)))
    if have != {"ground", "nasa", "nsrdb"}:
        c = workspace.get(pid, need_models=False).c
        with session() as s:
            ds = s.scalars(select(DatasetVersion).where(DatasetVersion.plant_id == pid).order_by(DatasetVersion.first_ts)).all()
            for src, name in studies.CHOSEN_LIGHT.items():
                if src not in have:
                    workspace.register(s, pid, c, name, src, None, zoo.SEED, {"ids": [v.id for v in ds], "sha256": [v.sha256 for v in ds]}, True)
                    log.append(f"model for {src}")
            s.commit()
    log += _protocol_2(pid)
    w = workspace.get(pid)
    with session() as s:
        if s.scalar(select(func.count(Incident.id)).where(Incident.plant_id == pid)) == 0:
            log.append(f"{incidents.store(s, w)} incidents")
            s.commit()
    return log


if __name__ == "__main__":
    done = seed()
    print("seed:", "; ".join(done) if done else "already up to date")

"""Routes for the 16-page platform. All paths are under /api/v1."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import time
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import APIRouter, File, Query, UploadFile
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import delete, func, select

from . import (
    copilot,
    engineering,
    evalstats,
    explain,
    forecasting,
    hourly,
    incidents,
    insight,
    jobs,
    lab,
    multisite,
    provenance,
    providers,
    readiness,
    reporting,
    service,
    studies,
    tables,
    workspace,
    zoo,
)
from .config import case_dir
from .db import (
    AuditLog,
    Conversation,
    DatasetVersion,
    FinancialConfig,
    ForecastRecord,
    Incident,
    Job,
    MaintenanceTask,
    Plant,
    PlantVersion,
    ProviderStatus,
    RegisteredModel,
    ReportRecord,
    SavedScenario,
    Study,
    now,
    session,
)
from .ingest import safe_cell
from .insight import clean
from .pipelines import SOURCES, Site
from .schemas import Strict
from .service import Problem, get_or_404

r = APIRouter(prefix="/api/v1")
Src = Literal["ground", "nasa", "nsrdb"]


def ws(plant_id: int):
    return workspace.get(plant_id)


def _site(plant_id: int) -> tuple[Site, dict, str]:
    with session() as s:
        spec = service.plant_spec(s, get_or_404(s, Plant, plant_id, "Plant"))
    return Site.from_spec(spec), spec, spec["timezone"]


def page(items: list, offset: int, limit: int) -> dict:
    return {"total": len(items), "offset": offset, "limit": limit, "items": items[offset:offset + limit]}


# ---------------------------------------------------------------- system, jobs, audit
@r.get("/system/demo-readiness", tags=["system"], summary="Checks everything the offline demonstration depends on")
def demo_readiness():
    return readiness.check()


@r.get("/system/capabilities", tags=["system"])
def capabilities():
    return {**lab.capabilities(), "assistant": copilot.ollama()}


@r.get("/jobs", tags=["jobs"])
def job_list(limit: int = Query(30, ge=1, le=200)):
    with session() as s:
        return [{k: v for k, v in jobs.view(j).items() if k not in ("log", "result")} for j in s.scalars(select(Job).order_by(Job.created_at.desc()).limit(limit))]


@r.get("/jobs/{job_id}", tags=["jobs"])
def job(job_id: str):
    with session() as s:
        return jobs.view(get_or_404(s, Job, job_id, "Job"))


@r.post("/jobs/{job_id}/cancel", tags=["jobs"])
def job_cancel(job_id: str):
    if not jobs.cancel(job_id):
        raise Problem(409, "not_running", "Only a waiting or running job can be stopped.")
    return {"job_id": job_id}


@r.post("/jobs/{job_id}/retry", tags=["jobs"])
def job_retry(job_id: str):
    if not jobs.retry(job_id):
        raise Problem(409, "not_failed", "Only a failed or stopped job can be retried.")
    return {"job_id": job_id}


@r.get("/audit", tags=["system"], summary="Changes made through the API, newest first")
def audit(offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
    with session() as s:
        n = s.scalar(select(func.count(AuditLog.id)))
        return {"total": n, "items": [{"at": a.at, "role": a.role, "action": a.action, "status": a.status, "request_id": a.request_id} for a in s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).offset(offset).limit(limit))]}


# ---------------------------------------------------------------- plants (extra actions)
@r.post("/plants/{plant_id}/archive", tags=["plants"])
def archive(plant_id: int, restore: bool = False):
    with session() as s:
        p = get_or_404(s, Plant, plant_id, "Plant")
        if p.demo:
            raise Problem(409, "demo_plant", "The demonstration plants cannot be archived.")
        p.archived = not restore
        s.commit()
        return {"plant_id": plant_id, "archived": p.archived}


@r.get("/plants/{plant_id}/versions", tags=["plants"], summary="Configuration history with the fields that changed")
def versions(plant_id: int):
    with session() as s:
        get_or_404(s, Plant, plant_id, "Plant")
        out, prev = [], {}
        for v in s.scalars(select(PlantVersion).where(PlantVersion.plant_id == plant_id).order_by(PlantVersion.version)):
            out.append({"version": v.version, "created_at": v.created_at, "changed": [k for k in v.spec if prev and v.spec.get(k) != prev.get(k)], "spec": v.spec})
            prev = v.spec
        return out[::-1]


@r.get("/equipment/pvdaq-2107", tags=["plants"], summary="Equipment read from the original PVDAQ metadata file")
def equipment():
    with hourly.open_package() as z:
        m = json.loads(z.read("raw/2107_system_metadata.json"))
    inv, mod, mt = m["Inverters"], m["Modules"], m["Mount"]["Mount 0"]
    i0, m0 = next(iter(inv.values())), next(iter(mod.values()))
    count = sum(int(x["quantity"]) for x in mod.values())
    return {"system_id": m["System"]["system_id"], "name": m["System"]["public_name"], "published_dc_kw": m["System"]["power(kW DC)"], "started_on": m["System"]["started_on"], "comments": m["System"]["comments"], "site": m["Site"], "mount": mt, "module": {"manufacturer": m0["manufacturer"], "model": m0["model"], "type": m0["type"], "count": count, "rating_w": 310, "calculated_dc_kwp": count * .31},
            "inverter": {"manufacturer": i0["manufacturer"], "model": i0["model"], "count": len(inv), "nominal_kw": 27.6, "nominal_total_kw": round(len(inv) * 27.6, 1)}, "source": insight.URLS["meter"].rsplit("/data/", 1)[0] + "/metadata/2107_system_metadata.json"}


# ---------------------------------------------------------------- measurements
@r.get("/plants/{plant_id}/dashboard", tags=["measurements"])
def dashboard(plant_id: int, start: str | None = None, end: str | None = None):
    w = ws(plant_id)
    d = insight.dashboard(w, start, end)
    t, cur, own = copilot._tariff(plant_id, w)
    with session() as s:
        q = select(Incident).where(Incident.plant_id == plant_id, ~Incident.simulated)
        a, b = (int(pd.Timestamp(d[k], tz=w.tz).timestamp()) for k in ("start", "end"))
        rows = [incidents.view(i) for i in s.scalars(q.where(Incident.end_ts >= a, Incident.start_ts <= b + 86400))]
        tasks = s.scalar(select(func.count(MaintenanceTask.id)).where(MaintenanceTask.plant_id == plant_id, MaintenanceTask.status.in_(["open", "scheduled"])))
        f = s.scalar(select(ForecastRecord).where(ForecastRecord.plant_id == plant_id).order_by(ForecastRecord.id.desc()))
    rows.sort(key=lambda x: -x["gap_kwh"])
    d["incidents"] = {"count": len(rows), "open": sum(x["status"] not in ("resolved", "false_alarm") for x in rows), "top": [{k: x[k] for k in ("id", "start", "end", "kind", "severity", "gap_kwh", "status_label")} for x in rows[:6]], "missing_kwh": sum(x["gap_kwh"] for x in rows)}
    d["money"] = {"currency": cur, "tariff": t, "assumed": not own, "generation_value": d["measured_kwh"] * t, "exposure": {s: max(0, d["estimates"][f"hybrid_{s}"]["gap_kwh"]) * t for s in SOURCES}}
    d["open_tasks"], d["forecast"] = tasks, None if f is None else {"issued_at": f.issued_at, "daily": f.data["daily"][:3]}
    return clean(d)


@r.get("/plants/{plant_id}/series", tags=["measurements"])
def series(plant_id: int, start: str | None = None, end: str | None = None, columns: str | None = None):
    return insight.series(ws(plant_id), start, end, columns.split(",") if columns else None)


@r.get("/measurements", tags=["measurements"], summary="Hourly records, paged")
def measurements(plant_id: int, start: str | None = None, end: str | None = None, only: Literal["all", "matched", "strict", "zero_output", "over_nominal"] = "all", order: Literal["time", "-time"] = "time", offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=1000)):
    d = ws(plant_id).window(start, end)
    d = {"all": d, "matched": d[d.matched], "strict": d[hourly.strict(d)], "zero_output": d[d.check_zero_ac_sunny], "over_nominal": d[d.check_meter_over_662kw]}[only]
    if order == "-time":
        d = d[::-1]
    x = d.iloc[offset:offset + limit][[c for c in hourly.DICTIONARY if c in d]]
    return clean({"total": len(d), "offset": offset, "limit": limit, "items": [{"hour_start_utc": i.isoformat(), **v} for i, v in zip(x.index, x.to_dict("records"))]})


def _source_rows(plant_id, start, end, cols, offset, limit):
    d = ws(plant_id).window(start, end)[cols]
    x = d.iloc[offset:offset + limit]
    return clean({"total": len(d), "offset": offset, "limit": limit, "units": {c: hourly.DICTIONARY[c][0] for c in cols}, "items": [{"hour_start_utc": i.isoformat(), **v} for i, v in zip(x.index, x.to_dict("records"))]})


for _path, _group in (("ground-sensors", "ground"), ("nasa", "nasa"), ("nsrdb", "nsrdb")):
    def _make(g):
        cols = [c for c, v in hourly.DICTIONARY.items() if v[1] == g]

        def f(plant_id: int, start: str | None = None, end: str | None = None, offset: int = Query(0, ge=0), limit: int = Query(168, ge=1, le=1000)):
            return _source_rows(plant_id, start, end, cols, offset, limit)
        return f
    r.add_api_route(f"/{_path}", _make(_group), methods=["GET"], tags=["measurements"], name=f"read_{_group}", summary=f"Hourly {_group} observations only")


@r.get("/plants/{plant_id}/heatmap", tags=["measurements"])
def heatmap(plant_id: int):
    w = ws(plant_id)
    if "heat" not in w.memo:
        w.memo["heat"] = insight.heatmap(w)
    return w.memo["heat"]


@r.get("/plants/{plant_id}/compare-sources", tags=["measurements"])
def compare_sources(plant_id: int, start: str | None = None, end: str | None = None):
    return insight.compare(ws(plant_id), start, end)


@r.get("/plants/{plant_id}/inspect", tags=["measurements"], summary="Data Authenticity Inspector: one hour from original samples to estimates")
def inspect(plant_id: int, at: str):
    return insight.inspect(ws(plant_id), at)


@r.get("/plants/{plant_id}/quality", tags=["measurements"])
def quality(plant_id: int):
    w = ws(plant_id)
    if "quality" not in w.memo:
        w.memo["quality"] = insight.quality(w)
    return w.memo["quality"]


# ---------------------------------------------------------------- datasets and providers
@r.get("/datasets", tags=["datasets"])
def datasets(plant_id: int):
    with session() as s:
        return [workspace.dataset_view(v) for v in s.scalars(select(DatasetVersion).where(DatasetVersion.plant_id == plant_id).order_by(DatasetVersion.first_ts))]


@r.get("/datasets/dictionary", tags=["datasets"])
def dictionary():
    return [{"column": k, "unit": u, "group": g, "meaning": m, "allowed_as_input": k not in hourly.TARGET_DERIVED} for k, (u, g, m) in hourly.DICTIONARY.items()]


@r.get("/datasets/verify", tags=["datasets"], summary="Recheck every checksum in the supplied package")
def verify():
    t = time.time()
    return {**hourly.verify_package(), "seconds": round(time.time() - t, 2)}


@r.get("/datasets/{dataset_id}/export.csv", tags=["datasets"], response_class=Response)
def dataset_export(dataset_id: int, subset: Literal["complete", "matched", "strict"] = "complete"):
    with session() as s:
        v = get_or_404(s, DatasetVersion, dataset_id, "Dataset")
        d = workspace.load_dataset(s, v.id)
    d = {"complete": d, "matched": d[d.matched], "strict": d[hourly.strict(d)]}[subset]
    d.index.name = "hour_start_utc"
    return Response(d.to_csv(float_format="%.6f"), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="solartrust_{subset}_{v.sha256[:8]}.csv"'})


@r.post("/datasets/import-package", tags=["datasets"], status_code=201, summary="Import a copy of the verified four-source ZIP for a plant")
async def import_package(plant_id: int, file: UploadFile = File(...)):
    raw = await file.read(40 * 1024 * 1024 + 1)
    if len(raw) > 40 * 1024 * 1024:
        raise Problem(413, "file_too_large", "The ZIP is larger than 40 MB.")
    if hashlib.sha256(raw).hexdigest() != hourly.PACKAGE_SHA256:
        raise Problem(422, "unknown_package", "This is not the verified SolarTrust package: its checksum differs. For other plants, import a meter CSV instead.")
    with session() as s:
        p = get_or_404(s, Plant, plant_id, "Plant")
        if p.slug != "pvdaq-2107":
            raise Problem(409, "wrong_plant", "This package belongs to PVDAQ system 2107. Attaching it to another plant would mix two sites.")
        done = workspace.import_verified(s, plant_id)
        s.commit()
    return {"imported": done, "duplicate": not done}


PROVIDERS = {"pvdaq": ("PVDAQ meter", "Measured AC power, 15 minutes", "meter", "actual_ac_kw", None), "ground": ("PVDAQ ground sensors", "Measured irradiance (5 min), temperature and wind (15 min)", "poa", "ground_poa_wm2", None), "nasa": ("NASA POWER", "Satellite irradiance about 100 km, reanalysis weather about 50 km, hourly", "nasa", "nasa_ghi_wh_m2", None),
             "nsrdb": ("NSRDB (GOES v4.0.0)", "Satellite irradiance about 4 km, half-hourly", "nsrdb", "nsrdb_ghi_wm2", None), "open-meteo": ("Open-Meteo forecast", "Weather forecast, hourly", None, None, "https://open-meteo.com/en/docs"), "inverter": ("Authorized inverter", "Your own read-only endpoint", None, None, None)}


def _scope(name: str, plant_id: int, site: Site) -> dict:
    """What a provider test applies to. Credentials appear only as a one-way fingerprint."""
    url = {"open-meteo": forecasting.FORECAST_URL, "nasa": providers.POWER, "pvdaq": insight.URLS["meter"], "ground": insight.URLS["poa"], "nsrdb": insight.URLS.get("nsrdb"), "inverter": providers.config.inverter_url()}.get(name)
    tok = providers.config.inverter_token() if name == "inverter" else None
    x = {"provider": name, "plant_id": plant_id, "latitude": round(site.latitude, 4), "longitude": round(site.longitude, 4), "endpoint": url, "credentials": hashlib.sha256(tok.encode()).hexdigest()[:12] if tok else "none"}
    return x | {"key": f"{name[:10]}:{hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()[:16]}"}


@r.get("/integrations", tags=["integrations"])
def integrations(plant_id: int):
    site = _site(plant_id)[0]
    try:
        w = ws(plant_id)
    except Problem:
        w = None
    with session() as s:
        saved = {p.name: p.detail for p in s.scalars(select(ProviderStatus))}
    out = []
    for k, (n, kind, u, col, url) in PROVIDERS.items():
        x = {"id": k, "name": n, "data": kind, "url": url or insight.URLS.get(u), "authentication": "None" if k != "inverter" else "Bearer token kept on the server", "last_check": saved.get(_scope(k, plant_id, site)["key"])}
        if col and w is not None:
            v = w.f[col]
            ok = v.dropna()
            lit = w.f.elevation > 0
            x |= {"status": "archived", "status_label": "Archived and verified", "earliest": ok.index[0].isoformat(), "latest": ok.index[-1].isoformat(), "observations": int(len(ok)), "missing_pct": float(v.isna().mean() * 100), "missing_daylight_pct": float(v[lit].isna().mean() * 100), "resolution": kind.rsplit(", ", 1)[-1]}
        elif k == "inverter":
            i = providers.inverter_status()
            x |= {"status": i["state"], "status_label": i["label"], "detail": i["detail"]}
        else:
            c = saved.get(_scope(k, plant_id, site)["key"])
            x |= {"status": "unknown" if not c else "ok" if c["ok"] else "error", "status_label": "Not checked yet" if not c else "Working" if c["ok"] else "Failed at the last check for this plant"}
        out.append(x)
    return clean(out)


@r.post("/integrations/{name}/test", tags=["integrations"], summary="Contact a provider and check that real values came back, not just status 200")
def test_provider(name: str, plant_id: int):
    site, _, _ = _site(plant_id)
    t = time.time()
    try:
        if name == "open-meteo":
            d, _ = forecasting.fetch_weather(site.latitude, site.longitude, 2)
            msg = f"{len(d)} forecast hours with irradiance"
        elif name == "nasa":
            j, _ = providers.get_json(providers.POWER, {"parameters": "ALLSKY_SFC_SW_DWN", "community": "RE", "latitude": site.latitude, "longitude": site.longitude, "start": "20190615", "end": "20190615", "format": "JSON", "time-standard": "UTC"})
            v = j["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"]
            good = [x for x in v.values() if x > -900]
            if len(good) < 24:
                raise providers.ProviderError("no_data", "NASA answered without usable values.")
            msg = f"{len(good)} hours for 15 June 2019, highest {max(good):.1f} Wh/m²"
        elif name in ("pvdaq", "ground"):
            u = insight.URLS["meter" if name == "pvdaq" else "poa"]
            txt = providers.get_text(u, {"Range": "bytes=0-400"})
            if "measured_on" not in txt:
                raise providers.ProviderError("no_data", "The file no longer starts with the documented header.")
            msg = f"Original file is reachable; header: {txt.splitlines()[0]}"
        elif name == "nsrdb":
            raw = providers.get_text("https://nrel-pds-nsrdb.s3.amazonaws.com/GOES/aggregated/v4.0.0/nsrdb_2019.h5", {"Range": "bytes=0-7"}, binary=True)
            if raw[1:4] != b"HDF":
                raise providers.ProviderError("no_data", "The archive did not return an HDF5 file.")
            msg = "The public HDF5 archive is reachable"
        elif name == "inverter":
            providers.fetch_inverter()
            msg = "Readings received"
        else:
            raise Problem(404, "not_found", "Unknown provider.")
        out = {"ok": True, "message": msg}
    except providers.ProviderError as e:
        out = {"ok": False, "message": str(e), "code": e.code}
    sc = _scope(name, plant_id, site)
    out |= {"at": now(), "seconds": round(time.time() - t, 2), "scope": {k: v for k, v in sc.items() if k != "key"} | {"requested_period": {"nasa": "2019-06-15", "open-meteo": "next 2 days"}.get(name, "file header only")}}
    with session() as s:
        old = s.get(ProviderStatus, sc["key"])
        out["last_success"] = out["at"] if out["ok"] else (old.detail.get("last_success") if old else None)
        s.merge(ProviderStatus(name=sc["key"], detail=out))
        s.commit()
    return out


@r.get("/geospatial", tags=["geospatial"])
def geospatial(plant_id: int, start: str | None = None, end: str | None = None):
    site, spec, tz = _site(plant_id)
    out = {"plant": {"name": spec["name"], "latitude": site.latitude, "longitude": site.longitude, "timezone": tz}, "cells": []}
    if spec["name"].endswith("(PVDAQ 2107)"):
        out["cells"] = [{"source": "NSRDB", "latitude": 39.01, "longitude": -122.14, "size_deg": .04, "resolution": "about 4 km, 30 minutes", "distance_km": 1.6, "id": "gid 141369", "elevation_m": 101}, {"source": "NASA POWER irradiance (CERES SYN1deg)", "latitude": 38.5, "longitude": -122.5, "size_deg": 1.0, "resolution": "1 degree, about 87 by 111 km here, hourly", "id": "1 degree cell containing the plant", "distance_km": _km(site, 38.5, -122.5)},
                        {"source": "NASA POWER weather (MERRA-2)", "latitude": 39.0, "longitude": -121.875, "size_deg": .5, "width_deg": .625, "resolution": "0.5 by 0.625 degree, hourly", "id": "nearest MERRA-2 grid point", "distance_km": _km(site, 39.0, -121.875)}]
    try:
        w = ws(plant_id)
    except Problem as e:
        return {**out, "comparison": None, "reason": e.message}
    d = w.window(start, end)
    mo = d.index.tz_convert(w.tz).strftime("%Y-%m") if len(d) > 24 * 70 else d.index.tz_convert(w.tz).strftime("%Y-%m-%d")
    g = d.groupby(mo)
    full = lambda c: g[c].mean().where(g[c].count() >= .9 * g.size())
    out["comparison"] = {"labels": list(g.groups), "irradiance": {"NASA horizontal": (g.nasa_ghi_wh_m2.mean() * 24 / 1000).tolist(), "NSRDB horizontal": (g.nsrdb_ghi_wm2.mean() * 24 / 1000).tolist()}, "temperature": {"Ground": full("ground_temp_c").tolist(), "NASA (MERRA-2)": g.merra2_temp_c.mean().tolist(), "NSRDB": g.nsrdb_temp_c.mean().tolist()},
                         "wind": {"Ground": full("ground_wind_ms").tolist(), "NASA (2 m)": g.merra2_wind_2m_ms.mean().tolist(), "NSRDB": g.nsrdb_wind_ms.mean().tolist()}}
    return clean(out)


def _km(site, lat, lon):
    a, b, c, d = map(np.radians, (site.latitude, site.longitude, lat, lon))
    h = np.sin((c - a) / 2) ** 2 + np.cos(a) * np.cos(c) * np.sin((d - b) / 2) ** 2
    return round(float(6371 * 2 * np.arcsin(np.sqrt(h))), 1)


# ---------------------------------------------------------------- digital twin and simulator
class Mods(Strict):
    tilt: float | None = Field(None, ge=0, le=90)
    azimuth: float | None = Field(None, ge=0, lt=360)
    capacity_pct: float = Field(0, ge=-90, le=300)
    irradiance_pct: float = Field(0, ge=-100, le=50)
    temperature_c: float = Field(0, ge=-30, le=30)
    wind_pct: float = Field(0, ge=-100, le=300)
    soiling_pct: float = Field(0, ge=0, le=100)
    shading_pct: float = Field(0, ge=0, le=100)
    degradation_pct: float = Field(0, ge=0, le=100)
    module_power_pct: float = Field(0, ge=-50, le=100)
    inverter_efficiency: float | None = Field(None, ge=.5, le=1)
    ac_limit_kw: float | None = Field(None, gt=0)
    downtime_days: float = Field(0, ge=0, le=366)
    downtime_mode: Literal["spread", "block", "random"] = "spread"
    downtime_start: date | None = None
    downtime_seed: int = Field(1, ge=0, le=2 ** 31)


class Manual(Strict):
    ghi: float = Field(ge=0, le=1500)
    temp_c: float = Field(ge=-40, le=60)
    wind_ms: float = Field(ge=0, le=60)


class TwinIn(Strict):
    plant_id: int
    at: str
    source: Literal["ground", "nasa", "nsrdb", "manual"] = "nsrdb"
    changes: Mods = Field(default_factory=Mods)
    manual: Manual | None = None


@r.post("/digital-twin", tags=["digital-twin"], summary="Plant state at one hour and through that day, as it is and with changes")
def digital_twin(b: TwinIn):
    site, spec, tz = _site(b.plant_id)
    try:
        t = pd.Timestamp(b.at)
        t = (t.tz_localize(tz, ambiguous=True, nonexistent="shift_forward") if t.tz is None else t.tz_convert(tz)).floor("h")
    except ValueError as e:
        raise Problem(422, "bad_time", "Use a time such as 2019-06-15T12:00.") from e
    day = pd.date_range(t.normalize(), periods=24, freq="h").tz_convert("UTC")
    d, measured = None, None
    if b.source == "manual":
        if not b.manual:
            raise Problem(422, "manual_needed", "Enter irradiance, temperature and wind for manual input.")
    else:
        w = ws(b.plant_id)
        if t.tz_convert("UTC") not in w.f.index:
            raise Problem(404, "no_data", "That date is outside the record. Choose another date or use manual weather.")
        d = w.f
        measured = [None if pd.isna(v) else float(v) for v in d.actual_ac_kw.reindex(day)]
    man = b.manual.model_dump() if b.manual else None
    base = engineering.twin(site, day, d, b.source, engineering.NEUTRAL, man)
    new = engineering.twin(site, day, d, b.source, b.changes.model_dump(), man)
    i = day.get_loc(t.tz_convert("UTC"))
    tariff = copilot._tariff(b.plant_id, None)
    e0, e1 = float(np.nansum(base.ac_kw)), float(np.nansum(new.ac_kw))
    m = engineering.modified(site, b.changes.model_dump())
    return clean({"at": t.isoformat(), "timezone": tz, "source": b.source, "now": new.iloc[i].to_dict(), "baseline_now": base.iloc[i].to_dict(), "measured_now": measured[i] if measured else None,
                  "day": {"hours": [x.tz_convert(tz).strftime("%H:%M") for x in day], "baseline": base.ac_kw.tolist(), "changed": new.ac_kw.tolist(), "measured": measured, "poa": new.poa.tolist(), "elevation": new.elevation.tolist(), "sun_azimuth": new.sun_azimuth.tolist()},
                  "energy": {"baseline_kwh": e0, "changed_kwh": e1, "difference_kwh": e1 - e0, "value_difference": (e1 - e0) * tariff[0], "currency": tariff[1]}, "plant": {"tilt": m.tilt, "azimuth": m.azimuth, "dc_kwp": m.dc_kwp, "ac_limit_kw": m.ac_limit_kw, "module_efficiency_pct": 310 / 1.956 / 10 if spec["name"].endswith("(PVDAQ 2107)") else None},
                  "missing_input": bool(np.isnan(new.iloc[i].ac_kw)), "note": "Module rows are drawn schematically; surveyed positions are not published." + (" A changed angle rescales the ground sensor by the satellite-derived ratio, because a tilted reading cannot be re-tilted directly." if b.source == "ground" and (b.changes.tilt is not None or b.changes.azimuth is not None) else "")})


class SimIn(Strict):
    plant_id: int
    year: int = Field(2022, ge=2019, le=2022)
    source: Literal["nasa", "nsrdb"] = "nsrdb"
    changes: Mods = Field(default_factory=Mods)
    tariff: float = Field(0.1, ge=0, le=1000)


def _sim(b: SimIn):
    w = ws(b.plant_id)
    d = w.window(f"{b.year}-01-01", f"{b.year}-12-31")
    return clean(engineering.simulate(w.site, d, b.source, b.changes.model_dump(mode="json"), b.tariff, float(d.actual_ac_kw.sum()), w.tz))


@r.post("/scenarios/simulate", tags=["scenarios"], summary="One year on archived weather, baseline against changed plant")
def simulate(b: SimIn):
    return _sim(b)


class SaveIn(SimIn):
    name: str = Field(min_length=1, max_length=120)


@r.post("/scenarios/saved", tags=["scenarios"], status_code=201)
def save_scenario(b: SaveIn):
    res = _sim(b)
    with session() as s:
        x = SavedScenario(plant_id=b.plant_id, name=b.name, changes={**b.changes.model_dump(mode="json"), "year": b.year, "source": b.source, "tariff": b.tariff}, result=res)
        s.add(x)
        s.commit()
        return _scv(x)


def _scv(x):
    return {"id": x.id, "name": x.name, "changes": x.changes, "result": x.result, "created_at": x.created_at}


@r.get("/scenarios/saved", tags=["scenarios"])
def saved_scenarios(plant_id: int):
    with session() as s:
        return [_scv(x) for x in s.scalars(select(SavedScenario).where(SavedScenario.plant_id == plant_id).order_by(SavedScenario.id.desc()))]


@r.delete("/scenarios/saved/{sid}", tags=["scenarios"])
def delete_scenario(sid: int):
    with session() as s:
        s.delete(get_or_404(s, SavedScenario, sid, "Scenario"))
        s.commit()
    return {"deleted": sid}


class MCIn(SimIn):
    draws: int = Field(5000, ge=200, le=50000)
    seed: int = Field(1, ge=0, le=2 ** 31)
    opex: float = Field(9000, ge=0)
    irradiance_sd_pct: float = Field(4, ge=0, le=30)
    temperature_sd_c: float = Field(1, ge=0, le=10)
    degradation_mean_pct: float = Field(.5, ge=0, le=5)
    degradation_sd_pct: float = Field(.3, ge=0, le=3)
    efficiency_sd_pct: float = Field(1.5, ge=0, le=20)
    tariff_sd_pct: float = Field(5, ge=0, le=50)
    opex_sd_pct: float = Field(10, ge=0, le=100)
    downtime_mean_days: float = Field(3, ge=0, le=120)


@r.post("/scenarios/monte-carlo", tags=["scenarios"])
def monte_carlo(b: MCIn):
    x = _sim(b)
    return clean(engineering.monte_carlo(x["modified"]["energy_kwh"], b.tariff, b.opex, {k: getattr(b, k) for k in engineering.MC}, 1, b.draws, b.seed))


# ---------------------------------------------------------------- forecasting
@r.post("/forecasting", tags=["forecasting"], status_code=201, summary="Fetch a weather forecast now and turn it into a generation forecast")
def forecast(plant_id: int, days: int = Query(7, ge=1, le=7), model: Literal["hybrid", "physics"] = "hybrid"):
    site, _, tz = _site(plant_id)
    try:
        trained = ws(plant_id)
    except Problem:
        trained = None
    w = trained if model == "hybrid" else None
    try:
        wx, name = forecasting.fetch_weather(site.latitude, site.longitude, days)
    except providers.ProviderError as e:
        with session() as s:
            old = s.scalar(select(ForecastRecord).where(ForecastRecord.plant_id == plant_id).order_by(ForecastRecord.id.desc()))
            if old is None:
                raise Problem(503, "forecast_unavailable", f"{e} No earlier forecast is stored.") from e
            return {**_fv(old), "stale": True, "error": str(e)}
    p = forecasting.forward(site, tz, wx, w.models["nsrdb"] if w else None, w.bands["nsrdb"] if w else None)
    loc = p.index.tz_convert(tz)
    g = p.groupby(loc.strftime("%Y-%m-%d"))
    note = "Forecast weather goes through the NSRDB pipeline. The learned correction was trained on satellite observations, not on forecasts, so real errors will be larger than the ranges shown." if w else "Physics only, as you chose. A trained model is active for this plant but was not used." if trained else "Physics only: this plant has no trained model."
    top, why = [], {"status": "not_applicable", "reason": "A physics-only forecast has no learned part to explain."}
    if w:
        f = p.attrs["frame"]
        top, why = explain.drivers(w, "nsrdb", f[f.lit])
    data = clean({"time": [int(x) * 1000 for x in p.index.as_unit("s").asi8], "forecast_kw": p.forecast_kw.tolist(), "physics_kw": p.physics_kw.tolist(), "lo": p["lo0.9"].tolist() if w else None, "hi": p["hi0.9"].tolist() if w else None, "ghi": p.ghi.tolist(), "temp_c": p.temp_c.tolist(), "wind_ms": p.wind_ms.tolist(),
                  "daily": [{"day": k, "kwh": float(x.forecast_kw.sum()), "peak_kw": float(x.forecast_kw.max()), "peak_at": x.forecast_kw.idxmax().tz_convert(tz).strftime("%H:%M"), "hours": len(x)} for k, x in g if len(x) >= 20], "timezone": tz, "note": note, "drivers": top, "explanation": why, "model": "hybrid" if w else "physics", "model_requested": model, "trained_model_available": trained is not None, "model_name": w.records["nsrdb"]["name"] if w else "Physics only", "model_version": w.records["nsrdb"]["version"] if w else None})
    with session() as s:
        x = ForecastRecord(plant_id=plant_id, model_id=w.records["nsrdb"]["id"] if w else None, weather_source=name, data=data)
        s.add(x)
        s.commit()
        return {**_fv(x), "stale": False, "error": None}


def _fv(x):
    return {"id": x.id, "issued_at": x.issued_at, "weather_source": x.weather_source, "model_id": x.model_id, **x.data}


@r.get("/forecasting", tags=["forecasting"], summary="Stored forecasts, newest first")
def forecasts(plant_id: int, limit: int = Query(10, ge=1, le=50)):
    with session() as s:
        return [_fv(x) for x in s.scalars(select(ForecastRecord).where(ForecastRecord.plant_id == plant_id).order_by(ForecastRecord.id.desc()).limit(limit))]


@r.get("/predictions", tags=["predictions"], summary="Hourly estimates with ranges")
def predictions(plant_id: int, start: str, end: str, source: Src = "nsrdb", level: Literal["0.8", "0.9", "0.95"] = "0.9"):
    d = ws(plant_id).window(start, end)
    x = d[["actual_ac_kw", f"physics_{source}", f"pred_{source}", f"lo{level}_{source}", f"hi{level}_{source}"]].iloc[:9000]
    x.columns = ["measured_kw", "physics_kw", "hybrid_kw", "low_kw", "high_kw"]
    return clean({"source": source, "level": level, "items": [{"hour_start_utc": i.isoformat(), **v} for i, v in zip(x.index, x.to_dict("records"))]})


# ---------------------------------------------------------------- anomalies
@r.get("/anomalies", tags=["anomalies"])
def anomalies(plant_id: int, severity: str | None = None, status: str | None = None, start: str | None = None, end: str | None = None, sort: Literal["energy", "time"] = "energy", offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=200)):
    with session() as s:
        q = select(Incident).where(Incident.plant_id == plant_id, ~Incident.simulated)
        if severity:
            q = q.where(Incident.severity == severity)
        if status:
            q = q.where(Incident.status == status)
        rows = [incidents.view(i) for i in s.scalars(q)]
    if start or end:   # the caller's dates are plant dates, incidents are stored in UTC
        with session() as s:
            tz = service.plant_spec(s, get_or_404(s, Plant, plant_id, "Plant"))["timezone"]
        day = lambda t: pd.Timestamp(t).tz_convert(tz).strftime("%Y-%m-%d")
        rows = [x for x in rows if (not start or day(x["end"]) >= start) and (not end or day(x["start"]) <= end)]
    rows.sort(key=(lambda x: -x["gap_kwh"]) if sort == "energy" else (lambda x: x["start"]))
    lab_ = [x for x in rows if x["status"] in ("confirmed_fault", "false_alarm")]
    return {**page(rows, offset, limit), "statuses": incidents.STATUSES, "counts": {k: sum(x["severity"] == k for x in rows) for k in ("high", "medium", "low")}, "reviewed": len(lab_), "false_alarms": sum(x["status"] == "false_alarm" for x in lab_)}


class ActIn(Strict):
    status: str | None = None
    note: str = Field("", max_length=1000)


@r.post("/anomalies/{iid}/actions", tags=["anomalies"], summary="Acknowledge, investigate, confirm, dismiss or annotate an incident")
def act(iid: int, b: ActIn):
    with session() as s:
        i = get_or_404(s, Incident, iid, "Incident")
        incidents.act(i, b.status, b.note, "local user")
        if b.status == "maintenance_requested" and not s.scalar(select(MaintenanceTask).where(MaintenanceTask.incident_id == iid)):
            d = i.detail
            s.add(MaintenanceTask(plant_id=i.plant_id, incident_id=iid, title=f"Inspect {d['kind']} of {d['start'][:10]}", fields={"hours": 4.0, "cost": 0.0, "recovery_kwh_per_day": 0.0, "priority": i.severity, "assignee": "", "downtime_fraction": 0.0, "notes": d["hypotheses"][0]["check"]}, history=[{"at": now(), "note": f"Created from incident {iid}. Enter cost and expected recovery before planning."}]))
        s.commit()
        return incidents.view(i)


@r.get("/anomalies/investigation", tags=["anomalies"], summary="Zero output under strong sun, and readings above the nominal inverter rating")
def investigation(plant_id: int):
    return incidents.investigate(ws(plant_id))


class InjectIn(Strict):
    plant_id: int
    start: date
    end: date
    kind: Literal["reduction", "shutdown", "intermittent", "meter_bias", "gradual", "sensor_disconnection", "missing"]
    percent: float = Field(30, ge=0, le=100)
    from_hour: int = Field(10, ge=0, le=23)
    to_hour: int = Field(16, ge=1, le=24)
    seed: int = 1


@r.post("/anomalies/inject", tags=["anomalies"], summary="Controlled fault on an isolated copy")
def inject(b: InjectIn):
    if b.from_hour >= b.to_hour or b.start > b.end or (b.end - b.start).days > 62:
        raise Problem(422, "bad_window", "Choose an end after the start, up to 62 days.")
    return incidents.inject(ws(b.plant_id), str(b.start), str(b.end), b.kind, b.percent, b.from_hour, b.to_hour, b.seed)


# ---------------------------------------------------------------- explainability
@r.get("/explainability/overview", tags=["explainability"])
def shap_overview(plant_id: int, source: Src = "nsrdb"):
    w = ws(plant_id)
    if ("shap", source) not in w.memo:
        w.memo["shap", source] = clean(explain.overview(w, source))
    return w.memo["shap", source]


def _at(w, at):
    try:
        t = pd.Timestamp(at)
        return (t.tz_localize(w.tz, ambiguous=True, nonexistent="shift_forward") if t.tz is None else t).tz_convert("UTC").floor("h")
    except ValueError as e:
        raise Problem(422, "bad_time", "Use a time such as 2019-06-15T12:00.") from e


@r.get("/explainability/hour", tags=["explainability"])
def shap_hour(plant_id: int, at: str, source: Src = "nsrdb"):
    w = ws(plant_id)
    return clean(explain.local(w, source, _at(w, at)))


@r.get("/explainability/dependence", tags=["explainability"])
def shap_dependence(plant_id: int, feature: str, source: Src = "nsrdb"):
    return clean(explain.dependence(ws(plant_id), source, feature))


class CfIn(Strict):
    plant_id: int
    at: str
    source: Src = "nsrdb"
    irradiance_pct: float = Field(0, ge=-100, le=100)
    temperature_c: float = Field(0, ge=-30, le=30)
    wind_pct: float = Field(0, ge=-100, le=300)


@r.post("/explainability/counterfactual", tags=["explainability"])
def shap_cf(b: CfIn):
    w = ws(b.plant_id)
    t = _at(w, b.at)
    if t not in w.f.index:
        raise Problem(404, "no_data", "That hour is outside the record.")
    return clean(explain.counterfactual(w, b.source, t, b.irradiance_pct, b.temperature_c, b.wind_pct))


# ---------------------------------------------------------------- finance
class FinIn(Strict):
    currency: Literal["USD", "INR", "EUR"] = "USD"
    tariff: float = Field(.1, ge=0, le=1000)
    export_tariff: float = Field(.05, ge=0, le=1000)
    self_consumption_pct: float = Field(100, ge=0, le=100)
    installation_cost: float = Field(900000, ge=0)
    annual_maintenance: float = Field(9000, ge=0)
    loan_share_pct: float = Field(0, ge=0, le=100)
    loan_rate_pct: float = Field(7, ge=0, le=50)
    loan_years: int = Field(10, ge=1, le=40)
    discount_rate_pct: float = Field(6, ge=0, le=50)
    inflation_pct: float = Field(2, ge=-5, le=30)
    years: int = Field(25, ge=1, le=50)
    degradation_pct: float = Field(.5, ge=0, le=10)


def _fin(plant_id, start, end):
    w = ws(plant_id)
    d = insight.dashboard(w, start, end)
    with session() as s:
        c = s.scalar(select(FinancialConfig).where(FinancialConfig.plant_id == plant_id).order_by(FinancialConfig.id.desc()))
    cfg = {**engineering.FIN, **(c.values if c else {})}
    days = len(d["daily"]["day"])
    year = insight.representative_year(w, d["estimates"])
    out = engineering.finance_full(cfg, year["kwh"] or 0.0)
    if year["kwh"] is None:
        out |= dict.fromkeys(("npv", "irr_pct", "simple_payback_years", "discounted_payback_years", "lcoe_per_kwh", "roi_pct"))
    out["annual_basis"] = year
    val = out["energy_value_per_kwh"]
    out["exposure"] = {f"{k}_{s}": engineering.exposure(d["estimates"][f"{k}_{s}"]["expected_kwh"], d["estimates"][f"{k}_{s}"]["measured_kwh"], val) | {q: d["estimates"][f"{k}_{s}"][q] for q in ("hours", "interval_shortfall_kwh", "missing_meter_hours", "missing_estimate_hours", "coverage_pct")}
                       | {"exposure_range": None if not d["estimates"][f"{k}_{s}"]["gap_range_kwh"] else [max(0.0, g) * val for g in d["estimates"][f"{k}_{s}"]["gap_range_kwh"]]} for k in ("physics", "hybrid") for s in SOURCES}
    q = d["daily"]                                             # paired columns: a missing meter reading removes its expectation too
    mo = pd.DataFrame({"m": q["nsrdb_paired_measured_kwh"], "e": q["nsrdb_paired_expected_kwh"], "h": q["nsrdb_paired_hours"], "x": q["missing_meter_daylight_hours"]}, index=[x[:7] for x in q["day"]], dtype=float).groupby(level=0).sum()
    out["monthly_exposure"] = [{"month": k, "expected_kwh": float(v.e), "measured_kwh": float(v.m), "net_gap_kwh": float(v.e - v.m), "exposure": max(0.0, float(v.e - v.m)) * val, "hours": int(v.h), "missing_meter_hours": int(v.x)} for k, v in mo.iterrows()]
    out |= {"saved": c is not None, "period": {"start": d["start"], "end": d["end"], "days": days, "measured_kwh": d["measured_kwh"], "generation_value": d["measured_kwh"] * val}, "defaults": engineering.FIN,
            "note": "Values not saved by you are assumptions." if not c else "Uses your saved values."}
    return clean(out)


@r.get("/financial", tags=["financial"])
def financial(plant_id: int, start: str = "2022-01-01", end: str = "2022-12-31"):
    return _fin(plant_id, start, end)


@r.put("/financial", tags=["financial"])
def save_financial(plant_id: int, b: FinIn, start: str = "2022-01-01", end: str = "2022-12-31"):
    with session() as s:
        get_or_404(s, Plant, plant_id, "Plant")
        s.add(FinancialConfig(plant_id=plant_id, values=b.model_dump()))
        s.commit()
    return _fin(plant_id, start, end)


@r.post("/financial/sensor-cost", tags=["financial"], summary="Life-cycle cost: ground sensors against satellite only, from your own quotes")
def sensor_cost(b: dict[str, float]):
    e = copilot.load_result("e05_substitution")
    x = e["result"]["results"]["nsrdb"]["unseen"]["extra_error"]["difference"] if e else None
    if any(not np.isfinite(v) or v < 0 for v in b.values()):
        raise Problem(422, "invalid_input", "Prices must be zero or more.")
    return clean(engineering.sensor_cost(b, x))


# ---------------------------------------------------------------- degradation
@r.get("/degradation", tags=["degradation"])
def degradation(plant_id: int, source: Src = "nsrdb", start: str = "2019-01-01", end: str = "2023-10-31", threshold_pct: float = Query(80, ge=30, le=99)):
    w = ws(plant_id)
    x = studies.daily_index(w.c, source)
    x = x[(x.index >= start) & (x.index <= end)]
    if len(x) < 400 or (x.index[-1] - x.index[0]).days < 730:
        raise Problem(409, "too_short", "Choose at least two years. Shorter periods cannot separate ageing from the seasons.")
    key = ("deg", source, start, end)
    if key not in w.memo:
        t = studies.trend(x)
        from statsmodels.tsa.seasonal import STL
        m = x.resample("MS").median().interpolate(limit_direction="both")
        st = STL(m, period=12, robust=True).fit()
        t["decomposition"] = {"month": [k.strftime("%Y-%m") for k in m.index], "observed": m.tolist(), "trend": st.trend.tolist(), "seasonal": st.seasonal.tolist(), "residual": st.resid.tolist()}
        t["yearly"] = {str(k): float(v) for k, v in x.groupby(x.index.year).median().items()}
        t["days_per_month"] = x.resample("MS").count().tolist()
        w.memo[key] = t
    t = w.memo[key]
    mon = [{"index": v} for v in t["decomposition"]["observed"]]
    return clean({**t, "source": source, "outlook": engineering.degradation_outlook(mon, t["year_on_year_pct"], t["year_on_year_ci"], threshold_pct), "threshold_pct": threshold_pct, "note": "Measured energy divided by the physics estimate, on bright hours away from the AC limit. Soiling, cleaning and sensor changes also move it."})


# ---------------------------------------------------------------- maintenance
class TaskIn(Strict):
    title: str = Field(min_length=2, max_length=160)
    hours: float = Field(4, gt=0, le=200)
    cost: float = Field(0, ge=0)
    recovery_kwh_per_day: float = Field(0, ge=0)
    downtime_fraction: float = Field(0, ge=0, le=1)
    priority: Literal["high", "medium", "low"] = "medium"
    assignee: str = Field("", max_length=80)
    notes: str = Field("", max_length=1000)
    scheduled_for: date | None = None
    status: Literal["open", "scheduled", "done", "cancelled"] = "open"


def _tv(t):
    return {"id": t.id, "title": t.title, "status": t.status, "incident_id": t.incident_id, "scheduled_for": t.scheduled_for, "history": t.history, "created_at": t.created_at, **t.fields}


@r.get("/maintenance/tasks", tags=["maintenance"])
def tasks(plant_id: int):
    with session() as s:
        return [_tv(t) for t in s.scalars(select(MaintenanceTask).where(MaintenanceTask.plant_id == plant_id).order_by(MaintenanceTask.id.desc()))]


@r.post("/maintenance/tasks", tags=["maintenance"], status_code=201)
def add_task(plant_id: int, b: TaskIn):
    with session() as s:
        get_or_404(s, Plant, plant_id, "Plant")
        f = b.model_dump(exclude={"title", "scheduled_for", "status"})
        t = MaintenanceTask(plant_id=plant_id, title=b.title, fields=f, status="scheduled" if b.scheduled_for else b.status, scheduled_for=str(b.scheduled_for) if b.scheduled_for else None, history=[{"at": now(), "note": "Created"}])
        s.add(t)
        s.commit()
        return _tv(t)


@r.put("/maintenance/tasks/{tid}", tags=["maintenance"])
def edit_task(tid: int, b: TaskIn):
    with session() as s:
        t = get_or_404(s, MaintenanceTask, tid, "Task")
        old = _tv(t)
        t.title, t.fields = b.title, b.model_dump(exclude={"title", "scheduled_for", "status"})
        t.scheduled_for = str(b.scheduled_for) if b.scheduled_for else None
        t.status = "scheduled" if b.scheduled_for and b.status == "open" else b.status
        new = _tv(t)
        ch = [k for k in new if k not in ("history",) and new[k] != old.get(k)]
        t.history = [*t.history, {"at": now(), "note": "Changed " + ", ".join(ch) if ch else "Saved without changes"}]
        s.commit()
        return _tv(t)


class PlanIn(Strict):
    plant_id: int
    start: date
    days: int = Field(14, ge=1, le=60)
    budget: float = Field(5000, ge=0)
    technicians: int = Field(1, ge=1, le=20)
    hours_per_day: float = Field(8, gt=0, le=24)
    low_sun_only_pct: float = Field(100, ge=10, le=100)
    horizon_days: int = Field(180, ge=30, le=730)


@r.post("/maintenance/optimize", tags=["maintenance"])
def optimise(b: PlanIn):
    w = ws(b.plant_id)
    with session() as s:
        ts = [_tv(t) for t in s.scalars(select(MaintenanceTask).where(MaintenanceTask.plant_id == b.plant_id, MaintenanceTask.status.in_(["open", "scheduled"])).order_by(MaintenanceTask.id))]
    t, cur, own = copilot._tariff(b.plant_id, w)
    dd = engineering.day_plan_inputs(w, str(b.start), b.days, b.low_sun_only_pct)
    return clean({**engineering.plan(ts, dd, b.budget, b.hours_per_day, b.technicians, t, b.horizon_days), "days": dd, "tariff": t, "currency": cur, "tariff_assumed": not own, "note": "Expected generation for each day is the average of the same calendar day in the archived record, not a weather forecast. Benefits rest on the recovery values you entered."})


@r.post("/maintenance/apply-plan", tags=["maintenance"], summary="Write a calculated schedule to the tasks")
def apply_plan(items: list[dict]):
    with session() as s:
        for x in items[:200]:
            t = get_or_404(s, MaintenanceTask, int(x["task_id"]), "Task")
            t.scheduled_for, t.status = str(date.fromisoformat(x["day"])), "scheduled"
            t.history = [*t.history, {"at": now(), "note": f"Scheduled for {x['day']} by the optimizer"}]
        s.commit()
    return {"scheduled": len(items)}


# ---------------------------------------------------------------- research laboratory and models
@r.get("/research/results", tags=["research"], summary="Published experiment results stored with the project")
def results():
    out = {}
    for n in studies.ALL:
        x = copilot.load_result(n)
        out[n] = None if x is None else {**x, "provenance": provenance.assess(x)}
    return out


@r.get("/research/experiments", tags=["research"], summary="Every experiment, grouped, with title and status")
def experiment_index():
    out = []
    for g, names in tables.GROUPS.items():
        for n in names:
            x = copilot.load_result(n)
            m = (x or {}).get("manifest") or {}
            out.append({"name": n, "id": m.get("experiment_id") or n.split("_")[0].upper(), "title": tables.TITLES[n], "group": g, "seconds": (x or {}).get("seconds"), "run_at": m.get("created_at_utc"), "blocked": ((x or {}).get("result") or {}).get("missing"), **provenance.assess(x)})
    return out


@r.get("/research/experiments/{name}", tags=["research"], summary="One stored experiment as tables, with its record of origin")
def experiment(name: str):
    x = copilot.load_result(name) if name in tables.ALL else None
    if not x:
        raise Problem(404, "not_found", "This experiment has no stored result. Run scripts/run_research_experiments.py.")
    return {"name": name, "title": tables.TITLES[name], "about": (tables.ALL[name].__doc__ or "").strip().split("\n")[0], "tables": tables.tables(name, x["result"]), "manifest": x.get("manifest"), "reproduction": x.get("reproduction"), "provenance": provenance.assess(x), "has_history": (case_dir() / "research/history/protocol-v1" / f"{name}.json").exists()}


@r.get("/research/provenance", tags=["research"], summary="Where every stored result came from, and whether it is still current")
def result_provenance():
    rows = []
    for n in tables.ALL:
        x = copilot.load_result(n)
        rows.append({"experiment": n, **provenance.assess(x), "manifest": (x or {}).get("manifest")})
    old = sorted(p.stem for p in (case_dir() / "research/history/protocol-v1").glob("*.json"))
    return {"experiments": rows, "statuses": provenance.STATUS, "historical": {"protocol": "1", "results": old}, "current": {"source_code_hash": provenance.source_hash(), **provenance.data_hashes(), **provenance.environment()}}


@r.get("/research/history/{name}", tags=["research"], summary="A result of protocol 1, kept for comparison")
def old_result(name: str):
    p = case_dir() / "research/history/protocol-v1" / f"{name}.json"
    if name not in {q.stem for q in p.parent.glob("*.json")}:
        raise Problem(404, "not_found", "No such historical result.")
    x = json.loads(p.read_text(encoding="utf-8"))
    return {**x, "provenance": provenance.assess(x)}


@r.get("/research/results/{name}.csv", tags=["research"], response_class=Response)
def result_csv(name: str):
    x = copilot.load_result(name) if name in tables.ALL else None
    if not x:
        raise Problem(404, "not_found", "No such result.")
    b = io.StringIO()
    csv.writer(b, lineterminator="\r\n").writerows([[safe_cell(c) for c in q] for q in tables.flat(name, x["result"])])
    return Response(b.getvalue().encode("utf-8-sig"), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@r.get("/research/protocol", tags=["research"])
def protocol():
    return studies.protocol()


class StudyIn(Strict):
    plant_id: int
    name: str = Field(min_length=2, max_length=120)
    description: str = Field("", max_length=1000)
    task: str
    sources: list[Src] = Field(default_factory=lambda: ["ground", "nasa", "nsrdb"], min_length=1)
    models: list[str] = Field(default_factory=lambda: ["physics", "xgboost", "hybrid_xgboost"], min_length=1, max_length=18)
    drop: list[Literal["irradiance", "temperature", "wind", "geometry", "season", "clock", "physics"]] = []
    params: dict[str, dict[str, float | int | str]] = {}
    seeds: list[int] = Field(default_factory=lambda: [zoo.SEED], min_length=1, max_length=10)
    split: dict[str, tuple[str, str]] = {}
    strict_quality: bool = False
    tuning: dict[str, float | str] = {}


def _params(p: dict) -> dict:
    out = {}
    for m, v in p.items():
        if m not in zoo.DEFAULTS:
            raise Problem(422, "bad_params", f"{m} has no settings.")
        bad = set(v) - set(zoo.DEFAULTS[m])
        if bad:
            raise Problem(422, "bad_params", f"Unknown settings for {m}: {', '.join(sorted(bad))}")
        for k, x in v.items():
            if isinstance(x, (int, float)) and not (0 <= x <= 5000):
                raise Problem(422, "bad_params", f"{k} must be between 0 and 5000.")
        out[m] = {k: int(x) if isinstance(zoo.DEFAULTS[m][k], int) and not isinstance(x, str) else x for k, x in v.items()}
    return out


@r.post("/research/studies", tags=["research"], status_code=202, summary="Freeze a recipe and run it in the background")
def create_study(b: StudyIn):
    d = b.model_dump()
    d["params"] = _params(b.params)
    sid = lab.submit(b.plant_id, b.name, b.description, d)
    with session() as s:
        return lab.view(s, s.get(Study, sid))


@r.get("/research/studies", tags=["research"])
def list_studies(plant_id: int):
    with session() as s:
        return [lab.view(s, x, False) for x in s.scalars(select(Study).where(Study.plant_id == plant_id).order_by(Study.created_at.desc()))]


@r.get("/research/studies/{sid}", tags=["research"])
def get_study(sid: str):
    with session() as s:
        return lab.view(s, get_or_404(s, Study, sid, "Experiment"))


@r.post("/research/studies/{sid}/duplicate", tags=["research"], status_code=202, summary="Run the same design again on the current data and program version")
def dup_study(sid: str):
    with session() as s:
        x = get_or_404(s, Study, sid, "Experiment")
        rec, name, desc, pid = x.recipe, x.name, x.description, x.plant_id
    n = lab.submit(pid, f"{name[:112]} (copy)", desc, {k: rec[k] for k in ("task", "sources", "models", "strict_quality", "drop", "params", "seeds", "tuning", "split")})
    with session() as s:
        return lab.view(s, s.get(Study, n))


@r.delete("/research/studies/{sid}", tags=["research"])
def del_study(sid: str):
    with session() as s:
        x = get_or_404(s, Study, sid, "Experiment")
        j = s.get(Job, x.job_id) if x.job_id else None
        if j and j.status in ("queued", "running"):
            raise Problem(409, "running", "Stop the experiment before deleting it.")
        s.delete(x)
        s.commit()
    return {"deleted": sid}


@r.get("/research/studies/{sid}/export.{fmt}", tags=["research"], response_class=Response)
def export_study(sid: str, fmt: Literal["csv", "json", "tex"]):
    with session() as s:
        x = get_or_404(s, Study, sid, "Experiment")
        if fmt != "json" and not x.result:
            raise Problem(409, "not_ready", "This experiment has no result yet.")
        body = {"csv": lambda: lab.to_csv(lab.flat(x.result)), "tex": lambda: lab.to_latex(x), "json": lambda: json.dumps({"id": x.id, "name": x.name, "recipe_sha256": x.recipe_sha256, "recipe": x.recipe, "result": x.result}, indent=1)}[fmt]()
    return Response(body, media_type={"csv": "text/csv", "tex": "application/x-tex", "json": "application/json"}[fmt], headers={"Content-Disposition": f'attachment; filename="solartrust_study_{sid}.{fmt}"'})


@r.get("/models", tags=["models"])
def models(plant_id: int):
    with session() as s:
        return [workspace.model_view(m) for m in s.scalars(select(RegisteredModel).where(RegisteredModel.plant_id == plant_id).order_by(RegisteredModel.source, RegisteredModel.version.desc()))]


class RecordsIn(Strict):
    records: str = Field(max_length=2_000_000, description="CSV text with equipment_id, start, end, failed")


@r.post("/research/lifetime", tags=["research"], summary="Kaplan-Meier, Weibull and Cox from your own equipment records")
def lifetime(b: RecordsIn):
    try:
        return clean(multisite.survival(pd.read_csv(io.StringIO(b.records))))
    except evalstats.InsufficientData as e:
        return e.as_dict()
    except (ValueError, KeyError, pd.errors.ParserError) as e:
        raise Problem(422, "bad_records", str(e)[:300]) from e


@r.get("/research/maintenance-effect", tags=["research"], summary="Weather-corrected output before and after a dated maintenance event")
def maintenance_effect(plant_id: int, event: date, days: int = Query(60, ge=20, le=365), source: Src = "nsrdb"):
    w = ws(plant_id)
    x = studies.daily_index(w.c, source)
    try:
        out = multisite.interrupted_series(x, str(event), days)
    except evalstats.InsufficientData as e:
        return e.as_dict()
    k = x[(x.index >= pd.Timestamp(event) - pd.Timedelta(days=days)) & (x.index <= pd.Timestamp(event) + pd.Timedelta(days=days))]
    return clean({**out, "status": "ok", "event": str(event), "series": {"day": [str(d.date()) for d in k.index], "index": k.tolist()},
                  "limitations": ["This is a before-and-after comparison without a control plant. Weather, other work or sensor changes in the same weeks can cause the same step.", "Enter the date of a documented event. A date chosen because the output looked different on it will look like an effect."]})


@r.get("/forecasting/realized", tags=["forecasting"], summary="Issued forecasts compared with readings that arrived later")
def realized(plant_id: int):
    w = ws(plant_id)
    y, rows = w.f.actual_ac_kw.dropna(), []
    with session() as s:
        for x in s.scalars(select(ForecastRecord).where(ForecastRecord.plant_id == plant_id).order_by(ForecastRecord.id.desc()).limit(50)):
            p = pd.Series(x.data["forecast_kw"], pd.to_datetime(x.data["time"], unit="ms", utc=True), dtype=float)
            j = pd.concat([p, y], axis=1, join="inner").dropna()
            j = j[j.index >= pd.Timestamp(x.issued_at)]
            if len(j):
                rows.append({"id": x.id, "issued_at": x.issued_at, "model": x.data.get("model_name"), "hours": len(j), "mae_kw": float((j.iloc[:, 0] - j.iloc[:, 1]).abs().mean())})
    return clean({"status": "ok" if rows else "BLOCKED_BY_DATA", "rows": rows, "reason": None if rows else "No meter reading later than an issued forecast exists yet. The California record ends in October 2023. Connect a live meter, or import readings that cover issued forecasts, and the scores appear here."})


class TrainIn(Strict):
    plant_id: int
    source: Src
    model: str
    params: dict[str, float | int | str] = {}
    seed: int = zoo.SEED
    activate: bool = False


@r.post("/models/train", tags=["models"], status_code=202)
def train(b: TrainIn):
    if b.model not in zoo.NAMES or b.model == "physics" or not zoo.available(b.model):
        raise Problem(422, "bad_model", "Choose a model that can be trained on this installation.")
    p = _params({b.model: b.params})[b.model] if b.params else None
    return {"job_id": lab.submit_training(b.plant_id, b.model, b.source, p, b.seed, b.activate)}


@r.post("/models/{mid}/activate", tags=["models"], summary="Use this version. Activating an older version is a rollback")
def activate(mid: int):
    with session() as s:
        m = get_or_404(s, RegisteredModel, mid, "Model")
        workspace.load_artifact(m)                      # refuses missing, altered or incompatible files
        workspace.set_active(s, m)
        s.commit()
        return workspace.model_view(m)


# ---------------------------------------------------------------- copilot
class AskIn(Strict):
    plant_id: int
    question: str = Field(min_length=2, max_length=500)
    conversation_id: str | None = None
    start: str | None = None
    end: str | None = None
    at: str | None = None
    use_language_model: bool = False


@r.post("/copilot/ask", tags=["copilot"])
def ask(b: AskIn):
    a = clean(copilot.respond(ws(b.plant_id), b.question, {"start": b.start, "end": b.end, "at": b.at}, b.use_language_model))
    with session() as s:
        c = s.get(Conversation, b.conversation_id) if b.conversation_id else None
        if c is None:
            c = Conversation(plant_id=b.plant_id, title=b.question[:120], messages=[])
            s.add(c)
        c.messages = [*(c.messages or []), {"role": "user", "text": b.question, "at": now()}, {"role": "assistant", "at": now(), **a}]
        s.commit()
        return {"conversation_id": c.id, **a}


@r.get("/copilot/conversations", tags=["copilot"])
def conversations(plant_id: int):
    with session() as s:
        return [{"id": c.id, "title": c.title, "created_at": c.created_at, "messages": c.messages} for c in s.scalars(select(Conversation).where(Conversation.plant_id == plant_id).order_by(Conversation.created_at.desc()).limit(30))]


@r.delete("/copilot/conversations/{cid}", tags=["copilot"])
def del_conversation(cid: str):
    with session() as s:
        s.delete(get_or_404(s, Conversation, cid, "Conversation"))
        s.commit()
    return {"deleted": cid}


@r.get("/copilot/examples", tags=["copilot"])
def copilot_examples():
    return {"questions": copilot.EXAMPLES, "assistant": copilot.ollama()}


# ---------------------------------------------------------------- reports
class ReportIn(Strict):
    plant_id: int
    kind: str
    title: str = Field("", max_length=200)
    start: date | None = None
    end: date | None = None
    params: dict[str, str | int] = {}
    sections: list[str] | None = None


def _rv(x, full=True):
    out = {"id": x.id, "kind": x.kind, "kind_label": reporting.KINDS[x.kind], "title": x.title, "params": x.params, "simulated": x.simulated, "created_at": x.created_at}
    return {**out, "content": x.content} if full else out


@r.get("/reports/kinds", tags=["reports"])
def report_kinds():
    return reporting.KINDS


def _make_report(b: ReportIn) -> dict:
    a, e = (str(x) if x else None for x in (b.start, b.end))
    if a and e and a > e:
        raise Problem(422, "bad_window", "The end date must not be before the start date.")
    c, sim = reporting.build(b.plant_id, b.kind, a, e, b.params)
    if b.sections:
        c["sections"] = [x for x in c["sections"] if x["title"] in b.sections] or c["sections"]
    with session() as s:
        x = ReportRecord(plant_id=b.plant_id, kind=b.kind, title=b.title.strip() or reporting.KINDS.get(b.kind, b.kind), params={"start": a, "end": e, **b.params}, content=c, simulated=sim)
        s.add(x)
        s.commit()
        return _rv(x)


@r.post("/reports", tags=["reports"], status_code=201)
def create_report(b: ReportIn):
    return _make_report(b)


@r.get("/reports", tags=["reports"])
def reports_(plant_id: int):
    with session() as s:
        return [_rv(x, False) for x in s.scalars(select(ReportRecord).where(ReportRecord.plant_id == plant_id).order_by(ReportRecord.created_at.desc()))]


@r.get("/reports/{rid}", tags=["reports"])
def report(rid: str):
    with session() as s:
        return _rv(get_or_404(s, ReportRecord, rid, "Report"))


@r.post("/reports/{rid}/regenerate", tags=["reports"], status_code=201, summary="Calculate the same report again as a new record")
def regenerate(rid: str):
    with session() as s:
        x = get_or_404(s, ReportRecord, rid, "Report")
        p = dict(x.params)
        b = ReportIn(plant_id=x.plant_id, kind=x.kind, title=x.title, start=p.pop("start"), end=p.pop("end"), params=p)
    return _make_report(b)


@r.get("/reports/{rid}/download.{fmt}", tags=["reports"], response_class=Response)
def report_file(rid: str, fmt: Literal["pdf", "csv", "xlsx"]):
    with session() as s:
        x = get_or_404(s, ReportRecord, rid, "Report")
        body = {"pdf": reporting.pdf, "csv": reporting.csv, "xlsx": reporting.xlsx}[fmt](x)
        name = f"solartrust_{'SIMULATED_' if x.simulated else ''}{x.kind}_{x.id}.{fmt}"
    return Response(body, media_type={"pdf": "application/pdf", "csv": "text/csv; charset=utf-8", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}[fmt], headers={"Content-Disposition": f'attachment; filename="{name}"'})


@r.delete("/reports/{rid}", tags=["reports"])
def del_report(rid: str):
    with session() as s:
        s.delete(get_or_404(s, ReportRecord, rid, "Report"))
        s.commit()
    return {"deleted": rid}


# ---------------------------------------------------------------- demonstration
@r.get("/demo/cases", tags=["system"], summary="Demonstration cases chosen by analysing the measured record")
def demo_cases(plant_id: int):
    w = ws(plant_id)
    if "cases" not in w.memo:
        w.memo["cases"] = clean(readiness.cases(w))
    return w.memo["cases"]


def reset_platform() -> dict:
    """Used by /demo/reset. Removes demonstration work and keeps datasets, models, incidents and experiments."""
    with session() as s:
        ids = list(s.scalars(select(Plant.id).where(Plant.demo)))
        n = {}
        for name, t in (("saved_scenarios", SavedScenario), ("conversations", Conversation), ("maintenance_tasks", MaintenanceTask), ("financial_configs", FinancialConfig), ("reports", ReportRecord)):
            n[name] = s.execute(delete(t).where(t.plant_id.in_(ids))).rowcount
        for i in s.scalars(select(Incident).where(Incident.plant_id.in_(ids), Incident.status != "new")):
            i.status, i.history = "new", []
        s.commit()
    return n

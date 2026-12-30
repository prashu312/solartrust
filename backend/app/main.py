"""SolarTrust API. Interactive docs at /api/v1/docs."""
from __future__ import annotations

import json
import logging
import uuid
from contextlib import asynccontextmanager

import pandas as pd
from fastapi import APIRouter, FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from starlette.exceptions import HTTPException

from . import access, assistant, config, jobs, ml, providers, readiness, reports, research, service, store, views
from .api_platform import r as platform
from .api_platform import reset_platform
from .db import DatasetVersion, EventRow, Experiment, ModelVersion, Plant, PlantVersion, Run, Scenario, Snapshot, engine, now, session
from .ingest import MAX_BYTES, ImportProblem, parse_meter_csv
from .physics import MOUNTING
from .schemas import ExperimentIn, HistoryIn, LabelIn, ModelParams, PlantIn, QuestionIn, RuleParams, RunIn, ScenarioIn, TariffIn
from .service import Problem, done_run, get_or_404

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)      # request URLs carry site coordinates


@asynccontextmanager
async def life(_):
    service.recover_interrupted()
    jobs.recover()
    yield


app = FastAPI(title="SolarTrust API", version="1.0.0", docs_url="/api/v1/docs", openapi_url="/api/v1/openapi.json", redoc_url=None, lifespan=life,
              description="Independent solar generation assessment. Results are screening evidence, not proof of loss or fault.")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"])
api = APIRouter(prefix="/api/v1")


def err(status, code, message, details=None):
    return JSONResponse({"error": {"code": code, "message": message, "details": details}}, status)


@app.exception_handler(Problem)
async def _p(_, e: Problem):
    return err(e.status, e.code, e.message, e.details)


@app.exception_handler(ImportProblem)
async def _i(_, e: ImportProblem):
    return err(413 if e.code == "file_too_large" else 422, e.code, str(e))


@app.exception_handler(RequestValidationError)
async def _v(_, e: RequestValidationError):
    d = [{"field": ".".join(str(x) for x in i["loc"][1:]), "message": i["msg"].removeprefix("Value error, ")} for i in e.errors()]
    return err(422, "invalid_input", "; ".join(f"{x['field']}: {x['message']}" if x["field"] else x["message"] for x in d)[:500], d)


@app.exception_handler(HTTPException)
async def _h(_, e: HTTPException):
    return err(e.status_code, "not_found" if e.status_code == 404 else "http_error", str(e.detail))


@app.exception_handler(Exception)
async def _e(_, e: Exception):
    logging.getLogger("solartrust").exception("unhandled")
    return err(500, "server_error", "Something went wrong on the server. The details are in the server log.")


@app.middleware("http")
async def _headers(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and (o := request.headers.get("origin")):
        if o.split("://")[-1].split(":")[0] not in ("localhost", "127.0.0.1", "[", "testserver"):
            return err(403, "cross_origin", "Requests from other sites are not accepted.")
    rid = uuid.uuid4().hex[:12]
    role = access.role(request)
    if role is None:
        return err(401, "sign_in", "This installation needs an access token.")
    if not access.allowed(role, request.method, request.url.path):
        return err(403, "not_permitted", f"The {role} role cannot do this.")
    r = await call_next(request)
    r.headers["X-Request-ID"] = rid
    if request.method != "GET" and request.url.path.startswith("/api/"):
        access.audit(role, request.method, request.url.path, r.status_code, rid)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    if not request.url.path.startswith("/api/v1/docs"):
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: blob: https://tile.openstreetmap.org; connect-src 'self' https://tile.openstreetmap.org; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    return r


@api.get("/health", tags=["system"], summary="Service, database and case-file health")
def health():
    with engine().connect() as c:
        rev = c.execute(text("select version_num from alembic_version")).scalar()
        plants = c.execute(text("select count(*) from plants")).scalar()
        baselines = c.execute(text("select count(*) from runs where baseline and status='succeeded'")).scalar()
    ui = (config.static_dir() / "index.html").exists()
    return {"status": "ok" if ui and baselines else "degraded", "migration": rev, "plants": plants, "baseline_runs": baselines, "ui_built": ui,
            "offline_ready": bool(ui and baselines >= 3 and readiness.quick()), "external_calls": "disabled" if config.external_disabled() else "allowed", "code_version": config.code_version()}


def plant_view(s, p: Plant) -> dict:
    spec = service.plant_spec(s, p)
    base = s.scalars(select(Run).where(Run.plant_id == p.id, Run.status == "succeeded", Run.parent_run_id.is_(None), Run.scenario_id.is_(None))
                     .order_by(Run.baseline.desc(), Run.created_at)).all()
    return {"id": p.id, "slug": p.slug, "version": p.version, "demo": p.demo, "synthetic": p.synthetic, "archived": p.archived, "hourly": s.scalar(select(DatasetVersion.id).where(DatasetVersion.plant_id == p.id).limit(1)) is not None, **spec,
            "runs": [{"id": r.id, "start": r.inputs["start"], "end": r.inputs["end"], "baseline": r.baseline, "events": len(r.result["events"])} for r in base]}


@api.get("/plants", tags=["plants"])
def plants():
    with session() as s:
        return [plant_view(s, p) for p in s.scalars(select(Plant).order_by(Plant.id))]


@api.get("/options", tags=["plants"], summary="Choices for the plant form")
def options():
    return {"mounting": {k: v[1] for k, v in MOUNTING.items()}, "max_upload_bytes": MAX_BYTES}


@api.post("/plants", tags=["plants"], status_code=201)
def create_plant(body: PlantIn):
    with session() as s:
        p = Plant(slug=f"plant-{service.digest([body.model_dump(mode="json"), now()])[:10]}")
        s.add(p)
        s.flush()
        s.add(PlantVersion(plant_id=p.id, version=1, spec=body.model_dump(mode="json")))
        s.commit()
        return plant_view(s, p)


@api.put("/plants/{plant_id}", tags=["plants"], summary="Edit a plant. Creates a new version; earlier runs keep theirs")
def edit_plant(plant_id: int, body: PlantIn):
    with session() as s:
        p = get_or_404(s, Plant, plant_id, "Plant")
        old = service.plant_spec(s, p)
        new = {**old, **body.model_dump(mode="json")}
        if new != old:
            p.version += 1
            s.add(PlantVersion(plant_id=p.id, version=p.version, spec=new))
            s.commit()
        return plant_view(s, p)


@api.get("/plants/{plant_id}/feeds", tags=["feeds"], summary="Latest snapshots, their age and whether they overlap")
def feeds(plant_id: int):
    with session() as s:
        get_or_404(s, Plant, plant_id, "Plant")
        m, w = service.latest(s, plant_id, "meter"), service.latest(s, plant_id, "weather")
        ov, why = None, None
        if m and w:
            a, b = max(m.observed_start, w.observed_start), min(m.observed_end, w.observed_end)
            if a < b:
                ov = {"start": service.iso(a), "end": service.iso(b)}
            else:
                why = "The two feeds cover different dates, so they cannot be compared. Refresh the weather or upload readings for the same days."
        else:
            why = " and ".join(x for x, y in (("No meter readings", m), ("No weather data", w)) if not y) + " yet."
        return {"meter": views.feed(m) if m else None, "weather": views.feed(w) if w else None, "overlap": ov, "reason": why, "inverter": providers.inverter_status()}


@api.post("/plants/{plant_id}/weather/refresh", tags=["feeds"], summary="Fetch recent satellite irradiance; keeps the last good snapshot on failure")
def refresh_weather(plant_id: int, past_days: int = 7):
    if not 1 <= past_days <= 92:
        raise Problem(422, "invalid_input", "past_days must be 1 to 92.")
    with session() as s:
        p = get_or_404(s, Plant, plant_id, "Plant")
        if p.demo:
            raise Problem(409, "archived_plant", "This plant replays an archived case. Create your own plant to connect live weather.")
        spec = service.plant_spec(s, p)
    return _refresh(plant_id, "weather", lambda: providers.fetch_open_meteo(spec["latitude"], spec["longitude"], past_days))


@api.post("/live-weather-check", tags=["feeds"], summary="Query the live satellite provider for a plant's location without touching its archived case")
def live_check(plant_id: int):
    with session() as s:
        p = get_or_404(s, Plant, plant_id, "Plant")
        spec = service.plant_spec(s, p)
    path = config.data_dir() / f"live_check_{plant_id}.json"
    try:
        df, meta, _ = providers.fetch_open_meteo(spec["latitude"], spec["longitude"], 2)
        last = df[["ghi", "temp_air"]].iloc[-1]
        out = {"observed_start": df.index[0].isoformat(), "observed_end": (df.index[-1] + pd.Timedelta("1h")).isoformat(), "hours": len(df), "retrieved_at": now(),
               "latest_ghi": float(last.ghi), "peak_ghi": float(df.ghi.max()), "source": meta["product"], "evidence_type": meta["kind"],
               "attribution": meta["attribution"], "attribution_url": meta["attribution_url"]}
        path.write_text(json.dumps(out))
        return {"outcome": "refreshed", "stale": False, "data": out, "error": None}
    except providers.ProviderError as e:
        old = json.loads(path.read_text()) if path.exists() else None
        return {"outcome": "using_cache" if old else "no_cache", "stale": bool(old), "data": old, "error": {"code": e.code, "message": str(e)}}


def _refresh(plant_id, kind, call):
    try:
        df, meta, raw = call()
    except providers.ProviderError as e:
        with session() as s:
            old = service.latest(s, plant_id, kind)
            return {"outcome": "using_cache" if old else "no_cache", "stale": bool(old), "feed": views.feed(old) if old else None, "error": {"code": e.code, "message": str(e)}}
    with session() as s:
        snap, _ = store.save_snapshot(s, plant_id, kind, "provider" if kind == "weather" else "inverter", meta["product"], df, meta, raw)
        s.commit()
        return {"outcome": "refreshed", "stale": False, "feed": views.feed(snap), "error": None}


@api.post("/plants/{plant_id}/inverter/refresh", tags=["feeds"], summary="Read-only fetch from an authorized inverter endpoint")
def refresh_inverter(plant_id: int):
    with session() as s:
        p = get_or_404(s, Plant, plant_id, "Plant")
        if p.demo:
            raise Problem(409, "archived_plant", "This plant replays an archived case. Create your own plant to connect an inverter.")
        spec = service.plant_spec(s, p)

    def call():
        raw = providers.fetch_inverter()
        r = parse_meter_csv(raw, tz=spec["timezone"], ac_limit_kw=spec["ac_limit_kw"])
        return r.readings, {"product": "Authorized inverter endpoint", "kind": "Inverter telemetry", "rejected_count": len(r.rejected), "rejected": r.rejected[:200]}, raw
    return _refresh(plant_id, "meter", call)


async def _parse(plant_id: int, file: UploadFile, mapping: str, time_convention: str, naive_local: bool, default_minutes: int | None, convert_register: bool):
    raw = await file.read(MAX_BYTES + 1)
    try:
        mp = json.loads(mapping or "{}")
        if not isinstance(mp, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in mp.items()):
            raise ValueError
    except ValueError as e:
        raise ImportProblem("mapping_error", "mapping must be a JSON object of field names to column names.") from e
    with session() as s:
        p = get_or_404(s, Plant, plant_id, "Plant")
        spec = service.plant_spec(s, p)
    opts = {"mapping": mp, "time_convention": time_convention, "naive_local": naive_local, "default_minutes": default_minutes, "convert_register": convert_register}
    return raw, parse_meter_csv(raw, tz=spec["timezone"], ac_limit_kw=spec["ac_limit_kw"], **opts), opts


def _preview(r) -> dict:
    d = r.readings
    m = int(d.minutes.iloc[0])
    return {"total_rows": r.total_rows, "accepted": len(d), "rejected": len(r.rejected), "rejected_rows": r.rejected[:100], "notes": r.notes, "unit": r.unit,
            "interval_minutes": m, "start": d.index[0].isoformat(), "end": (d.index[-1] + pd.Timedelta(f"{m}min")).isoformat(),
            "energy_kwh": float((d.kw[d.status == "ok"] * m / 60).sum()), "implausible": int((d.status != "ok").sum()),
            "sample": [{"timestamp": t.isoformat(), "kw": float(x.kw), "source_row": int(x.source_row), "status": x.status} for t, x in d.head(8).iterrows()]}


@api.post("/plants/{plant_id}/imports/validate", tags=["imports"], summary="Preview a meter CSV without saving anything")
async def validate_import(plant_id: int, file: UploadFile = File(...), mapping: str = Form("{}"), time_convention: str = Form("start"),
                          naive_local: bool = Form(False), default_minutes: int | None = Form(None), convert_register: bool = Form(False)):
    _, r, _ = await _parse(plant_id, file, mapping, time_convention, naive_local, default_minutes, convert_register)
    return _preview(r)


@api.post("/plants/{plant_id}/imports", tags=["imports"], status_code=201, summary="Save the accepted rows as a new immutable snapshot")
async def do_import(plant_id: int, file: UploadFile = File(...), mapping: str = Form("{}"), time_convention: str = Form("start"),
                    naive_local: bool = Form(False), default_minutes: int | None = Form(None), convert_register: bool = Form(False)):
    raw, r, opts = await _parse(plant_id, file, mapping, time_convention, naive_local, default_minutes, convert_register)
    with session() as s:
        if get_or_404(s, Plant, plant_id, "Plant").demo:
            raise Problem(409, "archived_plant", "The demonstration plants are read-only. Create your own plant to import readings.")
        name = "".join(c for c in (file.filename or "upload.csv") if c.isalnum() or c in "._- ")[:100]
        snap, created = store.save_snapshot(s, plant_id, "meter", "upload", f"Uploaded file {name}", r.readings,
                                            {"kind": "Uploaded meter readings", "parse": {k: str(v) for k, v in opts.items()}, "parse_notes": r.notes,
                                             "time_convention": f"Labels mark interval {opts['time_convention']}; stored by interval start",
                                             "rejected_count": len(r.rejected), "rejected": r.rejected[:200]}, raw)
        s.commit()
        return {"created": created, "feed": views.feed(snap), "preview": _preview(r)}


@api.post("/runs", tags=["runs"], status_code=202, summary="Start an assessment. An identical request returns the existing run")
def start_run(body: RunIn):
    rid, dup = service.submit_run(body.plant_id, str(body.start), str(body.end), body.mode, body.meter_snapshot_id, body.weather_snapshot_id, None, body.params.model_dump())
    return {"run_id": rid, "deduplicated": dup}


@api.get("/runs", tags=["runs"])
def runs(plant_id: int | None = None):
    with session() as s:
        q = select(Run).order_by(Run.created_at.desc()).limit(100)
        if plant_id:
            q = q.where(Run.plant_id == plant_id)
        return [{"id": r.id, "plant_id": r.plant_id, "mode": r.mode, "status": r.status, "start": r.inputs["start"], "end": r.inputs["end"], "baseline": r.baseline,
                 "parent_run_id": r.parent_run_id, "scenario_id": r.scenario_id, "created_at": r.created_at} for r in s.scalars(q)]


@api.get("/runs/{run_id}", tags=["runs"], summary="Status, inputs and results")
def run(run_id: str):
    with session() as s:
        return views.run_view(s, get_or_404(s, Run, run_id, "Run"))


@api.post("/runs/{run_id}/retry", tags=["runs"], status_code=202)
def retry(run_id: str):
    service.retry(run_id)
    return {"run_id": run_id}


@api.post("/runs/{run_id}/tariff", tags=["runs"], summary="Reprice a run without recomputing it. The original run is unchanged")
def tariff(run_id: str, body: TariffIn):
    return {"run_id": service.with_tariff(run_id, body.tariff)}


@api.get("/runs/{run_id}/timeseries", tags=["runs"])
def timeseries(run_id: str):
    with session() as s:
        return views.timeseries(done_run(s, run_id))


@api.get("/runs/{run_id}/events", tags=["runs"])
def events(run_id: str):
    with session() as s:
        done_run(s, run_id)
        return [e.detail for e in s.scalars(select(EventRow).where(EventRow.run_id == run_id).order_by(EventRow.rank))]


@api.get("/runs/{run_id}/interval", tags=["runs"], summary="Trace one interval: source rows, conversions and every model step")
def interval(run_id: str, at: str):
    try:
        t = pd.Timestamp(at)
        t = t.tz_localize("UTC") if t.tz is None else t.tz_convert("UTC")
    except ValueError as e:
        raise Problem(422, "invalid_input", "at must be an ISO timestamp.") from e
    with session() as s:
        r = done_run(s, run_id)
        f, minutes = views.frame(r), r.result["interval_minutes"]
        t = t.floor(f"{minutes}min")
        if t not in f.index:
            raise Problem(404, "not_found", "That interval is outside this run.")
        a = int(t.timestamp())
        ms, ws = s.get(Snapshot, r.inputs["meter_snapshot"]), s.get(Snapshot, r.inputs["weather_snapshot"])
        m, w = store.load_series(s, ms, a, a + minutes * 60), store.load_series(s, ws, a, a + minutes * 60)
        row = {k: (None if pd.isna(v) else v) for k, v in f.loc[t].to_dict().items()}
        spec = service.to_spec(r.inputs["plant"])
        clean = lambda d: [{"start": i.isoformat(), **{k: (None if pd.isna(v) else v) for k, v in x.items()}} for i, x in zip(d.index, d.to_dict("records"))]
        changed = [c for c in (r.result.get("scenario_changes") or []) if pd.Timestamp(c["start"]) < t + pd.Timedelta(f"{minutes}min") and pd.Timestamp(c["end"]) > t]
        return {"run_id": r.id, "start": t.isoformat(), "end": (t + pd.Timedelta(f"{minutes}min")).isoformat(), "interval_minutes": minutes, "values": row,
                "source_meter": clean(m), "source_weather": clean(w), "scenario_changes": changed, "total_loss_pct": spec.total_loss() * 100,
                "gamma_pdc": spec.gamma_pdc, "dc_kwp": spec.dc_kwp, "ac_limit_kw": spec.ac_limit_kw, "inverter_efficiency": spec.inverter_efficiency,
                "meter_snapshot": ms.id, "weather_snapshot": ws.id}


@api.get("/runs/{run_id}/model", tags=["models"], summary="Model version and its evaluation on untouched data")
def run_model(run_id: str):
    with session() as s:
        r = done_run(s, run_id)
        if not r.model_id:
            return {"available": False, "reason": r.result.get("ml_suppressed_reason"), "minimum_days": {"training": ml.MIN_TRAIN_DAYS, "calibration": ml.MIN_CALIBRATION_DAYS}}
        m = s.get(ModelVersion, r.model_id)
        return {"available": True, "id": m.id, "sha256": m.sha256, "created_at": m.created_at, "info": m.info, "evaluation": m.evaluation}


@api.post("/runs/{run_id}/questions", tags=["evidence"], summary="Ask the local evidence assistant")
def ask(run_id: str, body: QuestionIn):
    with session() as s:
        return assistant.answer(s, done_run(s, run_id), body.question, str(body.day) if body.day else None)


@api.get("/assistant/examples", tags=["evidence"])
def examples():
    return assistant.EXAMPLES


@api.post("/scenarios", tags=["scenarios"], status_code=202, summary="Alter a copy of a run's meter series and assess it")
def scenario(body: ScenarioIn):
    sid, rid = service.create_scenario(body.run_id, body.name, [c.model_dump(exclude_none=True) for c in body.changes])
    return {"scenario_id": sid, "run_id": rid}


@api.get("/scenarios", tags=["scenarios"])
def scenarios(plant_id: int):
    with session() as s:
        return [{"id": x.id, "name": x.name, "base_run_id": x.base_run_id, "changes": x.changes, "created_at": x.created_at}
                for x in s.scalars(select(Scenario).where(Scenario.plant_id == plant_id).order_by(Scenario.id.desc()))]


@api.post("/demo/reset", tags=["system"], summary="Remove demo scenarios and derived runs; keeps feeds, baselines and your own plants")
def reset():
    return {**service.reset_demo(), **reset_platform()}


@api.get("/runs/{run_id}/report.pdf", tags=["exports"], response_class=Response)
def report(run_id: str):
    with session() as s:
        r = done_run(s, run_id)
        return Response(reports.pdf(s, r), media_type="application/pdf", headers=_disp(r, "pdf"))


@api.get("/runs/{run_id}/intervals.csv", tags=["exports"], response_class=Response)
def intervals_csv(run_id: str):
    with session() as s:
        r = done_run(s, run_id)
        return Response(reports.csv(s, r), media_type="text/csv; charset=utf-8", headers=_disp(r, "csv"))


def _disp(r, ext):
    tag = "SIMULATED_" if views.is_simulated(r) else ""
    return {"Content-Disposition": f'attachment; filename="solartrust_{tag}{r.inputs["start"]}_{r.inputs["end"]}_{r.id}.{ext}"'}


@api.get("/samples/{name}", tags=["imports"], summary="Sample CSVs (synthetic)")
def sample(name: str):
    p = config.case_dir() / "samples"
    if name not in {x.name for x in p.glob("*.csv")}:
        raise Problem(404, "not_found", "No such sample.")
    return FileResponse(p / name, media_type="text/csv", filename=name)


@api.get("/plants/{plant_id}/history", tags=["research"], summary="Daily totals and a day-by-time grid for the whole record")
def history(plant_id: int):
    with session() as s:
        w = research.wspace(s, plant_id)
        if "history" not in w:
            w["history"] = research.history(w)
        return w["history"]


@api.get("/plants/{plant_id}/dataset.csv", tags=["research"], response_class=Response, summary="Every aligned interval with model steps, for use in other tools")
def dataset(plant_id: int):
    with session() as s:
        p = get_or_404(s, Plant, plant_id, "Plant")
        tag = "SYNTHETIC_" if p.synthetic else ""
        return Response(research.dataset(research.wspace(s, plant_id)), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="solartrust_{tag}{p.slug}_dataset.csv"'})


@api.get("/data-dictionary", tags=["research"])
def dictionary():
    return [{"column": a, "unit": b, "meaning": c} for a, b, c in research.DICTIONARY]


@api.post("/experiments", tags=["research"], status_code=202, summary="Start a repeatable experiment. An identical request returns the stored one")
def start_experiment(body: ExperimentIn):
    p = (body.rules or RuleParams()) if body.kind == "rules" else (body.models or ModelParams())
    eid, dup = research.submit(body.plant_id, body.kind, body.name, p.model_dump())
    return {"experiment_id": eid, "deduplicated": dup}


@api.get("/experiments", tags=["research"])
def experiments(plant_id: int):
    with session() as s:
        return [{k: v for k, v in research.view(s, e).items() if k not in ("result", "inputs")} for e in
                s.scalars(select(Experiment).where(Experiment.plant_id == plant_id).order_by(Experiment.created_at.desc(), Experiment.id))]


@api.get("/experiments/{eid}", tags=["research"], summary="One experiment with its full recipe and results")
def experiment(eid: str):
    with session() as s:
        return research.view(s, get_or_404(s, Experiment, eid, "Experiment"))


@api.get("/experiments/{eid}/results.csv", tags=["research"], response_class=Response)
def experiment_csv(eid: str):
    with session() as s:
        e = get_or_404(s, Experiment, eid, "Experiment")
        if e.status != "succeeded":
            raise Problem(409, "not_ready", f"This experiment is {e.status}.")
        return Response(research.table(e), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="solartrust_experiment_{e.id}.csv"'})


@api.delete("/experiments/{eid}", tags=["research"])
def delete_experiment(eid: str):
    with session() as s:
        e = get_or_404(s, Experiment, eid, "Experiment")
        if e.status in ("queued", "running"):
            raise Problem(409, "run_in_progress", "Wait for the experiment to finish before deleting it.")
        s.delete(e)
        s.commit()
        return {"deleted": eid}


@api.get("/plants/{plant_id}/event-log", tags=["research"], summary="All test-period events with human labels")
def event_log(plant_id: int):
    with session() as s:
        return research.event_log(s, plant_id)


@api.put("/plants/{plant_id}/event-log", tags=["research"], summary="Label one event; a null label removes yours")
def label_event(plant_id: int, body: LabelIn):
    research.set_label(plant_id, body.start, body.end, body.label, body.note.strip())
    with session() as s:
        return research.event_log(s, plant_id)


@api.post("/plants/{plant_id}/weather/history", tags=["feeds"], summary="Fetch satellite irradiance for past dates, up to 800 days")
def weather_history(plant_id: int, body: HistoryIn):
    if not 0 <= (body.end - body.start).days <= 800 or pd.Timestamp(body.end) > pd.Timestamp.now():
        raise Problem(422, "bad_window", "Choose past dates, with the end after the start, covering at most 800 days.")
    with session() as s:
        p = get_or_404(s, Plant, plant_id, "Plant")
        if p.demo:
            raise Problem(409, "archived_plant", "This plant replays an archived case. Create your own plant to fetch weather.")
        spec = service.plant_spec(s, p)
    return _refresh(plant_id, "weather", lambda: providers.fetch_open_meteo(spec["latitude"], spec["longitude"], span=(str(body.start), str(body.end))))


app.include_router(api)
app.include_router(platform)


@app.get("/api/{rest:path}", include_in_schema=False)
def _api404(rest: str):
    return err(404, "not_found", "No such endpoint.")


if (config.static_dir() / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=config.static_dir() / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def _ui(path: str):
        """Files from the build; any other address opens the application, so that refreshing a page works."""
        f = (config.static_dir() / path).resolve()
        ok = path and f.is_file() and f.is_relative_to(config.static_dir().resolve())
        return FileResponse(f if ok else config.static_dir() / "index.html", headers=None if ok else {"Cache-Control": "no-cache"})

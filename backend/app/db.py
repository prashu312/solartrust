from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, Column, Float, ForeignKey, Index, Integer, LargeBinary, String, Table, UniqueConstraint, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import data_dir
from .hourly import DICTIONARY


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSON, list: JSON}


class Plant(Base):
    __tablename__ = "plants"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    version: Mapped[int] = mapped_column(default=1)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    demo: Mapped[bool] = mapped_column(Boolean, default=False)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class PlantVersion(Base):
    __tablename__ = "plant_versions"
    __table_args__ = (UniqueConstraint("plant_id", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"))
    version: Mapped[int]
    spec: Mapped[dict]
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Snapshot(Base):
    """An immutable copy of one retrieved or uploaded feed."""
    __tablename__ = "snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"))
    kind: Mapped[str] = mapped_column(String(10))            # meter | weather
    origin: Mapped[str] = mapped_column(String(20))          # archive | upload | provider | inverter | synthetic
    source: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    minutes: Mapped[int]
    observed_start: Mapped[int]                              # epoch seconds, inclusive
    observed_end: Mapped[int]                                # epoch seconds, exclusive
    rows: Mapped[int]
    retrieved_at: Mapped[str] = mapped_column(String(40))
    meta: Mapped[dict]
    raw_gz: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)


class Reading(Base):
    __tablename__ = "readings"
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("snapshots.id"), primary_key=True)
    ts: Mapped[int] = mapped_column(Integer, primary_key=True)
    minutes: Mapped[int]
    kw: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(12))
    source_row: Mapped[int]


class WeatherRow(Base):
    __tablename__ = "weather"
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("snapshots.id"), primary_key=True)
    ts: Mapped[int] = mapped_column(Integer, primary_key=True)
    minutes: Mapped[int]
    ghi: Mapped[float | None]
    dni: Mapped[float | None]
    dhi: Mapped[float | None]
    clearsky_ghi: Mapped[float | None]
    temp_air: Mapped[float | None]
    wind_speed: Mapped[float | None]


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"))
    key: Mapped[str] = mapped_column(String(64), unique=True)
    file: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64))
    info: Mapped[dict]
    evaluation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Scenario(Base):
    __tablename__ = "scenarios"
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"))
    base_run_id: Mapped[str] = mapped_column(String(16))
    base_snapshot_id: Mapped[int] = mapped_column(ForeignKey("snapshots.id"))
    name: Mapped[str] = mapped_column(String(120))
    changes: Mapped[list]
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"))
    request_key: Mapped[str] = mapped_column(String(64), index=True)
    mode: Mapped[str] = mapped_column(String(12))            # replay | connected | scenario
    status: Mapped[str] = mapped_column(String(12))          # queued | running | succeeded | failed
    progress: Mapped[int] = mapped_column(default=0)
    stage: Mapped[str] = mapped_column(String(80), default="Queued")
    error: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    baseline: Mapped[bool] = mapped_column(Boolean, default=False)
    inputs: Mapped[dict]
    financial: Mapped[dict]
    parent_run_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    scenario_id: Mapped[int | None] = mapped_column(ForeignKey("scenarios.id"), nullable=True)
    model_id: Mapped[int | None] = mapped_column(ForeignKey("model_versions.id"), nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    frame_gz: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class EventRow(Base):
    __tablename__ = "events"
    __table_args__ = (Index("ix_events_run", "run_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"))
    rank: Mapped[int]
    detail: Mapped[dict]


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"))
    kind: Mapped[str] = mapped_column(String(10))            # rules | models
    name: Mapped[str] = mapped_column(String(120))
    params: Mapped[dict]
    inputs: Mapped[dict]
    request_key: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(12))
    progress: Mapped[int] = mapped_column(default=0)
    stage: Mapped[str] = mapped_column(String(80), default="Queued")
    error: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    code_version: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class Annotation(Base):
    """A person's judgement about one event. The event itself is recomputed, never edited."""
    __tablename__ = "annotations"
    __table_args__ = (UniqueConstraint("plant_id", "start", "end"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"))
    start: Mapped[str] = mapped_column(String(40))
    end: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(30))
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[str] = mapped_column(String(40), default=now)


# ---------------------------------------------------------------- platform tables (migration 0003)

def _id():
    return uuid.uuid4().hex[:12]


class DatasetVersion(Base):
    """One immutable hourly dataset with all sources side by side. Meter, ground, NASA and NSRDB values are columns of `hourly`."""
    __tablename__ = "dataset_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))            # primary | unseen
    sha256: Mapped[str] = mapped_column(String(64))
    rows: Mapped[int]
    first_ts: Mapped[int]
    last_ts: Mapped[int]
    meta: Mapped[dict]
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    __table_args__ = (UniqueConstraint("plant_id", "sha256"),)


_SQL = {"bool": Boolean, "": Integer, "readings": Integer, "code": Integer}
Hourly = Table("hourly", Base.metadata, Column("dataset_id", ForeignKey("dataset_versions.id"), primary_key=True), Column("ts", Integer, primary_key=True),
               *[Column(c, String(40) if u == "ISO 8601" else _SQL.get(u, Float), nullable=True) for c, (u, _, _) in DICTIONARY.items() if c != "hour_start_utc"])


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=_id)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    params: Mapped[dict]
    status: Mapped[str] = mapped_column(String(12), default="queued")     # queued | running | succeeded | failed | cancelled
    progress: Mapped[int] = mapped_column(default=0)
    stage: Mapped[str] = mapped_column(String(200), default="Queued")
    log: Mapped[list] = mapped_column(JSON, default=list)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    attempts: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class RegisteredModel(Base):
    """A trained model file with everything needed to repeat it. One version per plant and source is active."""
    __tablename__ = "registered_models"
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), index=True)
    source: Mapped[str] = mapped_column(String(10))
    model: Mapped[str] = mapped_column(String(30))
    version: Mapped[int]
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    file: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64))
    features: Mapped[list]
    recipe: Mapped[dict]
    metrics: Mapped[dict]
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Study(Base):
    """A research laboratory experiment with frozen inputs."""
    __tablename__ = "studies"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=_id)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(1000), default="")
    task: Mapped[str] = mapped_column(String(40))
    recipe: Mapped[dict]
    recipe_sha256: Mapped[str] = mapped_column(String(64))
    job_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Incident(Base):
    __tablename__ = "incidents"
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), index=True)
    start_ts: Mapped[int] = mapped_column(index=True)
    end_ts: Mapped[int]
    severity: Mapped[str] = mapped_column(String(10), index=True)
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    detail: Mapped[dict]
    history: Mapped[list] = mapped_column(JSON, default=list)
    __table_args__ = (UniqueConstraint("plant_id", "start_ts", "end_ts", "simulated"),)


class MaintenanceTask(Base):
    __tablename__ = "maintenance_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), index=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(12), default="open")       # open | scheduled | done | cancelled
    fields: Mapped[dict]                                                    # hours, cost, recovery, priority, assignee, due
    scheduled_for: Mapped[str | None] = mapped_column(String(10), nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class FinancialConfig(Base):
    __tablename__ = "financial_configs"
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), index=True)
    values: Mapped[dict]
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class SavedScenario(Base):
    __tablename__ = "saved_scenarios"
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    changes: Mapped[dict]
    result: Mapped[dict]
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class ForecastRecord(Base):
    __tablename__ = "forecasts"
    id: Mapped[int] = mapped_column(primary_key=True)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), index=True)
    issued_at: Mapped[str] = mapped_column(String(40), default=now)
    model_id: Mapped[int | None] = mapped_column(ForeignKey("registered_models.id"), nullable=True)
    weather_source: Mapped[str] = mapped_column(String(80))
    data: Mapped[dict]


class ReportRecord(Base):
    __tablename__ = "reports"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=_id)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    params: Mapped[dict]
    content: Mapped[dict]
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=_id)
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id"))
    title: Mapped[str] = mapped_column(String(160))
    messages: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class ProviderStatus(Base):
    __tablename__ = "provider_status"
    name: Mapped[str] = mapped_column(String(30), primary_key=True)
    detail: Mapped[dict]


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[str] = mapped_column(String(40), default=now)
    role: Mapped[str] = mapped_column(String(20), default="local")
    action: Mapped[str] = mapped_column(String(200))
    status: Mapped[int]
    request_id: Mapped[str] = mapped_column(String(16))


_engines: dict = {}


def engine():
    url = f"sqlite:///{(data_dir() / 'solartrust.db').as_posix()}"
    if url not in _engines:
        e = create_engine(url, connect_args={"timeout": 30, "check_same_thread": False})

        @event.listens_for(e, "connect")
        def _pragma(c, _):
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA synchronous=NORMAL")
        _engines[url] = e
    return _engines[url]


def session():
    return sessionmaker(engine(), expire_on_commit=False)()

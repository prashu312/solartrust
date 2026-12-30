"""Hourly workspace of a plant: datasets in the database, active models from the registry, and predictions for every hour."""
from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import func, insert, select, update

from . import events as ev
from . import hourly, provenance, service, studies, zoo
from .config import code_version, data_dir
from .db import DatasetVersion, Hourly, Plant, RegisteredModel, session
from .pipelines import SOURCES, Site
from .service import Problem, get_or_404

_lock = threading.RLock()
_cache: dict[str, Workspace] = {}
MIN_RUN = 3


@dataclass
class Workspace:
    key: str
    plant_id: int
    name: str
    spec: dict
    tz: str
    site: Site
    datasets: list[dict]
    c: studies.Context
    models: dict = field(default_factory=dict)          # source -> Fitted
    records: dict = field(default_factory=dict)         # source -> registry facts
    bands: dict = field(default_factory=dict)
    memo: dict = field(default_factory=dict)

    @property
    def f(self) -> pd.DataFrame:
        return self.c.f

    def window(self, start: str | None, end: str | None) -> pd.DataFrame:
        """Local dates, both included."""
        f = self.f
        try:
            a = pd.Timestamp(start, tz=self.tz) if start else f.index[0]
            b = pd.Timestamp(end, tz=self.tz) + pd.DateOffset(days=1) if end else f.index[-1] + pd.Timedelta("1s")
        except ValueError as e:
            raise Problem(422, "bad_window", "Dates must look like 2019-06-15.") from e
        d = f[(f.index >= a) & (f.index < b)]
        if d.empty:
            raise Problem(404, "no_data", f"No hourly records between {start} and {end}. This plant has data from {f.index[0].tz_convert(self.tz).date()} to {f.index[-1].tz_convert(self.tz).date()}.")
        return d


# ------------------------------------------------------------------ datasets
def import_hourly(s, plant_id: int, d: pd.DataFrame, name: str, role: str, sha: str, meta: dict) -> tuple[DatasetVersion, bool]:
    old = s.scalar(select(DatasetVersion).where(DatasetVersion.plant_id == plant_id, DatasetVersion.sha256 == sha))
    if old:
        return old, False
    ts = d.index.as_unit("s").asi8
    v = DatasetVersion(plant_id=plant_id, name=name, role=role, sha256=sha, rows=len(d), first_ts=int(ts[0]), last_ts=int(ts[-1]), meta=meta)
    s.add(v)
    s.flush()
    x = d.astype(object).where(d.notna(), None)
    cols = list(d.columns)
    rows = [{"dataset_id": v.id, "ts": int(t), **dict(zip(cols, r))} for t, r in zip(ts, x.itertuples(index=False, name=None))]
    s.execute(insert(Hourly), rows)
    return v, True


def import_verified(s, plant_id: int) -> list[str]:
    """Verify the supplied package, then store the primary dataset and the unseen 2023 months. Repeating it changes nothing."""
    done = []
    chk = hourly.verify_package()
    if chk["bad"] or not chk["package_matches_pin"]:
        raise ValueError(f"The dataset package failed verification: {chk}")
    if not s.scalar(select(DatasetVersion).where(DatasetVersion.plant_id == plant_id, DatasetVersion.sha256 == chk["package_sha256"])):
        d = hourly.load_complete()
        import_hourly(s, plant_id, d, "Verified four-source dataset 2019-2022", "primary", chk["package_sha256"], {"file": hourly.PACKAGE, "files_checked": chk["files_ok"], "acceptance": hourly.acceptance(d)})
        done.append("verified dataset")
    p = hourly.case_dir() / hourly.HOLDOUT
    if p.exists():
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        if not s.scalar(select(DatasetVersion).where(DatasetVersion.plant_id == plant_id, DatasetVersion.sha256 == sha)):
            d = hourly.load_holdout()
            import_hourly(s, plant_id, d, "Unseen period January to October 2023", "unseen", sha, {"file": hourly.HOLDOUT, "acceptance": hourly.acceptance(d)})
            done.append("January to October 2023")
    return done


def load_dataset(s, dataset_id: int) -> pd.DataFrame:
    d = pd.read_sql(select(Hourly).where(Hourly.c.dataset_id == dataset_id).order_by(Hourly.c.ts), s.connection()).drop(columns="dataset_id")
    d.index = pd.DatetimeIndex(pd.to_datetime(d.pop("ts"), unit="s", utc=True)).as_unit("ns")
    d.index.name = None
    for c, (u, _, _) in hourly.DICTIONARY.items():
        if c in d and u == "bool":
            d[c] = d[c].astype(bool)
        elif c in d and u not in ("ISO 8601",):
            d[c] = pd.to_numeric(d[c])
    return d


def dataset_view(v: DatasetVersion) -> dict:
    return {"id": v.id, "name": v.name, "role": v.role, "sha256": v.sha256, "rows": v.rows, "first": service.iso(v.first_ts), "last": service.iso(v.last_ts), "meta": v.meta, "created_at": v.created_at}


# ------------------------------------------------------------------ registry
def model_dir():
    p = data_dir() / "models"
    p.mkdir(exist_ok=True)
    return p


def load_artifact(r: RegisteredModel) -> zoo.Fitted:
    """Only files this program wrote and registered are opened, and only if their checksum still matches."""
    p = model_dir() / r.file
    if p.parent != model_dir() or not p.exists():
        raise Problem(409, "model_missing", f"The file of model version {r.version} for {r.source} is missing. Retrain it on the Research laboratory page.")
    if hashlib.sha256(p.read_bytes()).hexdigest() != r.sha256:
        raise Problem(409, "model_changed", f"The file of model version {r.version} for {r.source} does not match its registered checksum, so it was not opened.")
    m, bands = joblib.load(p)
    if m.cols != r.features:
        raise Problem(409, "schema_mismatch", "The model file and the registry disagree about its inputs.")
    m.info["bands"] = bands
    return m


def register(s, plant_id: int, c: studies.Context, name: str, source: str, params: dict | None, seed: int, dataset: dict, activate: bool, drop=(), frozen: dict | None = None) -> RegisteredModel:
    m = c.fit(name, source, seed, tuple(drop), params=params)
    bands = c.bands(m)
    ver = (s.scalar(select(func.max(RegisteredModel.version)).where(RegisteredModel.plant_id == plant_id, RegisteredModel.source == source)) or 0) + 1
    file = f"p{plant_id}_{source}_v{ver}_{hashlib.sha256(repr((name, params, seed, code_version())).encode()).hexdigest()[:8]}.joblib"
    joblib.dump((m, bands), model_dir() / file, compress=3)
    met = {}
    for k in ("validation", "test", "unseen"):
        d = c.part(k)
        if len(d):
            met[k] = c.score(m, d)
    r = RegisteredModel(plant_id=plant_id, source=source, model=name, version=ver, file=file, sha256=hashlib.sha256((model_dir() / file).read_bytes()).hexdigest(), features=m.cols, metrics=met,
                        recipe={"params": m.params, "seed": seed, "split": c.split, "drop": list(drop), "dataset": dataset, "code_version": code_version(), "ac_limit_kw": c.limit, "train_rows": m.info.get("train_rows"), "exclusion": c.exclusion, "weather_source": source, "source_code_hash": provenance.source_hash(), "environment": provenance.environment(), "train_seconds": m.info.get("train_seconds"),
                                "frozen": None if not frozen else {k: frozen[k] for k in ("plant_version", "datasets", "features", "split")} | {"recipe_sha256": service.digest(frozen)}})
    s.add(r)
    s.flush()
    if activate:
        set_active(s, r)
    return r


def set_active(s, r: RegisteredModel):
    s.execute(update(RegisteredModel).where(RegisteredModel.plant_id == r.plant_id, RegisteredModel.source == r.source).values(active=False))
    r.active = True


def model_view(r: RegisteredModel) -> dict:
    return {"id": r.id, "source": r.source, "model": r.model, "name": zoo.NAMES.get(r.model, r.model), "version": r.version, "active": r.active, "sha256": r.sha256, "features": r.features, "recipe": r.recipe, "metrics": r.metrics, "created_at": r.created_at,
            "file_present": (model_dir() / r.file).exists()}


# ------------------------------------------------------------------ workspace
def get(plant_id: int, need_models: bool = True) -> Workspace:
    with session() as s:
        plant = get_or_404(s, Plant, plant_id, "Plant")
        spec = service.plant_spec(s, plant)
        sets = s.scalars(select(DatasetVersion).where(DatasetVersion.plant_id == plant_id).order_by(DatasetVersion.first_ts)).all()
        if not sets:
            raise Problem(409, "no_hourly_dataset", f"{spec['name']} has no hourly four-source dataset, so this page cannot analyse it. Choose the verified research case (PVDAQ 2107), or use the pages that need only the plant's description: Digital Twin and What-If Simulator.")
        regs = {r.source: r for r in s.scalars(select(RegisteredModel).where(RegisteredModel.plant_id == plant_id, RegisteredModel.active))}
        if need_models and set(regs) != set(SOURCES):
            raise Problem(409, "no_models", "No trained models are active for this plant yet. Prepare the demonstration data first.")
        site = Site.from_spec(spec)
        key = service.digest({"plant": plant_id, "version": plant.version, "site": repr(site), "tz": spec["timezone"], "datasets": [(v.id, v.sha256) for v in sets], "split": zoo.SPLIT,
                              "models": sorted((r.source, r.id, r.sha256) for r in regs.values()), "code": code_version()})
        with _lock:
            if key in _cache:
                return _cache[key]
            path = data_dir() / "cache" / f"platform_{key[:20]}.joblib"
            models = {k: load_artifact(r) for k, r in regs.items()}
            if path.exists():
                c = joblib.load(path)
            else:
                d = [load_dataset(s, v.id) for v in sets]
                c = studies.Context(site, d[0], spec["timezone"], pd.concat(d[1:]) if len(d) > 1 else None)
                for k, m in models.items():
                    p = m.predict(c.f)
                    c.f[f"pred_{k}"] = p
                    for lv, t in m.info["bands"].items():
                        lo, hi = zoo.interval(p, t, c.limit)
                        c.f[f"lo{lv}_{k}"], c.f[f"hi{lv}_{k}"] = np.where(c.f.lit, lo, 0), np.where(c.f.lit, hi, 0)
                    c.f.loc[~c.f.lit, f"pred_{k}"] = c.f.loc[~c.f.lit, f"pred_{k}"].where(c.f[f"pred_{k}"].isna(), 0.0)
                c.pairs, c._fits, c._out = c.f[zoo.paired(c.f)], {}, {}
                path.parent.mkdir(exist_ok=True)
                tmp = path.with_suffix(f".{threading.get_ident()}")
                joblib.dump(c, tmp)
                tmp.replace(path)
                for old in sorted(path.parent.glob("platform_*.joblib"), key=lambda x: -x.stat().st_mtime)[4:]:
                    old.unlink(missing_ok=True)
            w = Workspace(key, plant_id, spec["name"], spec, spec["timezone"], site, [dataset_view(v) for v in sets], c, models, {k: model_view(r) for k, r in regs.items()}, {k: m.info["bands"] for k, m in models.items()})
            for k, m in models.items():
                c._fits[(m.name, k, m.seed, (), False, ())] = m
            while len(_cache) >= 2:
                _cache.pop(next(iter(_cache)))
            _cache[key] = w
            return w


def rule_frame(w: Workspace, d: pd.DataFrame, source: str = "nsrdb", measured: pd.Series | None = None, level: str = "0.9") -> pd.DataFrame:
    """Columns that the shared event-grouping rule expects."""
    y = d.actual_ac_kw if measured is None else measured
    r = pd.DataFrame({"measured_kw": y, "expected_kw": d[f"pred_{source}"], "lo": d[f"lo{level}_{source}"], "hi": d[f"hi{level}_{source}"], "lit": d.elevation > 0}, index=d.index)
    r["comparable"] = r.measured_kw.notna() & r.expected_kw.notna()
    r["alertable"] = r.comparable & (r.expected_kw > 0.05 * w.site.ac_limit_kw) & r.lit
    low = (r.measured_kw < r.lo - 1e-9).astype(int)
    r["low"] = low.mask((r.lo <= 1e-9) & (r.measured_kw <= 1e-9), -1)
    return r


def group(r: pd.DataFrame, min_run: int = MIN_RUN) -> list[tuple[int, int, int]]:
    return ev.group_events(r, r.low, min_run)

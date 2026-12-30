"""Reading and writing series and snapshots."""
from __future__ import annotations

import gzip
import hashlib
import io

import pandas as pd
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from .db import Reading, Snapshot, WeatherRow, now

WCOLS = ["ghi", "dni", "dhi", "clearsky_ghi", "temp_air", "wind_speed"]


def _secs(ix) -> list[int]:
    return [int(x) for x in ix.as_unit("s").asi8]


def save_snapshot(s: Session, plant_id: int, kind: str, origin: str, source: str, df: pd.DataFrame, meta: dict, raw: bytes,
                  keep_raw: bool = True, retrieved_at: str | None = None) -> tuple[Snapshot, bool]:
    """Store a feed. The same bytes for the same plant are stored once. Returns (snapshot, created)."""
    digest = hashlib.sha256(raw + repr(sorted((meta.get("parse") or {}).items())).encode()).hexdigest()
    old = s.scalar(select(Snapshot).where(Snapshot.plant_id == plant_id, Snapshot.kind == kind, Snapshot.sha256 == digest))
    if old:
        return old, False
    minutes = int(df.minutes.iloc[0])
    ts = _secs(df.index)
    snap = Snapshot(plant_id=plant_id, kind=kind, origin=origin, source=source, sha256=digest, minutes=minutes, observed_start=ts[0],
                    observed_end=ts[-1] + minutes * 60, rows=len(df), retrieved_at=retrieved_at or now(), meta=meta,
                    raw_gz=gzip.compress(raw, mtime=0) if keep_raw else None)
    s.add(snap)
    s.flush()
    if kind == "meter":
        rows = [{"snapshot_id": snap.id, "ts": t, "minutes": minutes, "kw": float(k), "status": st, "source_row": int(r)}
                for t, k, st, r in zip(ts, df.kw, df.status, df.source_row)]
        s.execute(insert(Reading), rows)
    else:
        d = df.reindex(columns=WCOLS).astype(object).where(df.reindex(columns=WCOLS).notna(), None)
        rows = [dict(snapshot_id=snap.id, ts=t, minutes=minutes, **dict(zip(WCOLS, v))) for t, v in zip(ts, d.itertuples(index=False, name=None))]
        s.execute(insert(WeatherRow), rows)
    return snap, True


def load_series(s: Session, snap: Snapshot, start: int | None = None, end: int | None = None) -> pd.DataFrame:
    t = Reading if snap.kind == "meter" else WeatherRow
    q = select(t.__table__).where(t.snapshot_id == snap.id).order_by(t.ts)
    if start is not None:
        q = q.where(t.ts >= start)
    if end is not None:
        q = q.where(t.ts < end)
    df = pd.read_sql(q, s.connection())
    df.index = pd.DatetimeIndex(pd.to_datetime(df.pop("ts"), unit="s", utc=True)).as_unit("ns")
    df.index.name = None
    if snap.kind == "weather":
        df[WCOLS] = df[WCOLS].astype(float)
    return df.drop(columns="snapshot_id")


def pack_frame(f: pd.DataFrame) -> bytes:
    d = f.copy()
    d.insert(0, "ts", _secs(d.index))
    return gzip.compress(d.to_csv(index=False, float_format="%.6g").encode(), mtime=0)


def unpack_frame(b: bytes) -> pd.DataFrame:
    d = pd.read_csv(io.BytesIO(gzip.decompress(b)))
    d.index = pd.DatetimeIndex(pd.to_datetime(d.pop("ts"), unit="s", utc=True)).as_unit("ns")
    d.index.name = None
    return d

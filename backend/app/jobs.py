"""Background jobs with persistent status, logs, cancellation, retry and recovery after a restart."""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from .db import Job, now, session

log = logging.getLogger("solartrust.jobs")
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jobs")       # one at a time keeps memory low on a laptop
_cancel: set[str] = set()
_lock = threading.Lock()
HANDLERS: dict = {}


class Cancelled(Exception):
    pass


def handler(kind: str):
    def wrap(f):
        HANDLERS[kind] = f
        return f
    return wrap


class Progress:
    """Passed to handlers. Calling it records progress and raises Cancelled if the user stopped the job."""

    def __init__(self, job_id: str):
        self.id, self.last = job_id, (-1, "")

    def __call__(self, pct: float, stage: str, line: str | None = None):
        if self.id in _cancel:
            raise Cancelled
        if int(pct) == self.last[0] and stage == self.last[1] and not line:
            return
        self.last = (int(pct), stage)
        with session() as s:
            j = s.get(Job, self.id)
            j.progress, j.stage = int(min(max(pct, 0), 99)), stage[:200]
            j.log = [*j.log, f"{now()[11:19]} {line or stage}"][-400:]
            s.commit()


def submit(kind: str, title: str, params: dict, wait: bool = False) -> str:
    if kind not in HANDLERS:
        raise ValueError(f"Unknown job kind {kind}")
    with session() as s:
        j = Job(kind=kind, title=title[:200], params=params, log=[])
        s.add(j)
        s.commit()
        jid = j.id
    _run(jid) if wait else _pool.submit(_run, jid)
    return jid


def _run(jid: str) -> None:
    with session() as s:
        j = s.get(Job, jid)
        if j is None or j.status == "cancelled":
            return
        j.status, j.attempts, j.error, j.log = "running", j.attempts + 1, None, [*j.log, f"{now()[11:19]} Attempt {j.attempts + 1} started"]
        kind, params = j.kind, j.params
        s.commit()
    status, result, error = "succeeded", None, None
    try:
        result = HANDLERS[kind](params, Progress(jid))
    except Cancelled:
        status, error = "cancelled", "Stopped by the user."
    except Exception as e:  # job boundary: record and keep the worker alive
        log.exception("job %s failed", jid)
        status, error = "failed", (str(e) if isinstance(e, ValueError) or hasattr(e, "message") else "The job stopped unexpectedly. The details are in the server log.")[:500]
    _cancel.discard(jid)
    with session() as s:
        j = s.get(Job, jid)
        j.status, j.result, j.error, j.finished_at = status, result, error, now()
        j.progress, j.stage = (100, "Done") if status == "succeeded" else (j.progress, error[:200])
        j.log = [*j.log, f"{now()[11:19]} {status}"]
        s.commit()


def cancel(jid: str) -> bool:
    with _lock, session() as s:
        j = s.get(Job, jid)
        if j is None or j.status not in ("queued", "running"):
            return False
        if j.status == "queued":
            j.status, j.error, j.finished_at = "cancelled", "Stopped by the user.", now()
            s.commit()
        _cancel.add(jid)
        return True


def retry(jid: str) -> bool:
    with _lock, session() as s:
        j = s.get(Job, jid)
        if j is None or j.status not in ("failed", "cancelled"):
            return False
        j.status, j.progress, j.stage, j.error, j.finished_at = "queued", 0, "Queued", None, None
        _cancel.discard(jid)
        s.commit()
    _pool.submit(_run, jid)
    return True


def recover() -> int:
    """Jobs cut off by a restart are marked failed so that they can be retried."""
    n = 0
    with session() as s:
        for j in s.scalars(select(Job).where(Job.status.in_(["queued", "running"]))):
            j.status, j.error, j.finished_at, n = "failed", "The server stopped while this job was in progress. Retry it.", now(), n + 1
        s.commit()
    return n


def view(j: Job) -> dict:
    return {k: getattr(j, k) for k in ("id", "kind", "title", "status", "progress", "stage", "log", "result", "error", "attempts", "created_at", "finished_at")}

"""Where a result came from: data, code, settings and computer. And whether it still belongs to the current program."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
from functools import lru_cache
from importlib import metadata
from pathlib import Path

import numpy as np
import pandas as pd

from . import codehash, hourly, zoo
from .config import ROOT, case_dir, code_version

PROTOCOL = "2"
SCIENCE = ("hourly.py", "pipelines.py", "zoo.py", "nets.py", "evalstats.py", "studies.py", "studies_ext.py", "forecasting.py", "seqnets.py", "detectors.py", "multisite.py")
PACKAGES = ("numpy", "pandas", "scipy", "scikit-learn", "xgboost", "lightgbm", "catboost", "torch", "pvlib", "statsmodels", "river", "optuna")
STATUS = {"CURRENT": "Made by this program from this data", "REPRODUCED": "Repeated independently with the same numbers", "NUMERICALLY_DIFFERENT": "Repeated, with small numeric differences", "HISTORICAL": "Kept from an earlier protocol", "STALE_CODE": "The scientific code has changed since",
          "STALE_DATA": "The data has changed since", "INVALID_CHECKSUM": "The stored result was altered", "INCOMPLETE": "Its record of origin is incomplete", "FAILED": "The run failed"}
NEEDED = ("experiment_id", "run_id", "created_at_utc", "git_commit", "source_code_hash", "primary_dataset_sha256", "holdout_dataset_sha256", "configuration_hash", "protocol_version", "random_seeds", "dependency_versions", "runtime_seconds", "result_sha256")


def canonical(x) -> str:
    """One text for equal content: sorted keys, no spaces, no NaN."""
    def d(v):
        if isinstance(v, np.generic):
            return v.item()
        if isinstance(v, (set, tuple)):
            return sorted(v) if isinstance(v, set) else list(v)
        return str(v)
    return json.dumps(x, sort_keys=True, separators=(",", ":"), default=d, ensure_ascii=False)


def digest(x) -> str:
    return hashlib.sha256(x if isinstance(x, bytes) else canonical(x).encode()).hexdigest()


@lru_cache(maxsize=32)
def _file(path: str, mtime: int, size: int) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def file_sha(p: Path) -> str | None:
    if not p.exists():
        return None
    s = p.stat()
    return _file(str(p), s.st_mtime_ns, s.st_size)


def data_hashes() -> dict:
    d = case_dir()
    return {"primary_dataset_sha256": file_sha(d / hourly.PACKAGE), "holdout_dataset_sha256": file_sha(d / hourly.HOLDOUT), "blind_dataset_sha256": file_sha(d / hourly.BLIND)}


@lru_cache(maxsize=1)
def source_hash() -> str:
    """Hash of the scientific modules only, so that a change to a page does not make a result look outdated."""
    h = hashlib.sha256()
    for n in SCIENCE:
        p = Path(__file__).parent / n
        if p.exists():
            h.update(n.encode() + p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def experiment_hash(name: str) -> str | None:
    """Fingerprint of exactly the code that one experiment uses, so that a change elsewhere does not make it look outdated."""
    return codehash.current().digest(name)


def git() -> dict:
    def run(*a):
        try:
            return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, timeout=10, check=True).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None
    c = run("rev-parse", "HEAD")
    return {"git_commit": c or "not a git checkout", "git_dirty": None if c is None else bool(run("status", "--porcelain", "--", "backend/app", "scripts"))}


@lru_cache(maxsize=1)
def environment() -> dict:
    v = {}
    for p in PACKAGES:
        try:
            v[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            v[p] = None
    return {"python_version": platform.python_version(), "dependency_versions": v, "operating_system": f"{platform.system()} {platform.release()}", "cpu_information": f"{platform.machine()}, {os.cpu_count()} logical processors", "gpu_information": "none used", "thread_count": zoo.THREADS}


def frame_sha(f: pd.DataFrame) -> str:
    cols = [c for c in f.columns if f[c].dtype.kind in "fib"]
    return hashlib.sha256(pd.util.hash_pandas_object(f[cols].astype("float64").round(6), index=True).to_numpy().tobytes()).hexdigest()


def manifest(experiment: str, title: str, c, result, seconds: float, seeds, config: dict | None = None, status: str = "succeeded", code: str = "") -> dict:
    now = pd.Timestamp.now("UTC")
    cfg = {"experiment": experiment, "split": c.split, "exclusion": c.exclusion, "seeds": list(seeds), "defaults": zoo.DEFAULTS, "ac_limit_kw": c.limit, "site": repr(c.site), **(config or {})}
    period = lambda k: dict(zip(("from", "to"), c.split[k])) if k in c.split else {}
    return {"experiment_id": experiment, "experiment_name": title, "run_id": f"{now:%Y%m%dT%H%M%SZ}-{digest(cfg)[:8]}", "created_at_utc": now.isoformat(timespec="seconds"), **git(), "source_code_hash": source_hash(), "experiment_code_hash": experiment_hash(code), "program_version": code_version(), "dataset_version": "PVDAQ 2107, 2019-2023", **data_hashes(),
            "processed_dataset_sha256": frame_sha(c.f), "feature_schema_hash": digest({s: zoo.features(s, "hybrid") for s in ("ground", "nasa", "nsrdb")}), "configuration": cfg, "configuration_hash": digest(cfg), "protocol_version": PROTOCOL, "random_seeds": list(seeds),
            "training_period": period("train"), "validation_period": period("validation"), "calibration_period": period("calibration"), "test_period": period("test"), "holdout_period": period("unseen"), **environment(), "runtime_seconds": round(seconds, 1), "result_sha256": digest(result), "status": status}


def assess(record: dict | None) -> dict:
    """Is this stored result still the current one? A matching checksum alone never means that."""
    if not record or "result" not in record:
        return {"status": "FAILED", "reasons": ["There is no stored result."]}
    m = record.get("manifest")
    if not m:
        return {"status": "HISTORICAL", "reasons": ["Made under protocol 1, before full records of origin were kept."]}
    lack = [k for k in NEEDED if m.get(k) in (None, "")]
    if lack:
        return {"status": "INCOMPLETE", "reasons": ["Missing: " + ", ".join(lack)]}
    if m["result_sha256"] != digest(record["result"]):
        return {"status": "INVALID_CHECKSUM", "reasons": ["The numbers do not match the checksum written when the experiment ran."]}
    now = data_hashes()
    data = [k.split("_")[0] for k, v in now.items() if m.get(k) and v != m[k]]
    if data:
        return {"status": "STALE_DATA", "reasons": [f"The {', '.join(data)} dataset file is not the one that was used."]}
    own = m.get("experiment_code_hash")
    if (own != experiment_hash(record.get("experiment", ""))) if own else m["source_code_hash"] != source_hash():
        return {"status": "STALE_CODE", "reasons": ["The scientific code that this experiment uses changed after this run. The numbers may still be right; run it again to know."]}
    env = environment()["dependency_versions"]
    notes = [f"{k} {m['dependency_versions'].get(k)} then, {v} now" for k, v in env.items() if v and m["dependency_versions"].get(k) and v != m["dependency_versions"][k]]
    rep = record.get("reproduction")
    if rep and rep.get("result_sha256") == m["result_sha256"]:
        return {"status": "REPRODUCED" if rep["within_tolerance"] else "NUMERICALLY_DIFFERENT", "reasons": [rep["summary"], *notes]}
    return {"status": "CURRENT", "reasons": notes}


def compare(a, b, rtol: float = 1e-4, atol: float = 1e-5, skip=("seconds", "ms_per", "peak_mb", "runtime")) -> dict:
    """Numeric differences between two results. Timings are skipped because they depend on the computer."""
    n, diff = 0, []

    def walk(x, y, path):
        nonlocal n
        if any(s in path for s in skip):
            return
        if isinstance(x, dict) and isinstance(y, dict):
            for k in sorted(set(x) | set(y)):
                if k in x and k in y:
                    walk(x[k], y[k], f"{path}/{k}")
                else:
                    diff.append((f"{path}/{k}", x.get(k) if k in x else "missing", y.get(k) if k in y else "missing", None))
        elif isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
            for i, (p, q) in enumerate(zip(x, y)):
                walk(p, q, f"{path}/{i}")
        elif isinstance(x, (int, float)) and isinstance(y, (int, float)) and not isinstance(x, bool):
            n += 1
            if abs(x - y) > atol + rtol * abs(y):
                diff.append((path, x, y, abs(x - y)))
        else:
            n += 1
            if x != y:
                diff.append((path, str(x)[:80], str(y)[:80], None))
    walk(a, b, "")
    return {"values_compared": n, "different": len(diff), "largest": sorted(diff, key=lambda d: -(d[3] or 0))[:20]}

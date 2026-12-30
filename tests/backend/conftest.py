"""Shared test set-up.

The seeded database is expensive, so it is built once per test session, by a separate process, before any worker needs it. It is published with one
atomic rename. If building fails, every worker reports the real error from the log instead of waiting for a time limit.
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

WORKERS = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1"))
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "SOLARTRUST_THREADS"):     # no nested parallelism
    os.environ.setdefault(_v, str(max(1, min(4, (os.cpu_count() or 2) // WORKERS))))

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
SEED_TIMEOUT = float(os.environ.get("SOLARTRUST_TEST_SEED_TIMEOUT", "900"))


def build_seed(root: Path) -> None:
    """Runs in exactly one process. Writes seed/ or seed.failed, never something in between."""
    tmp, log = root / "seed.building", root / "seed.log"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    env = {**os.environ, "SOLARTRUST_DATA_DIR": str(tmp), "SOLARTRUST_OFFLINE": "1", "SOLARTRUST_THREADS": "4"}
    env.pop("PYTEST_CURRENT_TEST", None)
    with log.open("w", encoding="utf-8") as f:
        try:
            for a in (["-m", "alembic", "upgrade", "head"], ["-m", "app.seed"]):
                subprocess.run([sys.executable, *a], cwd=ROOT / "backend", env=env, stdout=f, stderr=subprocess.STDOUT, check=True, timeout=SEED_TIMEOUT)
            tmp.rename(root / "seed")
        except (subprocess.SubprocessError, OSError) as e:
            f.write(f"\n{type(e).__name__}: {e}\n")
            f.flush()
            (root / "seed.failed").write_text(log.read_text(encoding="utf-8", errors="replace")[-4000:], encoding="utf-8")


def shared_root(config) -> Path:
    base = Path(config._tmp_path_factory.getbasetemp())
    return base.parent if hasattr(config, "workerinput") else base


@pytest.fixture(scope="session")
def seeded_dir(request):
    root = shared_root(request.config)
    try:
        (root / "seed.lock").mkdir()                       # atomic on every file system: one worker builds, the others wait
    except FileExistsError:
        pass
    else:
        build_seed(root)
    end = time.monotonic() + SEED_TIMEOUT
    while time.monotonic() < end:
        if (root / "seed").exists():
            return root / "seed"
        if (root / "seed.failed").exists():
            pytest.fail("Preparing the test database failed:\n" + (root / "seed.failed").read_text(encoding="utf-8"), pytrace=False)
        time.sleep(.2)
    pytest.fail(f"The test database was not ready after {SEED_TIMEOUT:.0f} s. Raise SOLARTRUST_TEST_SEED_TIMEOUT or see {root / 'seed.log'}.", pytrace=False)


@pytest.fixture
def client(seeded_dir, tmp_path, monkeypatch):
    from app import db
    from fastapi.testclient import TestClient
    d = tmp_path / "data"
    shutil.copytree(seeded_dir, d)
    monkeypatch.setenv("SOLARTRUST_DATA_DIR", str(d))
    monkeypatch.setenv("SOLARTRUST_OFFLINE", "1")
    from app.main import app
    with TestClient(app) as c:
        yield c
    for e in db._engines.values():
        e.dispose()
    db._engines.clear()


@pytest.fixture
def finish():
    def f(client, rid, status="succeeded"):
        for _ in range(300):
            r = client.get(f"/api/v1/runs/{rid}").json()
            if r["status"] in ("succeeded", "failed"):
                assert r["status"] == status, r["error"]
                return r
            time.sleep(0.1)
        raise AssertionError("run did not finish")
    return f


SAMPLES = ROOT / "data/samples"

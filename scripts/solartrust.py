"""One entry point for running SolarTrust without Docker.

  python scripts/solartrust.py preflight   check this laptop and the packaged data
  python scripts/solartrust.py prepare     migrate the database and load the demo (safe to repeat)
  python scripts/solartrust.py start       prepare, then serve http://127.0.0.1:8000
  python scripts/solartrust.py start --offline   the same, with every outbound call refused
  python scripts/solartrust.py health      ask the running server for its status
  python scripts/solartrust.py verify      run every demonstration check on the running server
  python scripts/solartrust.py reset       remove demo scenarios and derived runs from the running server
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACK = ROOT / "backend"


def preflight(port: int, quiet: bool = False) -> bool:
    checks = [("Python 3.12", sys.version_info[:2] == (3, 12), sys.version.split()[0])]
    missing = [m for m in ("fastapi", "uvicorn", "sqlalchemy", "alembic", "pvlib", "sklearn", "xgboost", "statsmodels", "scipy", "openpyxl", "pandas", "reportlab", "httpx", "multipart") if importlib.util.find_spec(m) is None]
    checks.append(("Python packages", not missing, "missing: " + ", ".join(missing) if missing else "installed"))
    man = ROOT / "data/real/manifest.json"
    bad = ["manifest.json"] if not man.exists() else [k for k, v in json.loads(man.read_text(encoding="utf-8"))["files"].items()
                                                       if not (ROOT / k).exists() or hashlib.sha256((ROOT / k).read_bytes()).hexdigest() != v["sha256"]]
    checks.append(("Packaged data checksums", not bad, "bad: " + ", ".join(bad) if bad else "match the manifest"))
    pin = {ROOT / "data/verified/SolarTrust-Complete-2019-2022.zip": "8bb84a84c6b26efee9d0fb4cb0fbad1557f5e438dcdda99b7e07d87dea342c94"}
    wrong = [p.name for p, h in pin.items() if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != h]
    checks.append(("Verified four-source package", not wrong, "missing or changed: " + ", ".join(wrong) if wrong else "matches its pinned checksum"))
    static = Path(os.environ.get("SOLARTRUST_STATIC_DIR") or ROOT / "frontend/dist")
    checks.append(("Built interface", (static / "index.html").exists(), str(static)))
    with socket.socket() as s:
        busy = s.connect_ex(("127.0.0.1", port)) == 0
    checks.append((f"Port {port} is free", not busy, "in use; stop the other program or pass --port" if busy else "free"))
    if os.name == "nt":
        checks.append(("Folder path length", len(str(ROOT)) < 120, f"{len(str(ROOT))} characters (keep it under 120 on Windows)"))
    for name, ok, note in checks:
        if not quiet or not ok:
            print(f"{'PASS' if ok else 'FAIL'}  {name}: {note}")
    return all(ok for _, ok, _ in checks)


def prepare() -> None:
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACK, check=True)
    subprocess.run([sys.executable, "-m", "app.seed"], cwd=BACK, check=True)


def call(path: str, port: int, method: str = "GET") -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/api/v1{path}", method=method), timeout=20) as r:
            print(json.dumps(json.load(r), indent=2))
            return 0
    except urllib.error.HTTPError as e:
        print(e.read().decode())
    except urllib.error.URLError:
        print(f"No server is answering on port {port}. Start it first.")
    return 1


def open_when_ready(port: int) -> None:
    for _ in range(120):
        time.sleep(1)
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=3).close()
        except OSError:
            continue
        webbrowser.open(f"http://127.0.0.1:{port}/demo")
        return


def verify(port: int) -> int:
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(f"{base}/api/v1/system/demo-readiness", timeout=120) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        print(e.read().decode())
        return 1
    except urllib.error.URLError:
        print(f"No server is answering on port {port}. Start it first.")
        return 1
    for c in d["checks"]:
        print(f"{'PASS' if c['ok'] else 'FAIL'}  {c['check']}: {c['detail']}")
    pages = ["dashboard", "plants", "geospatial", "monitoring", "digital-twin", "forecasting", "fault-detection", "explainability", "financial", "degradation", "maintenance", "simulator", "research-lab", "copilot", "reports", "integrations", "demo"]
    bad = []
    for p in pages:
        try:
            with urllib.request.urlopen(f"{base}/{p}", timeout=20) as r:
                if "text/html" not in r.headers["content-type"]:
                    bad.append(p)
        except urllib.error.URLError:
            bad.append(p)
    print(f"{'FAIL' if bad else 'PASS'}  Page addresses: {', '.join(bad) if bad else f'{len(pages)} open directly'}")
    print("READY" if d["ready"] and not bad else "NOT READY")
    return 0 if d["ready"] and not bad else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["preflight", "prepare", "start", "health", "verify", "reset"])
    ap.add_argument("--port", type=int, default=int(os.environ.get("SOLARTRUST_PORT", "8000")))
    ap.add_argument("--host", default=os.environ.get("SOLARTRUST_HOST", "127.0.0.1"))
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--open", action="store_true", help="open the demonstration panel in the browser once the server answers")
    a = ap.parse_args()
    if a.command == "preflight":
        return 0 if preflight(a.port) else 1
    if a.command == "health":
        return call("/health", a.port)
    if a.command == "verify":
        return verify(a.port)
    if a.command == "reset":
        return call("/demo/reset", a.port, "POST")
    if a.offline:
        os.environ["SOLARTRUST_OFFLINE"] = "1"
    if a.command == "start" and not preflight(a.port, quiet=True):
        return 1
    prepare()
    if a.command == "start":
        print(f"SolarTrust: http://127.0.0.1:{a.port}   API docs: http://127.0.0.1:{a.port}/api/v1/docs   Stop with Ctrl+C", flush=True)
        os.chdir(BACK)
        sys.path.insert(0, str(BACK))
        import uvicorn
        if a.open:
            threading.Thread(target=open_when_ready, args=(a.port,), daemon=True).start()
        uvicorn.run("app.main:app", host=a.host, port=a.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())

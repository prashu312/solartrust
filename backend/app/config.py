from __future__ import annotations

import hashlib
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    p = Path(os.environ.get("SOLARTRUST_DATA_DIR") or ROOT / "var")
    p.mkdir(parents=True, exist_ok=True)
    return p


def case_dir() -> Path:
    return Path(os.environ.get("SOLARTRUST_CASE_DIR") or ROOT / "data")


def static_dir() -> Path:
    return Path(os.environ.get("SOLARTRUST_STATIC_DIR") or ROOT / "frontend" / "dist")


def code_version() -> str:
    from . import __version__
    h = hashlib.sha256()
    for p in sorted(Path(__file__).parent.glob("*.py")):
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return f"{__version__}+{h.hexdigest()[:10]}"


# Read-only inverter integration. Secrets stay on the server and are never returned by the API.
def inverter_url() -> str | None:
    return os.environ.get("SOLARTRUST_INVERTER_URL") or None


def inverter_token() -> str | None:
    return os.environ.get("SOLARTRUST_INVERTER_TOKEN") or None


def external_disabled() -> bool:
    """SOLARTRUST_OFFLINE=1 refuses all outbound calls, for proving offline operation."""
    return os.environ.get("SOLARTRUST_OFFLINE", "") in ("1", "true", "yes")

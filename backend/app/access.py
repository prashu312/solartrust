"""Optional roles for shared installations, and the audit trail. With no tokens set, the app is a single-user localhost tool."""
from __future__ import annotations

import hmac
import logging
import os

from .db import AuditLog, session

ROLES = {"administrator": "SOLARTRUST_ADMIN_TOKEN", "operator": "SOLARTRUST_OPERATOR_TOKEN", "researcher": "SOLARTRUST_RESEARCHER_TOKEN"}
OPEN = ("/api/v1/health",)
OPERATOR = ("/api/v1/anomalies", "/api/v1/maintenance", "/api/v1/forecasting", "/api/v1/digital-twin", "/api/v1/scenarios", "/api/v1/reports", "/api/v1/copilot", "/api/v1/plants", "/api/v1/runs", "/api/v1/integrations", "/api/v1/live-weather-check", "/api/v1/financial")
RESEARCHER = ("/api/v1/research", "/api/v1/experiments", "/api/v1/models/train", "/api/v1/explainability", "/api/v1/digital-twin", "/api/v1/scenarios", "/api/v1/copilot", "/api/v1/reports", "/api/v1/jobs", "/api/v1/runs", "/api/v1/anomalies/inject")


def role(request) -> str | None:
    tokens = {r: os.environ.get(v) for r, v in ROLES.items() if os.environ.get(v)}
    if not tokens or not request.url.path.startswith("/api/") or request.url.path in OPEN:
        return "local"
    given = request.headers.get("authorization", "").removeprefix("Bearer ").encode()
    return next((r for r, t in tokens.items() if hmac.compare_digest(given, t.encode())), None)


def allowed(r: str, method: str, path: str) -> bool:
    if r in ("local", "administrator") or method in ("GET", "HEAD"):
        return True
    return path.startswith(OPERATOR if r == "operator" else RESEARCHER)


def audit(r: str, method: str, path: str, status: int, rid: str) -> None:
    try:
        with session() as s:
            s.add(AuditLog(role=r, action=f"{method} {path}"[:200], status=status, request_id=rid))
            s.commit()
    except Exception:  # an audit problem must not break the request, but it must be visible
        logging.getLogger("solartrust").exception("audit entry failed")

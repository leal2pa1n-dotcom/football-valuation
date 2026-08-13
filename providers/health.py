"""
Provider health aggregation — the data behind the health panel (Phases 12/14).

Combines `provider_registry` (definition + last success/failure) with the
legacy `source_status` (health-check detail) into a single per-provider view,
plus a rollup summary. No network access — purely reads persisted status.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from db import models
from db.connection import get_session


def _iso(dt) -> str | None:
    if dt is None:
        return None
    if getattr(dt, "tzinfo", None) is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def provider_health_summary() -> dict:
    """Return {summary: {...}, providers: [...]} for the health panel.

    All ORM attribute values are extracted into plain dicts *inside* the session
    so nothing lazy-loads after it closes.
    """
    with get_session() as s:
        registry_rows = [
            {
                "name": r.name, "status": r.status, "type": r.type,
                "priority": r.priority, "enabled": r.enabled,
                "coverage": float(r.coverage) if r.coverage is not None else None,
                "last_success_at": _iso(r.last_success_at),
                "last_failure_at": _iso(r.last_failure_at),
                "failure_count": r.failure_count, "detail": r.detail,
            }
            for r in s.execute(select(models.ProviderRegistry)).scalars().all()
        ]
        # legacy source_status may carry a more recent health detail
        status_rows = {
            r.source: {"checked_at": _iso(r.checked_at), "content_hash": r.content_hash}
            for r in s.execute(select(models.SourceStatus)).scalars().all()
        }

    providers = []
    for r in registry_rows:
        legacy = status_rows.get(r["name"])
        providers.append({
            **r,
            "checked_at": legacy["checked_at"] if legacy else None,
            "content_hash": legacy["content_hash"] if legacy else None,
        })

    by_status = {"ACTIVE": 0, "DEGRADED": 0, "DISABLED": 0, "OTHER": 0}
    for p in providers:
        st = p["status"]
        if st == "ACTIVE":
            by_status["ACTIVE"] += 1
        elif st == "DEGRADED":
            by_status["DEGRADED"] += 1
        elif st in ("DISABLED", "BLOCKED", "CLOUDFLARE", "FORBIDDEN"):
            by_status["DISABLED"] += 1
        else:
            by_status["OTHER"] += 1

    return {
        "summary": {
            "total": len(providers),
            "enabled": sum(1 for p in providers if p["enabled"]),
            **by_status,
        },
        "providers": providers,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(provider_health_summary(), indent=2, ensure_ascii=False, default=str))

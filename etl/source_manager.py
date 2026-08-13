"""
Source manager — Cloudflare-aware data source health tracking + fallback.

States (per the ingestion design):
    AVAILABLE / RATE_LIMITED / FORBIDDEN / CLOUDFLARE_CHALLENGE /
    SERVER_ERROR / TIMEOUT / UNKNOWN

We NEVER bypass Cloudflare / CAPTCHA. When a source is blocked, we mark its
status, STOP requesting it, and fail over to the next source in its fallback
chain. The pipeline continues regardless of any single source being down.
"""

import hashlib

import httpx
from sqlalchemy import select

from db import models
from db.connection import get_session

# ── states ───────────────────────────────────────────────────────────────────
AVAILABLE = "AVAILABLE"
RATE_LIMITED = "RATE_LIMITED"
FORBIDDEN = "FORBIDDEN"
CLOUDFLARE_CHALLENGE = "CLOUDFLARE_CHALLENGE"
SERVER_ERROR = "SERVER_ERROR"
TIMEOUT = "TIMEOUT"
UNKNOWN = "UNKNOWN"

# ── Cloudflare detection ─────────────────────────────────────────────────────
_CLOUDFLARE_MARKERS = [
    "just a moment",
    "cloudflare",
    "performing security verification",
    "challenge-platform",
    "cf-chl",
    "attention required",
    "ray id",
]


def detect_cloudflare(status_code: int, body: str) -> bool:
    """Detect a Cloudflare challenge / block from a response."""
    text = (body or "").lower()
    if status_code == 403 and any(m in text for m in _CLOUDFLARE_MARKERS):
        return True
    if status_code == 503 and any(m in text for m in _CLOUDFLARE_MARKERS):
        return True
    return False


# ── health checks ────────────────────────────────────────────────────────────
def _check_http(url, headers=None, timeout=20):
    """Generic HTTP health check → (status, detail, body)."""
    try:
        resp = httpx.get(url, headers=headers or {}, timeout=timeout, follow_redirects=True)
        body = resp.text
        if detect_cloudflare(resp.status_code, body):
            return CLOUDFLARE_CHALLENGE, f"Cloudflare challenge on {url}", body
        if resp.status_code == 429:
            return RATE_LIMITED, f"HTTP 429 on {url}", body
        if resp.status_code == 403:
            return FORBIDDEN, f"HTTP 403 on {url}", body
        if resp.status_code >= 500:
            return SERVER_ERROR, f"HTTP {resp.status_code} on {url}", body
        if resp.status_code == 200:
            return AVAILABLE, "", body
        return UNKNOWN, f"HTTP {resp.status_code} on {url}", body
    except httpx.TimeoutException:
        return TIMEOUT, f"Timeout on {url}", ""
    except httpx.HTTPError as e:
        return UNKNOWN, str(e), ""


def _check_fpl():
    return _check_http(
        "https://fantasy.premierleague.com/api/bootstrap-static/",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
    )


def _check_statsbomb():
    return _check_http(
        "https://cdn.jsdelivr.net/gh/statsbomb/open-data@master/data/competitions.json"
    )


def _check_fbref():
    return _check_http(
        "https://fbref.com/en/comps/9/2025-2026/stats/2025-2026-Premier-League-Stats",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )


def _check_api_football():
    import config
    if not config.API_FOOTBALL_KEY:
        return UNKNOWN, "no API key", ""
    return _check_http(
        "https://v3.football.api-sports.io/leagues",
        headers={"x-apisports-key": config.API_FOOTBALL_KEY},
    )


def _check_sofascore():
    return _check_http(
        "https://api.sofascore.com/api/v1/unique-tournament/17/seasons",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )


def _check_fotmob():
    return _check_http(
        "https://www.fotmob.com/api/leagues?id=47",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )


# source registry: name → (health_check, fallback chain, required)
# SofaScore (403 WAF) and FotMob (404 API shut down) are OPTIONAL — the
# pipeline never depends on them. Core sources: fpl, statsbomb, fbref.
SOURCES = {
    "fpl":           {"check": _check_fpl,          "fallback": [],                  "required": True},
    "statsbomb":     {"check": _check_statsbomb,    "fallback": [],                  "required": True},
    "fbref":         {"check": _check_fbref,        "fallback": ["statsbomb", "fpl"], "required": False},
    "api_football":  {"check": _check_api_football, "fallback": ["fpl", "statsbomb"], "required": False},
    "sofascore":     {"check": _check_sofascore,    "fallback": ["statsbomb"],        "required": False},
    "fotmob":        {"check": _check_fotmob,       "fallback": ["statsbomb"],        "required": False},
}


def check_source(source: str):
    """Run a health check and persist the result."""
    if source not in SOURCES:
        return UNKNOWN, f"unknown source: {source}"
    status, detail, body = SOURCES[source]["check"]()
    content_hash = hashlib.sha256(body.encode()).hexdigest() if body else None
    mark_source(source, status, detail, content_hash)
    return status, detail


def mark_source(source: str, status: str, detail: str = "", content_hash: str = None):
    """Persist a source's status to source_status table."""
    with get_session() as session:
        row = session.execute(
            select(models.SourceStatus).where(models.SourceStatus.source == source)
        ).scalar_one_or_none()
        if not row:
            row = models.SourceStatus(source=source, status=status)
            session.add(row)
        row.status = status
        row.detail = detail
        if content_hash:
            row.content_hash = content_hash
        if status == AVAILABLE:
            row.retry_count = 0
        else:
            row.retry_count = (row.retry_count or 0) + 1
        session.commit()


def fallback_for(source: str) -> list:
    """Return the fallback chain for a source (empty if it has no alternatives)."""
    return SOURCES.get(source, {}).get("fallback", [])


def is_available(source: str) -> bool:
    """Check a source's persisted status (without a new network request)."""
    with get_session() as session:
        row = session.execute(
            select(models.SourceStatus).where(models.SourceStatus.source == source)
        ).scalar_one_or_none()
    return row is not None and row.status == AVAILABLE


def check_all():
    """Health-check all sources, returning a summary dict."""
    summary = {}
    for source in SOURCES:
        status, detail = check_source(source)
        summary[source] = status
        print(f"  {source:15s} → {status}  {detail[:60]}")
    return summary


if __name__ == "__main__":
    check_all()

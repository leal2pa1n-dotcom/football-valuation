"""
Provider endpoints — registry listing + health panel (Phase 12).
"""

from fastapi import APIRouter

from providers.health import provider_health_summary

router = APIRouter(prefix="/providers", tags=["providers"])


@router.get("")
def list_providers():
    """List all providers with their status / coverage / timestamps."""
    return provider_health_summary()["providers"]


@router.get("/health")
def providers_health():
    """Rollup + per-provider health for the panel."""
    return provider_health_summary()

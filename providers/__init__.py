"""Provider abstraction layer (Phase 3).

Rating Engine and Frontend depend only on this package — never on a concrete
adapter. Any provider can be disabled, replaced, or removed without touching
downstream code.
"""

from providers.base import CanonicalMetric, FootballDataProvider, RawSnapshot
from providers.ratelimiter import RateLimiter
from providers.registry import ProviderRegistry

__all__ = [
    "FootballDataProvider",
    "RawSnapshot",
    "CanonicalMetric",
    "RateLimiter",
    "ProviderRegistry",
]

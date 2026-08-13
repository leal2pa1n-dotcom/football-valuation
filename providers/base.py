"""
Provider abstraction — the contract every data source implements (spec §3).

    Provider → RawSnapshot → parse → CanonicalMetric → (CanonicalMapper) → DB

The Rating Engine and Frontend NEVER import a concrete adapter. They depend
only on `FootballDataProvider` and `CanonicalMetric`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass
class RawSnapshot:
    """A raw fetch from one provider, before parsing / identity resolution."""

    provider: str
    competition: str | None = None
    season: str | None = None
    dataset: str | None = None
    content_hash: str | None = None
    row_count: int = 0
    raw_payload: Any = None
    retrieved_at: datetime | None = None
    parser_version: str | None = None


@dataclass
class CanonicalMetric:
    """One canonical metric value (provider-agnostic `metric_name`)."""

    metric_name: str
    value: float | None
    source_provider: str
    source_type: str                # DIRECT/STATSBOMB_DERIVED/SELF_DERIVED/PROXY/ESTIMATED/MISSING
    player_ref: str | None = None   # provider native player id (preferred for identity)
    player_name: str | None = None  # fallback for name-based identity resolution
    player_id: int | None = None    # filled by the CanonicalMapper (Phase 8)
    calculation_version: str = "v1.0"
    confidence: float | None = None


class FootballDataProvider(ABC):
    """Uniform interface all data providers implement."""

    name: str = ""
    priority: int = 99
    type: str = "official_api"   # official_api/open_data/html_csv/unofficial_api/llm/static_import
    base_url: str = ""
    supported_metrics: list[str] = []
    supported_competitions: list[str] = []

    @abstractmethod
    def get_available_competitions(self) -> list[dict]:
        """Return [{id, name, country, ...}] for competitions this provider covers."""

    @abstractmethod
    def get_available_seasons(self, competition: dict) -> list[dict]:
        """Return [{id, label, start_year, end_year, ...}] for a competition."""

    @abstractmethod
    def fetch(self, competition: dict, season: dict, dataset: str | None = None) -> RawSnapshot:
        """Fetch raw data for (competition, season, dataset).

        MUST route the network request through the shared RateLimiter and store
        the raw payload in a RawSnapshot (content_hash set for incremental sync).
        """

    @abstractmethod
    def parse(self, raw: RawSnapshot) -> list[CanonicalMetric]:
        """Pure transform: RawSnapshot → list[CanonicalMetric]. No DB access."""

    def parse_players(self, raw: RawSnapshot) -> list[dict]:
        """Return per-player season context: [{player_ref, player_name, position,
        minutes, appearances, starts}]. Optional — providers without explicit
        player context return [].
        """
        return []

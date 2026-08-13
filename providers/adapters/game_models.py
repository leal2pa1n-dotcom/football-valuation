"""
FM + Sofifa static-import providers (Phase 10).

Game-ability data (FM CA/PA, EA FC overall/potential) comes from offline static
exports — FM community files and Sofifa CSV. These providers expose that data
through the standard Provider interface as canonical `ability` / `potential`
metrics, so the ability rating and the health panel treat them like any source.

The detailed per-attribute rows live in fm_attributes / sofifa_attributes (via
etl.import_fm / etl.import_sofifa); this adapter is the canonical-metric path.
"""

from __future__ import annotations

import csv

from providers.base import CanonicalMetric, FootballDataProvider, RawSnapshot
from rating.ability import normalize_ca, normalize_sofifa


class _StaticImportProvider(FootballDataProvider):
    """Shared base: reads a local CSV, no network (spec §5 — never bypass)."""

    type = "static_import"
    base_url = ""

    def __init__(self, file_path: str | None = None):
        self.file_path = file_path

    def get_available_competitions(self) -> list[dict]:
        return []

    def get_available_seasons(self, competition: dict) -> list[dict]:
        return []

    def _read_rows(self) -> list[dict]:
        if not self.file_path:
            return []
        with open(self.file_path, "r", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))


class FmProvider(_StaticImportProvider):
    name = "fm"
    priority = 10

    def fetch(self, competition: dict, season: dict, dataset: str | None = None) -> RawSnapshot:
        rows = self._read_rows()
        return RawSnapshot(
            provider=self.name,
            competition=competition.get("name") if competition else None,
            season=season.get("label") if season else None,
            dataset=dataset,
            row_count=len(rows),
            raw_payload=rows,
            parser_version="v1.0",
        )

    def parse(self, raw: RawSnapshot) -> list[CanonicalMetric]:
        metrics: list[CanonicalMetric] = []
        for row in raw.raw_payload or []:
            name = row.get("name") or row.get("姓名")
            if not name:
                continue
            ca = normalize_ca(row.get("ca") or row.get("CA"))
            pa = normalize_ca(row.get("pa") or row.get("PA"))
            for metric_name, val in (("ability", ca), ("potential", pa)):
                if val is not None:
                    metrics.append(CanonicalMetric(
                        metric_name=metric_name, value=val,
                        source_provider=self.name, source_type="DIRECT",
                        player_name=name,
                    ))
        return metrics


class SofifaProvider(_StaticImportProvider):
    name = "sofifa"
    priority = 10

    def fetch(self, competition: dict, season: dict, dataset: str | None = None) -> RawSnapshot:
        rows = self._read_rows()
        return RawSnapshot(
            provider=self.name,
            competition=competition.get("name") if competition else None,
            season=season.get("label") if season else None,
            dataset=dataset,
            row_count=len(rows),
            raw_payload=rows,
            parser_version="v1.0",
        )

    def parse(self, raw: RawSnapshot) -> list[CanonicalMetric]:
        metrics: list[CanonicalMetric] = []
        for row in raw.raw_payload or []:
            name = row.get("name")
            if not name:
                continue
            ov = normalize_sofifa(row.get("overall"))
            pt = normalize_sofifa(row.get("potential"))
            for metric_name, val in (("ability", ov), ("potential", pt)):
                if val is not None:
                    metrics.append(CanonicalMetric(
                        metric_name=metric_name, value=val,
                        source_provider=self.name, source_type="DIRECT",
                        player_name=name,
                    ))
        return metrics

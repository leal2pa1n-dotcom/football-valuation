"""
ProviderRegistry — central registration + status for all providers (spec §4).

In-memory registry of `FootballDataProvider` instances, backed by the
`provider_registry` table (Phase 2) for persistence. Provider definitions are
discovered from `config/data_sources.json`.
"""

from __future__ import annotations

import json
import os

from sqlalchemy import select

from db import models
from db.connection import get_session
from providers.base import FootballDataProvider

CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")


class ProviderRegistry:
    def __init__(self):
        self._providers: dict[str, FootballDataProvider] = {}

    # ── in-memory ────────────────────────────────────────────────────────────
    def register(self, provider: FootballDataProvider) -> FootballDataProvider:
        self._providers[provider.name] = provider
        return provider

    def get(self, name: str) -> FootballDataProvider | None:
        return self._providers.get(name)

    def names(self) -> list[str]:
        return list(self._providers)

    def all(self) -> list[FootballDataProvider]:
        return list(self._providers.values())

    def enabled(self) -> list[FootballDataProvider]:
        """Providers that are registered AND enabled AND (ACTIVE|DEGRADED)."""
        statuses = self.status_map()
        out = []
        for p in self._providers.values():
            row = statuses.get(p.name)
            if row and row["enabled"] and row["status"] in ("ACTIVE", "DEGRADED"):
                out.append(p)
        return out

    # ── persistence (provider_registry table) ────────────────────────────────
    def sync_from_config(self) -> int:
        """Upsert provider definitions from config/data_sources.json. Returns count."""
        path = os.path.join(CONFIG_DIR, "data_sources.json")
        with open(path, "r", encoding="utf-8") as f:
            cfg = json.load(f)["sources"]

        count = 0
        with get_session() as s:
            for name, meta in cfg.items():
                row = s.execute(
                    select(models.ProviderRegistry).where(models.ProviderRegistry.name == name)
                ).scalar_one_or_none()
                if not row:
                    row = models.ProviderRegistry(name=name, status="ACTIVE")
                    s.add(row)
                row.priority = meta.get("priority", 99)
                row.type = meta.get("type", "official_api")
                row.base_url = meta.get("base_url", "")
                row.enabled = meta.get("enabled", True)
                row.detail = meta.get("note", "")
                count += 1
            s.commit()
        return count

    def set_status(self, name: str, status: str, detail: str = "") -> None:
        with get_session() as s:
            row = s.execute(
                select(models.ProviderRegistry).where(models.ProviderRegistry.name == name)
            ).scalar_one_or_none()
            if not row:
                row = models.ProviderRegistry(name=name)
                s.add(row)
            row.status = status
            if detail:
                row.detail = detail
            s.commit()

    def status_map(self) -> dict:
        with get_session() as s:
            rows = s.execute(select(models.ProviderRegistry)).scalars().all()
            # build inside the `with` block — ORM attrs expire after close.
            return {
                r.name: {
                    "status": r.status,
                    "enabled": r.enabled,
                    "priority": r.priority,
                    "coverage": float(r.coverage) if r.coverage is not None else None,
                    "last_success_at": r.last_success_at,
                    "last_failure_at": r.last_failure_at,
                    "failure_count": r.failure_count,
                }
                for r in rows
            }

    def source_priority_order(self) -> list[str]:
        """Provider names ordered for source resolution (spec §3 / A1).

        Enabled ACTIVE/DEGRADED providers come first (ordered by `priority`
        ascending), then disabled/blocked providers — so the resolver always
        prefers the currently-available sources without hardcoding any list.
        """
        statuses = self.status_map()
        active: list[tuple] = []
        inactive: list[tuple] = []
        for name, meta in statuses.items():
            key = (meta.get("priority", 99), name)
            if meta.get("enabled") and meta.get("status") in ("ACTIVE", "DEGRADED"):
                active.append(key)
            else:
                inactive.append(key)
        active.sort()
        inactive.sort()
        return [n for _, n in active] + [n for _, n in inactive]


# Shared singleton for the app (adapters + scheduler import this).
registry = ProviderRegistry()

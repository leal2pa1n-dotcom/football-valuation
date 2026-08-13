"""
Canonical ingestion — Provider → RawSnapshot → CanonicalMetric → DB (spec §9/§42).

    fetch → persist raw_snapshot (skip if content_hash unchanged)
          → parse → resolve player identity → upsert canonical_metrics + player_seasons

This is the shared ingestion path every provider goes through. A provider's
`parse()` output is provider-agnostic `CanonicalMetric`s; identity resolution
here maps `player_ref` (provider native id) or `player_name` to `players.id`.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import select

from db import models
from db.connection import get_session
from providers.base import FootballDataProvider, RawSnapshot
from providers.mapper import resolve_identity


def stable_hash(data) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()


def _get_or_create_season(session, competition_name: str, season_label: str) -> int:
    comp = session.execute(
        select(models.Competition).where(models.Competition.name == competition_name)
    ).scalar_one_or_none()
    if not comp:
        comp = models.Competition(name=competition_name)
        session.add(comp)
        session.flush()

    season = session.execute(
        select(models.Season).where(
            models.Season.competition_id == comp.id,
            models.Season.label == season_label,
        )
    ).scalar_one_or_none()
    if not season:
        season = models.Season(competition_id=comp.id, label=season_label, active=True)
        session.add(season)
        session.flush()
    return season.id


def _resolve_player(session, provider: str, player_ref: str | None,
                    player_name: str | None) -> int | None:
    # CanonicalMapper.resolve_identity handles exact-id → name fallback and
    # records confidence / match_method on player_external_ids (Phase 8).
    res = resolve_identity(session, provider, player_ref, player_name)
    return res["player_id"] if res else None


def latest_content_hash(provider: str, competition: str, season: str, dataset: str) -> str | None:
    with get_session() as s:
        return s.execute(
            select(models.RawStat.content_hash)
            .where(
                models.RawStat.provider == provider,
                models.RawStat.competition == competition,
                models.RawStat.season == season,
                models.RawStat.dataset == dataset,
            )
            .order_by(models.RawStat.retrieved_at.desc())
            .limit(1)
        ).scalars().first()


def save_snapshot(snapshot: RawSnapshot, status: str = "PARSED") -> None:
    with get_session() as s:
        s.add(models.RawStat(
            provider=snapshot.provider,
            competition=snapshot.competition,
            season=snapshot.season,
            dataset=snapshot.dataset,
            content_hash=snapshot.content_hash,
            row_count=snapshot.row_count,
            status=status,
            parser_version=snapshot.parser_version,
            raw_payload=snapshot.raw_payload,
        ))
        s.commit()


def ingest_provider(provider: FootballDataProvider, competition, season,
                    dataset: str | None = None, force: bool = False) -> dict:
    """Fetch + parse + persist one provider. Returns summary dict."""
    comp_name = competition.get("name") if isinstance(competition, dict) else str(competition)
    season_label = season.get("label") if isinstance(season, dict) else str(season)

    raw = provider.fetch(competition, season, dataset)
    raw.content_hash = stable_hash(raw.raw_payload)

    # incremental sync: skip when content is unchanged (static sources)
    if not force:
        prev = latest_content_hash(provider.name, raw.competition, raw.season, raw.dataset)
        if prev is not None and prev == raw.content_hash:
            return {"provider": provider.name, "skipped": True, "reason": "content unchanged"}

    metrics = provider.parse(raw)
    player_rows = provider.parse_players(raw)

    with get_session() as s:
        season_id = _get_or_create_season(s, comp_name, season_label)

        # resolve player identity once per unique (ref, name)
        id_by_ref = {}
        for m in metrics:
            key = (m.player_ref, m.player_name)
            if key in id_by_ref:
                continue
            pid = _resolve_player(s, provider.name, m.player_ref, m.player_name)
            if pid is not None:
                id_by_ref[key] = pid

        n_metrics = 0
        seen_keys = set()
        for m in metrics:
            pid = id_by_ref.get((m.player_ref, m.player_name))
            if pid is None:
                continue
            # dedupe within this run (name-based resolution can map two source
            # players onto one internal player → would violate the unique key)
            mkey = (pid, season_id, m.metric_name, provider.name)
            if mkey in seen_keys:
                continue
            seen_keys.add(mkey)
            existing = s.execute(
                select(models.MetricProvenance).where(
                    models.MetricProvenance.player_id == pid,
                    models.MetricProvenance.season_id == season_id,
                    models.MetricProvenance.metric_name == m.metric_name,
                    models.MetricProvenance.source_provider == provider.name,
                )
            ).scalar_one_or_none()
            if existing:
                existing.value = m.value
                existing.source_type = m.source_type
            else:
                s.add(models.MetricProvenance(
                    player_id=pid, season_id=season_id, metric_name=m.metric_name,
                    value=m.value, source_provider=provider.name, source_type=m.source_type,
                    calculation_version=m.calculation_version, confidence=m.confidence,
                ))
            n_metrics += 1

        n_players = 0
        for pr in player_rows:
            pid = id_by_ref.get((pr.get("player_ref"), pr.get("player_name")))
            if pid is None:
                continue
            ps = s.execute(
                select(models.PlayerSeason).where(
                    models.PlayerSeason.player_id == pid,
                    models.PlayerSeason.season_id == season_id,
                )
            ).scalar_one_or_none()
            if not ps:
                ps = models.PlayerSeason(player_id=pid, season_id=season_id)
                s.add(ps)
            # only fill fields the provider actually supplies (never wipe a
            # previously-ingested source's values with None)
            for field in ("position", "minutes", "appearances", "starts"):
                val = pr.get(field)
                if val is not None:
                    setattr(ps, field, val)
            n_players += 1

        s.commit()

    save_snapshot(raw, status="PARSED")
    return {
        "provider": provider.name,
        "skipped": False,
        "metrics": n_metrics,
        "players": n_players,
    }

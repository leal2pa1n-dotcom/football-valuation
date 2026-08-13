"""
Canonical data loader — feed the Rating Engine from canonical_metrics (Phase 9).

Replaces the legacy player_stats read in pipeline.py: it resolves the best
source value per (player, season, metric) through CanonicalMapper, then pivots
the long table into one dict per player (the shape scoring.compute_ratings
consumes). The Rating Engine never touches player_stats or any provider.

  canonical_metrics (long, multi-source)
      → CanonicalMapper.resolve()  (source priority + conflict detection)
      → pivot to per-player dicts  (keys = canonical metric names)
      → scoring.compute_ratings()

Run:  python -m rating.canonical_loader --season 2025/26
"""

from __future__ import annotations

import argparse
import json

from sqlalchemy import select

from db import models
from db.connection import get_session
from providers.mapper import CanonicalMapper

# Minimum minutes to be reliably rated (10 full games). Players below this
# have too little data for stable per-90 rates.
MIN_MINUTES = 900


def load_players(season: str = "2025/26", min_minutes: int = MIN_MINUTES) -> list[dict]:
    """Resolve canonical metrics and return per-player dicts for scoring.

    Each dict: {id, full_name, position, date_of_birth, nationality, minutes,
                <canonical_metric_name>: value, ...}.
    """
    # Resolve best value per (player, season, metric) + refresh conflicts.
    mapper = CanonicalMapper()
    resolved = mapper.resolve(season=season)["resolved_map"]  # {(pid, sid, metric): {...}}

    with get_session() as s:
        season_id = s.execute(
            select(models.Season.id).where(models.Season.label == season)
        ).scalar_one_or_none()

        players: dict[int, dict] = {}
        for p in s.execute(select(models.Player)).scalars().all():
            players[p.id] = {
                "id": p.id,
                "full_name": p.full_name,
                "position": p.position,
                "date_of_birth": p.date_of_birth,
                "nationality": p.nationality,
                "minutes": None,
            }

        # season context (minutes / position) from player_seasons
        if season_id is not None:
            stmt = select(models.PlayerSeason).where(models.PlayerSeason.season_id == season_id)
            for ps in s.execute(stmt).scalars().all():
                if ps.player_id not in players:
                    continue
                players[ps.player_id]["minutes"] = ps.minutes
                if ps.position:
                    players[ps.player_id]["position"] = ps.position

    # pivot resolved metrics into the player dicts (canonical metric names as keys)
    for (pid, sid, metric), r in resolved.items():
        if sid != season_id or pid not in players:
            continue
        players[pid][metric] = r["value"]

    # filter to players with enough minutes, then materialize
    out = []
    for pid in players:
        p = players[pid]
        if p["minutes"] is None or p["minutes"] < min_minutes:
            continue
        out.append(p)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load canonical metrics for scoring.")
    parser.add_argument("--season", default="2025/26")
    parser.add_argument("--min-minutes", type=int, default=MIN_MINUTES)
    args = parser.parse_args()

    players = load_players(args.season, args.min_minutes)
    print(f"season={args.season} players={len(players)}")
    if players:
        sample = players[0]
        metric_keys = sorted(k for k in sample if k not in
                             {"id", "full_name", "position", "date_of_birth",
                              "nationality", "minutes"})
        print(f"sample player: {sample['full_name']} pos={sample['position']} "
              f"minutes={sample['minutes']}")
        print(f"metrics present ({len(metric_keys)}): {metric_keys}")

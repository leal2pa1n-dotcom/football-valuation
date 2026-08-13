"""
Compute ratings + market values for all players and persist to DB.

Run:  python -m rating.pipeline [--season 2025/26]
"""

import argparse
import json
from datetime import date

from sqlalchemy import select, delete

from db import models
from db.connection import get_session
from rating.scoring import compute_ratings
from rating.market_value import compute_market_value, age_from_dob
from rating.canonical_loader import load_players as load_players_canonical
from rating.ability import load_game_ability, ability_rating, potential_rating, base_potential, development_score

# player_stats columns used as model inputs
STAT_COLUMNS = [
    "goals", "xg", "shots", "shots_on_target",
    "assists", "xa", "key_passes",
    "progressive_passes", "progressive_carries",
    "tackles", "interceptions", "saves", "clean_sheets",
    "recoveries", "clearances_blocks_interceptions",
    "influence", "creativity", "threat",
    "pass_completion", "blocks", "clearances",
    "take_ons", "take_on_attempts", "pressures", "aerial_duels_won",
]

# Minimum minutes to be reliably rated (10 full games). Players below this
# have too little data for stable per-90 rates.
MIN_MINUTES = 900

# Rating config version (spec §31 — versioned so rating outputs are reproducible).
RATING_VERSION = "v1.0"


def _load_players(session, season):
    """Load players + stats for a season into a list of dicts."""
    rows = session.execute(
        select(models.Player, models.PlayerStats)
        .join(models.PlayerStats, models.PlayerStats.player_id == models.Player.id)
        .where(models.PlayerStats.season == season)
    ).all()

    players = []
    for player, stat in rows:
        if not stat.minutes or stat.minutes < MIN_MINUTES:
            continue  # insufficient playing time for a reliable rating
        p = {
            "id": player.id,
            "full_name": player.full_name,
            "position": player.position,
            "date_of_birth": player.date_of_birth,
            "nationality": player.nationality,
            "minutes": stat.minutes,
        }
        for col in STAT_COLUMNS:
            p[col] = getattr(stat, col)
        players.append(p)
    return players


def run_pipeline(season: str = "2025/26", league: str = "Premier League",
                 source: str = "canonical") -> dict:
    """Compute ratings and market values for a season. Returns summary.

    source="canonical" (default) reads resolved canonical_metrics; source="legacy"
    reads player_stats for before/after comparison during the Phase 9 cutover.
    """
    if source == "canonical":
        players = load_players_canonical(season)
        if not players:
            return {"players": 0}
        # ratings are computed from already-materialized player dicts
        with get_session() as session:
            return _persist_results(session, players, season, league)
    else:
        with get_session() as session:
            players = _load_players(session, season)
            if not players:
                return {"players": 0}
            return _persist_results(session, players, season, league)


def _persist_results(session, players, season: str, league: str) -> dict:
    """Compute ratings + market values from materialized players and persist."""
    ratings = compute_ratings(players)
    today = date.today()

    # Phase 10 — game ability/potential from FM/Sofifa (blended, 0-100)
    game_ability = load_game_ability({p["id"] for p in players})

    # B3 — season_id for derived_stats materialization
    season_id = session.execute(
        select(models.Season.id).where(models.Season.label == season)
    ).scalar_one_or_none()

    # Phase 11 — contract years remaining + club name per player (current club)
    contract_years_map = {}
    club_map = {}
    for pid, contract_end, club_name in session.execute(
        select(models.PlayerClubHistory.player_id, models.PlayerClubHistory.contract_end,
               models.Club.name)
        .join(models.Club, models.Club.id == models.PlayerClubHistory.club_id)
        .where(models.PlayerClubHistory.is_current.is_(True))
    ).all():
        if contract_end:
            contract_years_map[pid] = (contract_end - today).days / 365.0
        if club_name:
            club_map[pid] = club_name

    # clear previous dimension scores for this season (idempotent re-run)
    session.execute(delete(models.PlayerDimensionScore).where(
        models.PlayerDimensionScore.season == season
    ))
    if season_id is not None:
        session.execute(delete(models.DerivedStat).where(
            models.DerivedStat.season_id == season_id
        ))

    n_ratings = 0
    n_values = 0
    for p in players:
        pid = p["id"]
        r = ratings.get(pid)
        if not r or r["rating"] is None:
            continue

        age = age_from_dob(p.get("date_of_birth"))
        ga = game_ability.get(pid, {})
        ability_val = ability_rating(r["rating"], ga.get("ability"))
        base_potential_val = base_potential(ga.get("potential"))
        potential_val = development_score(base_potential_val, age)

        mv = compute_market_value({
            "rating": r["rating"], "ability": ability_val, "potential": potential_val,
            "age": age, "league": league, "position": r["position"],
            "contract_years": contract_years_map.get(pid),
            "nationality": p.get("nationality"),
            "minutes": p.get("minutes"),
            "club": club_map.get(pid),
        })

        # 1. dimension scores (8 columns + overall + coverage + confidence)
        dims = r["dimensions"]
        session.add(models.PlayerDimensionScore(
            player_id=pid,
            season=season,
            position=r["position"],
            scoring_score=dims.get("SCORING"),
            creating_score=dims.get("CREATING"),
            progression_score=dims.get("PROGRESSION"),
            ball_control_score=dims.get("BALL_CONTROL"),
            dribbling_score=dims.get("DRIBBLING"),
            defending_score=dims.get("DEFENDING"),
            pressing_proxy_score=dims.get("PRESSING_PROXY"),
            aerial_score=dims.get("AERIAL"),
            overall_score=r["rating"],
            data_coverage=r["coverage"],
            confidence=r["confidence"],
            ability_score=ability_val,
            potential_score=potential_val,
            base_potential_score=base_potential_val,
            calculation_version=RATING_VERSION,
        ))
        n_ratings += 1

        # B3 — materialize per-metric percentiles (feeds percentile bars)
        if season_id is not None:
            for metric, pct in r.get("percentiles", {}).items():
                if pct is not None:
                    session.add(models.DerivedStat(
                        player_id=pid, season_id=season_id,
                        metric_name=metric, percentile=pct,
                    ))

        # 2. model market value → player_market_values (provider=MODEL)
        existing = session.execute(
            select(models.PlayerMarketValue).where(
                models.PlayerMarketValue.player_id == pid,
                models.PlayerMarketValue.valuation_date == today,
                models.PlayerMarketValue.provider == "MODEL",
                models.PlayerMarketValue.valuation_type == "model_value",
            )
        ).scalar_one_or_none()
        if existing:
            existing.value_eur = mv["market_value_eur"]
        else:
            session.add(models.PlayerMarketValue(
                player_id=pid,
                valuation_date=today,
                provider="MODEL",
                valuation_type="model_value",
                value_eur=mv["market_value_eur"],
                currency="EUR",
            ))
        n_values += 1

    session.commit()
    return {"players": len(players), "dimension_scores": n_ratings, "model_values": n_values}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compute player ratings and market values.")
    parser.add_argument("--season", default="2025/26")
    parser.add_argument("--league", default="Premier League")
    parser.add_argument("--source", default="canonical", choices=["canonical", "legacy"],
                        help="read canonical_metrics (default) or legacy player_stats")
    args = parser.parse_args()

    result = run_pipeline(args.season, args.league, args.source)
    print(json.dumps(result, indent=2))

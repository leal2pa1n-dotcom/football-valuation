"""
Generate LLM valuations for all rated players using DeepSeek V4 Pro.

Loads players with dimension scores, batches them, asks DeepSeek to estimate
market values, and stores results in player_market_values (provider=DEEPSEEK).

Run:  python -m etl.generate_valuations [--max-players 30]
"""

import argparse
from datetime import date

from sqlalchemy import select

from db import models
from db.connection import get_session
from etl.deepseek import DeepSeekClient
from rating.market_value import age_from_dob

BATCH_SIZE = 25


def load_players(limit=None):
    """Load players with ratings into a list of dicts."""
    with get_session() as session:
        rows = session.execute(
            select(models.Player, models.PlayerDimensionScore)
            .join(models.PlayerDimensionScore,
                  models.PlayerDimensionScore.player_id == models.Player.id)
            .order_by(models.PlayerDimensionScore.overall_score.desc())
        ).all()

        players = []
        for p, d in rows:
            players.append({
                "id": p.id,
                "name": p.full_name,
                "position": d.position,
                "age": age_from_dob(p.date_of_birth),
                "rating": float(d.overall_score) if d.overall_score else None,
                "dimensions": {
                    "SCORING": float(d.scoring_score) if d.scoring_score else None,
                    "CREATING": float(d.creating_score) if d.creating_score else None,
                    "DEFENDING": float(d.defending_score) if d.defending_score else None,
                    "DRIBBLING": float(d.dribbling_score) if d.dribbling_score else None,
                },
            })
    if limit:
        players = players[:limit]
    return players


def already_valued_ids() -> set:
    """Player ids that already have a DEEPSEEK llm_value (any date)."""
    with get_session() as session:
        rows = session.execute(
            select(models.PlayerMarketValue.player_id)
            .where(
                models.PlayerMarketValue.provider == "DEEPSEEK",
                models.PlayerMarketValue.valuation_type == "llm_value",
            )
        ).all()
    return {r[0] for r in rows}


def generate(max_players=None, refresh: bool = False):
    client = DeepSeekClient()
    players = load_players(max_players)

    # Skip players that already have a DeepSeek valuation, unless --refresh.
    if not refresh:
        done = already_valued_ids()
        players = [p for p in players if p["id"] not in done]
        if not players:
            print("所有球员均已有 DeepSeek 估值（用 --refresh 强制重估）。")
            return 0

    today = date.today()

    total = 0
    for i in range(0, len(players), BATCH_SIZE):
        batch = players[i:i + BATCH_SIZE]
        print(f"  batch {i // BATCH_SIZE + 1}: {len(batch)} players…")
        estimates = client.batch_estimate(batch)

        with get_session() as session:
            for p in batch:
                value = estimates.get(p["id"])
                if not value:
                    continue
                existing = session.execute(
                    select(models.PlayerMarketValue).where(
                        models.PlayerMarketValue.player_id == p["id"],
                        models.PlayerMarketValue.valuation_date == today,
                        models.PlayerMarketValue.provider == "DEEPSEEK",
                        models.PlayerMarketValue.valuation_type == "llm_value",
                    )
                ).scalar_one_or_none()
                if existing:
                    existing.value_eur = value
                else:
                    session.add(models.PlayerMarketValue(
                        player_id=p["id"], valuation_date=today,
                        provider="DEEPSEEK", valuation_type="llm_value",
                        value_eur=value, currency="EUR",
                    ))
                total += 1
            session.commit()

    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-players", type=int, default=None)
    parser.add_argument("--refresh", action="store_true",
                        help="重新估算所有球员（含已有 DeepSeek 估值的）")
    args = parser.parse_args()
    n = generate(args.max_players, refresh=args.refresh)
    print(f"生成了 {n} 条 DeepSeek 估值")

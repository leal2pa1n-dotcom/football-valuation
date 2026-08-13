"""
Deduplicate players across sources — merge API-Football players into their
matching FPL players (by normalized name), preserving both external IDs.

This fixes the case where the initial ETL run created a separate player row
for each source instead of linking them via player_external_ids.

Run:  python -m etl.dedup
"""

from sqlalchemy import select, update, delete, func

from db import models
from db.connection import get_session
from etl.normalize import names_match


def merge_player(session, source_id: int, target_id: int):
    """Merge `source_id` into `target_id` across all related tables (bulk SQL)."""
    # 1. external IDs (keep both providers on the target)
    session.execute(update(models.PlayerIdentityMap)
                    .where(models.PlayerIdentityMap.player_id == source_id)
                    .values(player_id=target_id))

    # 2. club history — delete source rows that duplicate a target (club_id) row,
    #    then re-point the rest.
    dup_clubs = select(models.PlayerClubHistory.club_id).where(
        models.PlayerClubHistory.player_id == target_id
    )
    session.execute(delete(models.PlayerClubHistory).where(
        models.PlayerClubHistory.player_id == source_id,
        models.PlayerClubHistory.club_id.in_(dup_clubs),
    ))
    session.execute(update(models.PlayerClubHistory)
                    .where(models.PlayerClubHistory.player_id == source_id)
                    .values(player_id=target_id))

    # 3. stats (different seasons → no unique conflict)
    session.execute(update(models.PlayerStats)
                    .where(models.PlayerStats.player_id == source_id)
                    .values(player_id=target_id))

    # 4. market values
    session.execute(update(models.PlayerMarketValue)
                    .where(models.PlayerMarketValue.player_id == source_id)
                    .values(player_id=target_id))

    # 5. transfers
    session.execute(update(models.Transfer)
                    .where(models.Transfer.player_id == source_id)
                    .values(player_id=target_id))

    # 6. delete the duplicate player row
    session.execute(delete(models.Player).where(models.Player.id == source_id))


def dedupe_players() -> int:
    """Merge API-Football-only players into matching FPL players. Returns count."""
    with get_session() as session:
        # players that already have an fpl external id (the "canonical" targets)
        fpl_ids = session.execute(
            select(models.PlayerIdentityMap.player_id).where(models.PlayerIdentityMap.provider == "fpl")
        ).scalars().all()

        targets = session.execute(
            select(models.Player).where(models.Player.id.in_(fpl_ids))
        ).scalars().all()

        # players that have an api_football id but NOT fpl
        api_only = session.execute(
            select(models.Player).join(models.PlayerIdentityMap)
            .where(models.PlayerIdentityMap.provider == "api_football")
        ).scalars().unique().all()

        merged = 0
        for src in api_only:
            # skip if already has fpl id
            has_fpl = session.execute(
                select(models.PlayerIdentityMap.id).where(
                    models.PlayerIdentityMap.player_id == src.id,
                    models.PlayerIdentityMap.provider == "fpl",
                )
            ).scalar_one_or_none()
            if has_fpl:
                continue

            # find best target by name
            target = None
            for t in targets:
                if names_match(t.full_name, src.full_name):
                    target = t
                    break
            if target and target.id != src.id:
                merge_player(session, src.id, target.id)
                merged += 1

        session.commit()
        return merged


if __name__ == "__main__":
    n = dedupe_players()
    print(f"Merged {n} duplicate players.")

    with get_session() as session:
        total = session.execute(select(func.count()).select_from(models.Player)).scalar()
        both = session.execute(
            select(func.count()).select_from(
                select(models.PlayerIdentityMap.player_id)
                .group_by(models.PlayerIdentityMap.player_id)
                .having(func.count(func.distinct(models.PlayerIdentityMap.provider)) >= 2)
                .subquery()
            )
        ).scalar()
        print(f"Total players now: {total}")
        print(f"Players with multiple providers: {both}")

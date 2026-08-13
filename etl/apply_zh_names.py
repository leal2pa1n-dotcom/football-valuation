"""
Apply common Simplified Chinese names (简中常用名) to players.

Reads data/player_names_zh.json (curated mapping: English name → Chinese name),
matches against players.full_name using names_match, and sets players.name_zh.

Run:  python -m etl.apply_zh_names
"""

import json
import os

from sqlalchemy import select

from db import models
from db.connection import get_session
from etl.normalize import names_match


def load_mapping() -> list[tuple[str, str]]:
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data", "player_names_zh.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Flatten the club-grouped dict into a list of (en_name, zh_name)
    pairs = {}
    for club, players in data.items():
        for en, zh in players.items():
            pairs[en] = zh  # dict dedupes by English name
    # Sort by length descending so more specific names match first
    return sorted(pairs.items(), key=lambda kv: -len(kv[0]))


def apply_zh_names() -> int:
    mapping = load_mapping()
    applied = 0

    with get_session() as session:
        players = session.execute(select(models.Player)).scalars().all()

        for player in players:
            if player.name_zh:
                continue  # already set
            if not player.full_name:
                continue
            for en, zh in mapping:
                if names_match(player.full_name, en):
                    player.name_zh = zh
                    applied += 1
                    break

        session.commit()
    return applied


if __name__ == "__main__":
    n = apply_zh_names()
    print(f"Applied Chinese names to {n} players.")

    with get_session() as session:
        from sqlalchemy import func
        total = session.execute(select(func.count()).select_from(models.Player)).scalar()
        with_zh = session.execute(
            select(func.count()).select_from(models.Player).where(models.Player.name_zh.isnot(None))
        ).scalar()
        print(f"Players with Chinese name: {with_zh} / {total}")

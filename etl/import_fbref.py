"""
Import FBref CSV exports into player_stats.

FBref tables are downloaded manually (the site is Cloudflare-gated for bots but
browseable by humans). Each CSV has FBref's abbreviated column names; we map
them to our player_stats fields and upsert by player name + season.

Expected files under data/fbref/:
    shooting.csv, passing.csv, defense.csv, possession.csv, misc.csv

Run:  python -m etl.import_fbref --season "2025/26"
"""

import argparse
import csv
import os

from sqlalchemy import select

from db import models
from db.connection import get_session
from etl.normalize import names_match

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "fbref")

# Per-file column mapping: filename → {FBref column name: (player_stats field, is_pct)}.
# FBref uses "Prog" (progressive) in BOTH the passing and possession tables —
# per-file mapping disambiguates them. "Cmp%" appears under Total/Short/Medium/Long;
# we take the FIRST occurrence (Total).
FILE_COLUMN_MAPS = {
    "shooting": {
        "Sh": ("shots", False),
        "SoT": ("shots_on_target", False),
    },
    "passing": {
        "Cmp%": ("pass_completion", True),
        "Prog": ("progressive_passes", False),
    },
    "defense": {
        "Tkl": ("tackles", False),
        "Int": ("interceptions", False),
        "Blocks": ("blocks", False),
        "Clr": ("clearances", False),
    },
    "possession": {
        "Succ": ("take_ons", False),            # successful take-ons
        "Att": ("take_on_attempts", False),
        "Prog": ("progressive_carries", False),  # progressive carries
    },
    "misc": {
        "Recov": ("recoveries", False),
        "Aerial Duels Won": ("aerial_duels_won", False),
        "AerWon": ("aerial_duels_won", False),   # fallback alias
    },
}

TABLE_FILES = ["shooting", "passing", "defense", "possession", "misc"]


def _to_float(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (ValueError, TypeError):
        return None


def _find_player(session, name: str):
    if not name:
        return None
    rows = session.execute(
        select(models.Player.id, models.Player.full_name)
    ).all()
    for pid, full_name in rows:
        if names_match(full_name, name):
            return pid
    return None


def import_fbref(season: str) -> dict:
    stats = {"imported": 0, "no_match": 0, "skipped_files": 0}

    with get_session() as session:
        for table in TABLE_FILES:
            path = os.path.join(DATA_DIR, f"{table}.csv")
            if not os.path.exists(path):
                print(f"  [skip] {table}.csv not found")
                stats["skipped_files"] += 1
                continue

            col_map = FILE_COLUMN_MAPS[table]
            with open(path, "r", encoding="utf-8-sig") as f:
                reader = csv.reader(f)
                header = next(reader)
                # build column index (first occurrence of each target column)
                col_idx = {}
                for i, h in enumerate(header):
                    h = h.strip()
                    if h == "Player":
                        name_idx = i
                    if h in col_map and h not in col_idx:
                        col_idx[h] = i
                name_idx = next((i for i, h in enumerate(header) if h.strip() == "Player"), None)

                for row in reader:
                    if name_idx is None or name_idx >= len(row):
                        continue
                    name = row[name_idx].strip()
                    if not name:
                        continue

                    pid = _find_player(session, name)
                    if not pid:
                        stats["no_match"] += 1
                        print(f"  [no match] {name}")
                        continue

                    # find or create the player_stats row for this season
                    stat = session.execute(
                        select(models.PlayerStats).where(
                            models.PlayerStats.player_id == pid,
                            models.PlayerStats.season == season,
                        )
                    ).scalar_one_or_none()
                    if not stat:
                        stat = models.PlayerStats(player_id=pid, season=season)
                        session.add(stat)

                    # map columns by index
                    for fbref_col, idx in col_idx.items():
                        if idx < len(row):
                            field, _ = col_map[fbref_col]
                            val = _to_float(row[idx])
                            if val is not None:
                                setattr(stat, field, val)

                    stats["imported"] += 1

        session.commit()
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import FBref CSV stats.")
    parser.add_argument("--season", default="2025/26")
    args = parser.parse_args()
    result = import_fbref(args.season)
    print(f"\nImport result: {result}")
    print("After importing, re-run:  python -m rating.pipeline --season '2025/26'")

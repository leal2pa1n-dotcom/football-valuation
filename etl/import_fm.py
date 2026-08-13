"""
Import FM (Football Manager) attributes from a static CSV/Excel export (Phase 10).

FM community exports (爆棚) are offline files. The core columns are the player
name, CA (current ability 1-200), PA (potential ability 1-200), position, club,
edition, plus a set of 1-20 attribute columns split into technical / mental /
physical / goalkeeping buckets (stored as JSONB on fm_attributes).

Player resolution (reuses etl.importers.resolve_player):
  1. Chinese name (name_zh / 中文名) exact match
  2. normalized English name (names_match)

Run:  python -m etl.import_fm --file data/sample_fm.csv --edition FM2024
"""

from __future__ import annotations

import argparse
import csv
import re

from sqlalchemy import select

from db import models
from db.connection import get_session
from etl.importers import resolve_player
from rating.ability import normalize_fm_bucket

# Column names that are metadata, not attributes (lowercased, snake_cased).
META_COLUMNS = {
    "name", "姓名", "中文名", "name_zh", "player_name", "球员",
    "ca", "pa", "current_ability", "potential_ability",
    "position", "位置", "club", "俱乐部", "team", "球队",
    "edition", "age", "年龄", "nationality", "国籍",
    "value", "身价", "wage", "工资", "id", "uid",
}

# FM attribute name → category (snake_cased key).
TECHNICAL = {
    "corners", "crossing", "dribbling", "finishing", "first_touch",
    "free_kick_taking", "heading", "long_shots", "long_throws", "marking",
    "passing", "penalty_taking", "tackling", "technique",
}
MENTAL = {
    "aggression", "anticipation", "bravery", "composure", "concentration",
    "decisions", "determination", "flair", "leadership", "off_the_ball",
    "positioning", "teamwork", "vision", "work_rate",
}
PHYSICAL = {
    "acceleration", "agility", "balance", "jumping", "natural_fitness",
    "pace", "stamina", "strength",
}
GOALKEEPING = {
    "aerial_reach", "command_of_area", "communication", "eccentricity",
    "handling", "kicking", "one_on_ones", "reflexes", "rushing_out",
    "tendency_to_punch", "throwing",
}


def _norm_key(name: str) -> str:
    """Normalize a column name to a snake_case key for classification."""
    s = str(name).strip().lower()
    s = re.sub(r"[^a-z0-9一-鿿]+", "_", s).strip("_")
    return s


def classify_attribute(column: str) -> str | None:
    """Map an FM attribute column name → technical|mental|physical|goalkeeping."""
    k = _norm_key(column)
    if k in TECHNICAL:
        return "technical"
    if k in MENTAL:
        return "mental"
    if k in PHYSICAL:
        return "physical"
    if k in GOALKEEPING:
        return "goalkeeping"
    return None


def _is_meta(column: str) -> bool:
    k = _norm_key(column)
    return k in META_COLUMNS or column in META_COLUMNS


def _to_int(v) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(float(v))
    except (ValueError, TypeError):
        return None


def _rows_from_file(path: str) -> list[dict]:
    """Read CSV (or Excel if openpyxl installed) → list of row dicts."""
    if path.lower().endswith((".xlsx", ".xls")):
        try:
            import openpyxl
        except ImportError:
            raise SystemExit("openpyxl not installed — install it or export CSV.")
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        header = [str(c) if c is not None else "" for c in rows[0]]
        return [dict(zip(header, r)) for r in rows[1:]]

    with open(path, "r", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def import_fm(path: str, edition: str = "FM2024") -> dict:
    """Import FM attributes. Returns {imported, no_match, skipped}."""
    stats = {"imported": 0, "no_match": 0, "skipped": 0}

    with get_session() as session:
        for row in _rows_from_file(path):
            player_id = resolve_player(session, row, tm_id_column=None)
            if not player_id:
                stats["no_match"] += 1
                print(f"  [no match] {row.get('name') or row.get('中文名') or row}")
                continue

            ca = _to_int(row.get("ca") or row.get("CA") or row.get("current_ability"))
            pa = _to_int(row.get("pa") or row.get("PA") or row.get("potential_ability"))
            if ca is None and pa is None:
                stats["skipped"] += 1
                continue

            buckets = {"technical": {}, "mental": {}, "physical": {}, "goalkeeping": {}}
            for col, val in row.items():
                cat = classify_attribute(col)
                if cat is None:
                    continue
                n = _to_int(val)
                if n is not None:
                    buckets[cat][_norm_key(col)] = n

            # store empty buckets as None (JSONB cleaner)
            for k in list(buckets):
                if not buckets[k]:
                    buckets[k] = None

            # materialize 1-20 → 0-100 normalized attributes (spec §17/B3)
            normalized = {
                "technical": normalize_fm_bucket(buckets["technical"]),
                "mental": normalize_fm_bucket(buckets["mental"]),
                "physical": normalize_fm_bucket(buckets["physical"]),
                "goalkeeping": normalize_fm_bucket(buckets["goalkeeping"]),
            }

            existing = session.execute(
                select(models.FmAttribute).where(
                    models.FmAttribute.player_id == player_id,
                    models.FmAttribute.edition == edition,
                )
            ).scalar_one_or_none()

            if existing:
                existing.ca, existing.pa = ca, pa
                existing.position = row.get("position") or row.get("位置") or existing.position
                existing.club = row.get("club") or row.get("俱乐部") or existing.club
                existing.technical = buckets["technical"]
                existing.mental = buckets["mental"]
                existing.physical = buckets["physical"]
                existing.goalkeeping = buckets["goalkeeping"]
                existing.attributes_normalized = normalized
            else:
                session.add(models.FmAttribute(
                    player_id=player_id, edition=edition, ca=ca, pa=pa,
                    position=row.get("position") or row.get("位置"),
                    club=row.get("club") or row.get("俱乐部"),
                    technical=buckets["technical"], mental=buckets["mental"],
                    physical=buckets["physical"], goalkeeping=buckets["goalkeeping"],
                    attributes_normalized=normalized,
                ))
            stats["imported"] += 1

    return stats


def main():
    parser = argparse.ArgumentParser(description="Import FM attributes from CSV/Excel.")
    parser.add_argument("--file", required=True)
    parser.add_argument("--edition", default="FM2024")
    args = parser.parse_args()
    stats = import_fm(args.file, args.edition)
    print(f"\nFM import complete: {stats}")


if __name__ == "__main__":
    main()

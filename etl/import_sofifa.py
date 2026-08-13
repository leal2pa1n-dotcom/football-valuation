"""
Import Sofifa (EA FC) attributes from a static CSV export (Phase 10, optional).

Sofifa has no public API (Cloudflare-gated site); data is imported from a
manually exported CSV. Core columns: name, overall, potential, and the six face
stats (pace/shooting/passing/dribbling/defending/physical) plus optional
attacking/skill/movement/power/mentality. Any remaining numeric columns are kept
in the `attributes` JSONB for a full attribute set.

Player resolution reuses etl.importers.resolve_player.

Run:  python -m etl.import_sofifa --file data/sample_sofifa.csv --edition EAFC25
"""

from __future__ import annotations

import argparse
import csv
import re

from sqlalchemy import select

from db import models
from db.connection import get_session
from etl.importers import resolve_player

# Column name → sofifa_attributes column (snake_cased key).
FACE_COLUMNS = {
    "pace": "pace", "shooting": "shooting", "passing": "passing",
    "dribbling": "dribbling", "defending": "defending", "physical": "physical",
    "attacking": "attacking", "skill": "skill", "movement": "movement",
    "power": "power", "mentality": "mentality",
}
META_COLUMNS = {"name", "姓名", "name_zh", "age", "年龄", "overall", "potential",
                "nationality", "国籍", "club", "俱乐部", "edition", "position", "位置",
                "id", "sofifa_id", "photo"}


def _norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9一-鿿]+", "_", str(name).strip().lower()).strip("_")


def _to_int(v) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(float(v))
    except (ValueError, TypeError):
        return None


def import_sofifa(path: str, edition: str = "EAFC25") -> dict:
    stats = {"imported": 0, "no_match": 0, "skipped": 0}

    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        with get_session() as session:
            for row in reader:
                player_id = resolve_player(session, row, tm_id_column=None)
                if not player_id:
                    stats["no_match"] += 1
                    print(f"  [no match] {row.get('name') or row.get('姓名') or row}")
                    continue

                overall = _to_int(row.get("overall"))
                potential = _to_int(row.get("potential"))
                if overall is None and potential is None:
                    stats["skipped"] += 1
                    continue

                attrs = {}
                face = {}
                for col, val in row.items():
                    k = _norm_key(col)
                    if k in FACE_COLUMNS:
                        face[FACE_COLUMNS[k]] = _to_int(val)
                    elif k not in META_COLUMNS and col not in META_COLUMNS:
                        n = _to_int(val)
                        if n is not None:
                            attrs[k] = n

                existing = session.execute(
                    select(models.SofifaAttribute).where(
                        models.SofifaAttribute.player_id == player_id,
                        models.SofifaAttribute.edition == edition,
                    )
                ).scalar_one_or_none()

                if existing:
                    existing.overall, existing.potential = overall, potential
                    for fk, fv in face.items():
                        setattr(existing, fk, fv)
                    existing.attributes = attrs or None
                else:
                    session.add(models.SofifaAttribute(
                        player_id=player_id, edition=edition,
                        overall=overall, potential=potential,
                        attributes=attrs or None,
                        **face,
                    ))
                stats["imported"] += 1

    return stats


def main():
    parser = argparse.ArgumentParser(description="Import Sofifa attributes from CSV.")
    parser.add_argument("--file", required=True)
    parser.add_argument("--edition", default="EAFC25")
    args = parser.parse_args()
    stats = import_sofifa(args.file, args.edition)
    print(f"\nSofifa import complete: {stats}")


if __name__ == "__main__":
    main()

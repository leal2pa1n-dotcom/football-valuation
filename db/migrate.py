"""
Idempotent migration runner (PostgreSQL).

New tables are created by `init_db()` (SQLAlchemy `create_all`, which uses
CREATE TABLE IF NOT EXISTS). This module adds the idempotent migrations that
`create_all()` does NOT handle: table renames (A5) and column adds
(ALTER TABLE ... ADD COLUMN IF NOT EXISTS).

Run:  python -m db.migrate
"""

from sqlalchemy import text

from db.connection import engine, init_db

# Table renames (A5) — guarded so each runs once. Old table exists AND new table
# absent → rename (preserves data). Idempotent on re-run.
TABLE_RENAMES = [
    ("5.0",
     "DO $$ BEGIN "
     "IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='player_external_ids') "
     "AND NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='player_identity_map') THEN "
     "ALTER TABLE player_external_ids RENAME TO player_identity_map; END IF; END $$;"),
    ("5.0",
     "DO $$ BEGIN "
     "IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='canonical_metrics') "
     "AND NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='metric_provenance') THEN "
     "ALTER TABLE canonical_metrics RENAME TO metric_provenance; END IF; END $$;"),
    ("5.0",
     "DO $$ BEGIN "
     "IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='raw_snapshots') "
     "AND NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name='raw_stats') THEN "
     "ALTER TABLE raw_snapshots RENAME TO raw_stats; END IF; END $$;"),
]

# Column migrations (idempotent).
COLUMN_MIGRATIONS = [
    ("2.0", "ALTER TABLE player_identity_map ADD COLUMN IF NOT EXISTS provider_player_name VARCHAR(150)"),
    ("2.0", "ALTER TABLE player_identity_map ADD COLUMN IF NOT EXISTS confidence NUMERIC(5,4)"),
    ("2.0", "ALTER TABLE player_identity_map ADD COLUMN IF NOT EXISTS match_method VARCHAR(50)"),
    ("2.0", "ALTER TABLE player_identity_map ADD COLUMN IF NOT EXISTS verified BOOLEAN DEFAULT FALSE"),
    # Phase 10 — game-ability scores (FM CA/PA + Sofifa overall/potential → 0-100)
    ("10.0", "ALTER TABLE player_dimension_scores ADD COLUMN IF NOT EXISTS ability_score NUMERIC(5,2)"),
    ("10.0", "ALTER TABLE player_dimension_scores ADD COLUMN IF NOT EXISTS potential_score NUMERIC(5,2)"),
    # Phase 31/B3 — rating versioning + FM normalized attributes (materialized)
    ("31.0", "ALTER TABLE player_dimension_scores ADD COLUMN IF NOT EXISTS calculation_version VARCHAR(20)"),
    ("31.0", "ALTER TABLE fm_attributes ADD COLUMN IF NOT EXISTS attributes_normalized JSONB"),
    # Potential split (spec §18): preserve raw base potential separate from development score
    ("41.0", "ALTER TABLE player_dimension_scores ADD COLUMN IF NOT EXISTS base_potential_score NUMERIC(5,2)"),
    # League Registry (spec: LEAGUE_REGISTRY_SPEC.md) — richer competition model
    ("40.0", "ALTER TABLE competitions ADD COLUMN IF NOT EXISTS code VARCHAR(30)"),
    ("40.0", "ALTER TABLE competitions ADD COLUMN IF NOT EXISTS country_code VARCHAR(3)"),
    ("40.0", "ALTER TABLE competitions ADD COLUMN IF NOT EXISTS federation VARCHAR(80)"),
    ("40.0", "ALTER TABLE competitions ADD COLUMN IF NOT EXISTS pyramid_level INTEGER"),
    ("40.0", "ALTER TABLE competitions ADD COLUMN IF NOT EXISTS gender VARCHAR(10)"),
    ("40.0", "ALTER TABLE competitions ADD COLUMN IF NOT EXISTS coverage_priority VARCHAR(1)"),
    ("40.0", "ALTER TABLE competitions ADD COLUMN IF NOT EXISTS required_metrics INTEGER"),
    ("40.0", "ALTER TABLE competitions ADD COLUMN IF NOT EXISTS status VARCHAR(20)"),
    ("40.0", "CREATE UNIQUE INDEX IF NOT EXISTS idx_competition_code ON competitions(code) WHERE code IS NOT NULL"),
]


def migrate() -> int:
    """Rename tables → create new tables → apply column migrations. Returns count."""
    applied = 0
    with engine.begin() as conn:
        for _version, stmt in TABLE_RENAMES:
            conn.execute(text(stmt))
            applied += 1

    init_db()  # create_all — now under the new names (checkfirst=True)

    with engine.begin() as conn:
        for _version, stmt in COLUMN_MIGRATIONS:
            conn.execute(text(stmt))
            applied += 1
    print(f"migrate: applied {applied} migration(s).")
    return applied


if __name__ == "__main__":
    migrate()

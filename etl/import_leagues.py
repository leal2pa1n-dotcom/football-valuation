"""
Batch multi-league import from the League Registry (config/leagues.json).

The registry is self-maintained — each competition has a stable `code`
(e.g. ENG_NL_1) plus a `providers` map. Providers fill it, never define it.

Run:
    python -m etl.import_leagues --country ENG --season 2024
    python -m etl.import_leagues --level 1 --season 2024 --limit 3
    python -m etl.import_leagues --code ENG_PL_1 --season 2024 --stats
    python -m etl.import_leagues --priority A --season 2024
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select

from db import models
from db.connection import get_session
from etl.runner import ETLLoader

CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")


def load_catalog() -> list[dict]:
    with open(os.path.join(CONFIG_DIR, "leagues.json"), "r", encoding="utf-8") as f:
        return json.load(f)["leagues"]


def upsert_competition(lg: dict) -> int:
    """Upsert the registry competition (keyed by `code`) + provider mapping."""
    with get_session() as s:
        comp = s.execute(
            select(models.Competition).where(models.Competition.code == lg["code"])
        ).scalar_one_or_none()
        if not comp:
            comp = models.Competition(name=lg["official_name"], code=lg["code"])
            s.add(comp)
            s.flush()
        comp.code = lg["code"]
        comp.name = lg["official_name"]
        comp.short_name = lg["official_name"]
        comp.country_code = lg["country_code"]
        comp.pyramid_level = lg["pyramid_level"]
        comp.coverage_priority = lg["coverage_priority"]
        comp.status = lg.get("status", "active")
        for provider, pid in lg.get("providers", {}).items():
            ext = s.execute(
                select(models.CompetitionExternalId).where(
                    models.CompetitionExternalId.provider == provider,
                    models.CompetitionExternalId.provider_competition_id == str(pid),
                )
            ).scalar_one_or_none()
            if not ext:
                s.add(models.CompetitionExternalId(
                    competition_id=comp.id, provider=provider,
                    provider_competition_id=str(pid),
                ))
        s.commit()
        return comp.id


def _is_imported(code: str) -> bool:
    with get_session() as s:
        comp = s.execute(
            select(models.Competition).where(models.Competition.code == code)
        ).scalar_one_or_none()
        return bool(comp and comp.status == "imported")


def _mark_imported(code: str) -> None:
    with get_session() as s:
        comp = s.execute(
            select(models.Competition).where(models.Competition.code == code)
        ).scalar_one_or_none()
        if comp:
            comp.status = "imported"
            s.commit()


def main():
    parser = argparse.ArgumentParser(description="Batch multi-league import from the League Registry.")
    parser.add_argument("--country", help="filter by ISO country code (e.g. ENG)")
    parser.add_argument("--level", type=int, help="filter by pyramid level (1-5)")
    parser.add_argument("--priority", help="filter by coverage priority (A/B/C)")
    parser.add_argument("--code", help="import a single competition code")
    parser.add_argument("--season", default="2024", help="season start year (API-Football free: 2022-2024)")
    parser.add_argument("--stats", action="store_true", help="also fetch per-player statistics (expensive)")
    parser.add_argument("--limit", type=int, help="max competitions to import")
    parser.add_argument("--skip-imported", action="store_true",
                        help="skip competitions already imported (status='imported') — for day-by-day runs")
    args = parser.parse_args()

    leagues = [l for l in load_catalog()
               if (not args.country or l["country_code"] == args.country.upper())
               and (not args.level or l["pyramid_level"] == args.level)
               and (not args.priority or l["coverage_priority"] == args.priority.upper())
               and (not args.code or l["code"] == args.code)]
    if args.limit:
        leagues = leagues[: args.limit]

    print(f"Importing {len(leagues)} competition(s) for season {args.season}"
          f"{' (with player stats)' if args.stats else ' (rosters only)'}\n")

    total = {"competition": 0, "clubs": 0, "players": 0, "player_stats": 0, "club_history": 0}
    for i, lg in enumerate(leagues, 1):
        api_id = (lg.get("providers") or {}).get("api_football")
        print(f"[{i}/{len(leagues)}] {lg['code']}  {lg['official_name']} "
              f"({lg['country_code']}, L{lg['pyramid_level']}, {lg['coverage_priority']})"
              f"{'  ⚠ verify id' if lg.get('verify') else ''}")
        if api_id is None:
            print("  ✗ no api_football id — skipped")
            continue
        if args.skip_imported and _is_imported(lg["code"]):
            print("  · already imported — skipped (--skip-imported)")
            continue
        try:
            cid = upsert_competition(lg)
            total["competition"] += 1
        except Exception as e:
            print(f"  ✗ competition upsert failed: {str(e)[:120]}")
            continue

        loader = ETLLoader()
        loader.league_id = api_id
        loader.season = args.season
        loader.competition_code = lg["code"]
        loader.competition_meta = {
            "country_code": lg["country_code"], "pyramid_level": lg["pyramid_level"],
            "coverage_priority": lg["coverage_priority"], "status": lg.get("status", "active"),
        }
        try:
            r = loader.run(full=args.stats)
            for k in ("clubs", "players", "player_stats", "club_history"):
                total[k] += r.get(k, 0)
            if r.get("players", 0) > 0:
                _mark_imported(lg["code"])
            print(f"  → {r}")
        except Exception as e:
            print(f"  ✗ {type(e).__name__}: {str(e)[:140]}")
        time.sleep(2)

    print(f"\nTOTAL: {total}")


if __name__ == "__main__":
    main()

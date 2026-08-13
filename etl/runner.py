"""
ETL orchestration — fetch from API-Football and load into PostgreSQL.

Flow:
    1. upsert competition (Premier League)
    2. upsert clubs (teams) + club_external_ids
    3. upsert players (squad per club) + player_external_ids
    4. upsert player_club_history (current membership)
    5. upsert player_stats (per player, per season)

The upsert pattern relies on player_external_ids to resolve a player to our
internal id regardless of provider ID changes.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

import config
from db import models
from db.connection import get_session
from etl.api_football import (
    APIFootballClient, extract_player_profile, extract_player_stats,
)
from etl.normalize import names_match

PROVIDER = "api_football"


class ETLLoader:
    def __init__(self, api_key: str = None):
        self.client = APIFootballClient(api_key)
        self.league_id = config.PREMIER_LEAGUE_ID
        self.season = config.DEFAULT_SEASON
        # League Registry (spec) — optional stable code + profile. When set,
        # the competition is keyed by `code` (NOT the provider league id).
        self.competition_code = None
        self.competition_meta = None

    def run(self, full: bool = False) -> dict:
        """Run the full ETL pipeline. Returns summary counts."""
        summary = {
            "competition": 0, "clubs": 0, "players": 0,
            "player_stats": 0, "club_history": 0,
        }

        # 1. competition
        with get_session() as session:
            summary["competition"] = self._upsert_competition(session)

        # 2. clubs
        clubs = self.client.get_teams(self.league_id, self.season)
        with get_session() as session:
            for team in clubs:
                self._upsert_club(session, team)
            summary["clubs"] = len(clubs)

        # 3 & 4 & 5. players, history, stats (per club)
        for team in clubs:
            team_id = team["team"]["id"]
            squad = self.client.get_squad(team_id, self.season)
            with get_session() as session:
                club = self._find_club_by_ext(session, team_id)
                for entry in squad:
                    player = entry["player"]
                    p_id = self._upsert_player(session, player)
                    if p_id:
                        summary["players"] += 1
                    # club history (current membership)
                    if club:
                        self._upsert_club_history(session, p_id, club.id, player)
                        summary["club_history"] += 1
                    # stats — need full player record (id + season)
                    if full and p_id:
                        stats_ok = self._upsert_player_stats(session, player["id"], p_id)
                        if stats_ok:
                            summary["player_stats"] += 1

        return summary

    # ── upserts ──────────────────────────────────────────────────────────────
    def _upsert_competition(self, session: Session) -> int:
        leagues = self.client.get_leagues(self.league_id)
        if not leagues:
            return 0
        league = leagues[0]["league"]

        # League Registry: key by stable `code` when provided (never the provider id)
        if self.competition_code:
            comp = session.execute(
                select(models.Competition).where(models.Competition.code == self.competition_code)
            ).scalar_one_or_none()
        else:
            comp = session.execute(
                select(models.Competition).where(models.Competition.id == self.league_id)
            ).scalar_one_or_none()

        if not comp:
            comp = models.Competition(name=league.get("name"))
            if self.competition_code:
                comp.code = self.competition_code
            session.add(comp)
            session.flush()

        comp.name = league.get("name")
        comp.short_name = league.get("name")
        comp.country = league.get("country")
        comp.type = league.get("type")
        comp.logo_url = league.get("logo")
        meta = self.competition_meta or {}
        if meta.get("country_code"):
            comp.country_code = meta["country_code"]
        if meta.get("pyramid_level") is not None:
            comp.pyramid_level = meta["pyramid_level"]
        if meta.get("coverage_priority"):
            comp.coverage_priority = meta["coverage_priority"]
        if meta.get("status"):
            comp.status = meta["status"]
        session.flush()
        return 1

    def _upsert_club(self, session: Session, team_entry: dict):
        team = team_entry["team"]
        club = self._find_club_by_ext(session, team["id"])
        if not club:
            # Dedup by name (match an existing club from another source, e.g. FPL)
            club = session.execute(
                select(models.Club).where(models.Club.name == team["name"])
            ).scalar_one_or_none()
        if not club:
            club = models.Club(name=team["name"])
            session.add(club)
            session.flush()
        club.name = team.get("name")
        club.country = team.get("country")
        club.founded_year = team.get("founded")
        club.logo_url = team.get("logo")
        # external id
        ext = session.execute(
            select(models.ClubExternalId).where(
                models.ClubExternalId.provider == PROVIDER,
                models.ClubExternalId.provider_club_id == str(team["id"]),
            )
        ).scalar_one_or_none()
        if not ext:
            session.add(models.ClubExternalId(
                club_id=club.id, provider=PROVIDER, provider_club_id=str(team["id"])
            ))
        session.flush()

    def _upsert_player(self, session: Session, player: dict) -> int:
        ext = session.execute(
            select(models.PlayerIdentityMap).where(
                models.PlayerIdentityMap.provider == PROVIDER,
                models.PlayerIdentityMap.provider_player_id == str(player["id"]),
            )
        ).scalar_one_or_none()

        profile = extract_player_profile(player)

        if ext:
            pl = session.get(models.Player, ext.player_id)
        else:
            # Dedup by name + birth date + nationality (cross-source matching)
            pl = self._find_player_by_name(
                session, player.get("name", ""),
                date_of_birth=profile.get("date_of_birth"),
                nationality=profile.get("nationality"),
            )
            if not pl:
                pl = models.Player(full_name=player.get("name", ""))
                session.add(pl)
                session.flush()
            session.add(models.PlayerIdentityMap(
                player_id=pl.id, provider=PROVIDER,
                provider_player_id=str(player["id"]),
            ))

        for k, v in profile.items():
            if v is not None and v != "":
                setattr(pl, k, v)
        session.flush()
        return pl.id

    def _upsert_club_history(self, session: Session, player_id: int, club_id: int, player: dict):
        # mark prior rows not-current, then upsert current row
        existing = session.execute(
            select(models.PlayerClubHistory).where(
                models.PlayerClubHistory.player_id == player_id,
                models.PlayerClubHistory.club_id == club_id,
            )
        ).scalar_one_or_none()
        if not existing:
            existing = models.PlayerClubHistory(player_id=player_id, club_id=club_id)
            session.add(existing)
        existing.is_current = True
        existing.shirt_number = player.get("number") or None
        session.flush()

    def _upsert_player_stats(self, session: Session, api_player_id: int, internal_id: int) -> bool:
        data = self.client.get_player(api_player_id, self.season)
        if not data:
            return False
        stats = extract_player_stats(data[0], self.season, competition_id=self.league_id)
        if not stats:
            return False

        club_id = self._resolve_club(session, stats.get("club_id"), stats.get("club_name"))
        comp_id = stats.get("competition_id")

        row = session.execute(
            select(models.PlayerStats).where(
                models.PlayerStats.player_id == internal_id,
                models.PlayerStats.competition_id == comp_id,
                models.PlayerStats.season == self.season,
            )
        ).scalar_one_or_none()
        if not row:
            row = models.PlayerStats(player_id=internal_id, season=self.season)
            session.add(row)

        row.club_id = club_id
        row.competition_id = comp_id
        for f in ["appearances", "minutes", "goals", "assists", "shots",
                  "shots_on_target", "key_passes", "tackles", "interceptions",
                  "progressive_passes", "duels_won"]:
            v = stats.get(f)
            if v is not None:
                setattr(row, f, v)
        if stats.get("rating") is not None:
            row.rating = stats["rating"]
        session.flush()
        return True

    # ── helpers ──────────────────────────────────────────────────────────────
    def _find_player_by_name(self, session: Session, name: str,
                             date_of_birth=None, nationality=None):
        """
        Find an existing player by normalized name, disambiguating with
        birth date and nationality when multiple name matches exist.
        """
        if not name:
            return None
        rows = session.execute(
            select(models.Player.id, models.Player.full_name,
                   models.Player.date_of_birth, models.Player.nationality)
        ).all()

        matches = [r for r in rows if names_match(r.full_name, name)]
        if not matches:
            return None
        if len(matches) == 1:
            return session.get(models.Player, matches[0].id)

        # Disambiguate: birth date first (strong signal), then nationality.
        if date_of_birth:
            for m in matches:
                if m.date_of_birth and str(m.date_of_birth)[:10] == str(date_of_birth)[:10]:
                    return session.get(models.Player, m.id)
        if nationality:
            for m in matches:
                if m.nationality and m.nationality.lower() == str(nationality).lower():
                    return session.get(models.Player, m.id)
        # Fallback: first (ambiguous) match.
        return session.get(models.Player, matches[0].id)

    def _find_club_by_ext(self, session: Session, ext_id: int):
        return session.execute(
            select(models.Club).join(models.ClubExternalId).where(
                models.ClubExternalId.provider == PROVIDER,
                models.ClubExternalId.provider_club_id == str(ext_id),
            )
        ).scalar_one_or_none()

    def _resolve_club(self, session: Session, ext_id, name):
        if ext_id:
            club = self._find_club_by_ext(session, ext_id)
            if club:
                return club.id
        if name:
            club = session.execute(
                select(models.Club).where(models.Club.name == name)
            ).scalar_one_or_none()
            if club:
                return club.id
        return None


def run_etl(full: bool = False):
    loader = ETLLoader()
    return loader.run(full=full)


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Run the football valuation ETL.")
    parser.add_argument("--full", action="store_true",
                        help="Include per-player statistics (slower, more API calls)")
    parser.add_argument("--season", default=config.DEFAULT_SEASON,
                        help="Season (start year), e.g. 2025")
    args = parser.parse_args()

    loader = ETLLoader()
    loader.season = args.season
    result = loader.run(full=args.full)
    print(json.dumps(result, indent=2))

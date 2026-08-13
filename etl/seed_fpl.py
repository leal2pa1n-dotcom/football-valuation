"""
Seed the PostgreSQL database with FPL (free) data — demonstrates the full
pipeline (clubs → players → external_ids → club_history → stats → market_values)
without needing an API-Football key.

FPL `now_cost` is a FANTASY price (not a real market value). We store it in
`player_market_values` with provider='FPL' / type='fantasy_price' so it is never
confused with Transfermarkt/CIES/KPMG market valuations.

Run:  python -m etl.seed_fpl
"""

import httpx
from datetime import date

from sqlalchemy import select, delete

from db import models
from db.connection import get_session

FPL_BOOTSTRAP = "https://fantasy.premierleague.com/api/bootstrap-static/"

# FPL element_type → position
FPL_POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}

# FPL region code → nationality (common PL nationalities)
FPL_REGION = {
    1: "England", 2: "Albania", 3: "Algeria", 5: "Argentina", 7: "Australia",
    8: "Austria", 11: "Belgium", 19: "Brazil", 20: "Bulgaria", 22: "Canada",
    25: "Colombia", 27: "Croatia", 29: "Czech Republic", 31: "Denmark",
    33: "Ecuador", 36: "Egypt", 37: "England", 39: "Canada", 43: "France",
    44: "Uruguay", 47: "Georgia", 49: "Germany", 50: "DR Congo", 51: "Ghana",
    52: "Greece", 57: "Czech Republic", 58: "Denmark", 63: "Egypt", 66: "Israel",
    67: "Italy", 68: "Ivory Coast", 69: "Jamaica", 70: "Japan", 73: "France",
    80: "Germany", 81: "Ghana", 83: "Greece", 97: "Croatia", 98: "Hungary",
    104: "Ireland", 106: "Italy", 108: "Japan", 114: "South Korea", 132: "Ivory Coast",
    139: "Mexico", 145: "Morocco", 152: "Netherlands", 161: "Norway", 168: "Paraguay",
    172: "Poland", 173: "Portugal", 189: "Senegal", 190: "Serbia", 194: "Slovakia",
    195: "Slovenia", 200: "Spain", 206: "Sweden", 207: "Switzerland", 219: "Turkey",
    225: "Ukraine", 229: "USA", 231: "Uzbekistan", 241: "England", 242: "Northern Ireland",
    243: "Scotland", 244: "Wales",
}


def fetch_bootstrap() -> dict:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
        "Origin": "https://fantasy.premierleague.com",
    }
    return httpx.get(FPL_BOOTSTRAP, headers=headers, timeout=30).json()


def _num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (ValueError, TypeError):
        return None


def seed():
    data = fetch_bootstrap()
    teams = {t["id"]: t for t in data["teams"]}
    elements = data["elements"]

    with get_session() as session:
        # Clear existing seed (idempotent re-run)
        session.execute(delete(models.PlayerIdentityMap).where(models.PlayerIdentityMap.provider == "fpl"))
        session.execute(delete(models.PlayerClubHistory))
        session.execute(delete(models.PlayerStats))
        session.execute(delete(models.PlayerMarketValue).where(models.PlayerMarketValue.provider == "FPL"))
        session.execute(delete(models.Player))
        session.execute(delete(models.Club))
        session.execute(delete(models.Competition))
        session.flush()

        # 1. competition
        comp = models.Competition(id=39, name="Premier League", short_name="EPL",
                                  country="England", type="League")
        session.add(comp)

        # 2. clubs
        club_by_fpl = {}
        for tid, t in teams.items():
            club = models.Club(name=t["name"], short_name=t.get("short_name"), country="England")
            session.add(club)
            session.flush()
            session.add(models.ClubExternalId(club_id=club.id, provider="fpl",
                                              provider_club_id=str(tid)))
            club_by_fpl[tid] = club.id

        # 3. players + history + stats + market value
        n_players = 0
        for el in elements:
            team_id = el.get("team")
            club_id = club_by_fpl.get(team_id)
            position = FPL_POS.get(el.get("element_type", 3), "MID")

            player = models.Player(
                full_name=f"{el.get('first_name', '')} {el.get('second_name', '')}".strip(),
                first_name=el.get("first_name"),
                last_name=el.get("second_name"),
                date_of_birth=el.get("birth_date"),
                nationality=FPL_REGION.get(el.get("region"), ""),
                position=position,
                photo_url=(f"https://resources.premierleague.com/premierleague/photos/"
                           f"players/110x140/p{el.get('code')}.png") if el.get("code") else None,
            )
            session.add(player)
            session.flush()

            session.add(models.PlayerIdentityMap(
                player_id=player.id, provider="fpl",
                provider_player_id=str(el.get("id")),
            ))

            if club_id:
                session.add(models.PlayerClubHistory(
                    player_id=player.id, club_id=club_id, is_current=True,
                    shirt_number=el.get("squad_number"),
                ))

            session.add(models.PlayerStats(
                player_id=player.id, club_id=club_id, competition_id=39,
                season="2025/26",
                appearances=None, starts=el.get("starts"),
                minutes=el.get("minutes"),
                goals=el.get("goals_scored"), assists=el.get("assists"),
                xg=_num(el.get("expected_goals")), xa=_num(el.get("expected_assists")),
                tackles=el.get("tackles"), interceptions=None,
                saves=el.get("saves"),
                clean_sheets=el.get("clean_sheets"),
                goals_conceded=el.get("goals_conceded"),
                recoveries=el.get("recoveries"),
                clearances_blocks_interceptions=el.get("clearances_blocks_interceptions"),
                influence=_num(el.get("influence")),
                creativity=_num(el.get("creativity")),
                threat=_num(el.get("threat")),
                rating=None,
            ))

            # FPL fantasy price → market_values (clearly typed, NOT a real market value)
            if el.get("now_cost") is not None:
                session.add(models.PlayerMarketValue(
                    player_id=player.id, valuation_date=date.today(),
                    provider="FPL", valuation_type="fantasy_price",
                    value_eur=el["now_cost"] / 10.0,  # now_cost is in 0.1M GBP
                    currency="GBP",
                ))

            n_players += 1

        session.commit()
        return n_players, len(teams)


if __name__ == "__main__":
    n_players, n_clubs = seed()
    print(f"Seeded {n_players} players across {n_clubs} clubs into PostgreSQL.")
    print("Now try:  uvicorn api.main:app --reload --port 8000")

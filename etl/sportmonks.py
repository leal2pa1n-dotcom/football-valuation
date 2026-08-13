"""
Sportmonks v3 Football API client (https://www.sportmonks.com).

Auth: query param `api_token=<key>`. Base: https://api.sportmonks.com/v3/football

Broad multi-league + multi-season coverage (the main reason to use it over the
API-Football free tier). Endpoints used:

    GET /leagues                          → all leagues (filter by id/country)
    GET /teams?filter[league_id]=X&filter[season_id]=Y   → clubs in a league-season
    GET /squads?filter[team_id]=X&filter[season_id]=Y    → squad (players + position)
    GET /players/{id}                     → player profile
    GET /statistics/players?filter[season_id]=X&filter[league_id]=Y → per-player season stats

NOTE: token must be set as SPORTMONKS_API_TOKEN in .env. The exact filter/field
names below follow the v3 docs but are UNVERIFIED until a token is present —
verify the first response before mass import.
"""

import time

import httpx

import config


class SportMonksError(Exception):
    pass


class SportMonksClient:
    BASE = "https://api.sportmonks.com/v3/football"

    def __init__(self, api_token: str = None):
        self.api_token = api_token or config.SPORTMONKS_API_TOKEN
        if not self.api_token:
            raise SportMonksError(
                "Sportmonks token missing. Set SPORTMONKS_API_TOKEN in .env"
            )
        self._last_ts = 0.0
        self._min_interval = 2.0  # be polite

    def _throttle(self):
        elapsed = time.monotonic() - self._last_ts
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_ts = time.monotonic()

    def _get(self, path: str, params: dict = None) -> dict:
        self._throttle()
        params = dict(params or {})
        params["api_token"] = self.api_token
        with httpx.Client(timeout=30) as client:
            resp = client.get(f"{self.BASE}/{path.lstrip('/')}", params=params)
        if resp.status_code == 429:
            raise SportMonksError("Rate limit reached (HTTP 429).")
        if resp.status_code != 200:
            raise SportMonksError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json()

    # ── high-level ────────────────────────────────────────────────────────────
    def get_leagues(self, league_id: int = None) -> list:
        params = {"filter[id]": league_id} if league_id else {}
        data = self._get("leagues", params)
        return data.get("data", [])

    def get_teams(self, league_id: int, season_id: int) -> list:
        data = self._get("teams", {
            "filter[league_id]": league_id, "filter[season_id]": season_id,
        })
        return data.get("data", [])

    def get_squad(self, team_id: int, season_id: int = None) -> list:
        params = {"filter[team_id]": team_id}
        if season_id:
            params["filter[season_id]"] = season_id
        data = self._get("squads", params)
        return data.get("data", [])

    def get_player(self, player_id: int) -> dict:
        data = self._get(f"players/{player_id}")
        rows = data.get("data", [])
        return rows[0] if rows else {}

    def get_player_statistics(self, season_id: int, league_id: int = None) -> list:
        params = {"filter[season_id]": season_id}
        if league_id:
            params["filter[league_id]"] = league_id
        data = self._get("statistics/players", params)
        return data.get("data", [])

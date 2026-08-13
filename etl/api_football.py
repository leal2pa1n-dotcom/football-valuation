"""
API-Football client (https://www.api-football.com).

Auth: header `x-apisports-key: <key>`
Base:  https://v3.football.api-sports.io

Endpoints used:
    GET /leagues?id=39                          → competition info
    GET /teams?league=39&season=2025            → clubs (paged)
    GET /players?team={id}&season=2025          → squad (paged)
    GET /players?id={id}&season=2025            → player + statistics
    GET /players?search={name}                  → search

Free tier limits: 100 req/day (be mindful of rate limits).
"""

import time
import httpx

import config


class APIFootballError(Exception):
    """Raised for API errors."""


class APIFootballClient:
    """Thin, rate-limited client for the API-Football REST API."""

    def __init__(self, api_key: str = None, base_url: str = None):
        self.api_key = api_key or config.API_FOOTBALL_KEY
        self.base_url = (base_url or config.API_FOOTBALL_BASE).rstrip("/")
        if not self.api_key:
            raise APIFootballError(
                "API-Football key missing. Set API_FOOTBALL_KEY in .env"
            )
        self._last_request_ts = 0.0
        self._min_interval = 6.5  # seconds between requests (free tier: ~10 req/min)

    # ── low-level ────────────────────────────────────────────────────────────
    def _headers(self) -> dict:
        return {
            "x-apisports-key": self.api_key,
            "Accept": "application/json",
        }

    def _throttle(self):
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self._min_interval:
            time.sleep(self._min_interval - elapsed)
        self._last_request_ts = time.monotonic()

    def _get(self, path: str, params: dict = None, retries: int = 3) -> dict:
        self._throttle()
        url = f"{self.base_url}/{path.lstrip('/')}"
        with httpx.Client(timeout=30) as client:
            resp = client.get(url, headers=self._headers(), params=params or {})
        if resp.status_code == 429:
            if retries > 0:
                # Per-minute rate limit — wait 60s and retry.
                wait = 65
                print(f"    [rate-limit] HTTP 429, waiting {wait}s…")
                time.sleep(wait)
                return self._get(path, params, retries - 1)
            raise APIFootballError("Rate limit reached (HTTP 429). Daily quota likely exhausted.")
        if resp.status_code != 200:
            raise APIFootballError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        errors = data.get("errors", {})
        if errors and isinstance(errors, dict) and errors:
            raise APIFootballError(f"API errors: {errors}")
        return data

    def _paginate(self, path: str, params: dict = None, max_pages: int = 3) -> list:
        """Fetch pages for a paged endpoint, returning a list of items.

        max_pages defaults to 3 because the FREE tier limits the `page`
        parameter to a maximum value of 3 (60 items for 20-per-page endpoints).
        """
        params = dict(params or {})
        items = []
        for page in range(1, max_pages + 1):
            params["page"] = page
            data = self._get(path, params)
            paging = data.get("paging", {})
            page_items = data.get("response", [])
            items.extend(page_items)
            total_pages = paging.get("total") or 0
            if page >= total_pages:
                break
            if not page_items:
                break
        return items

    # ── high-level ───────────────────────────────────────────────────────────
    def get_leagues(self, league_id: int) -> list:
        """Return league/competition records."""
        return self._get("leagues", {"id": league_id}).get("response", [])

    def get_teams(self, league_id: int, season: str) -> list:
        """Return all clubs in a league/season.

        Note: the /teams endpoint returns all teams in one response and does
        NOT accept the `page` parameter (unlike /players).
        """
        return self._get("teams", {"league": league_id, "season": season}).get("response", [])

    def get_squad(self, team_id: int, season: str) -> list:
        """Return the squad for a team (paginated)."""
        return self._paginate("players", {"team": team_id, "season": season})

    def get_player(self, player_id: int, season: str) -> list:
        """Return a player record including season statistics."""
        return self._get("players", {"id": player_id, "season": season}).get("response", [])

    def search_player(self, name: str) -> list:
        """Search players by name."""
        return self._get("players", {"search": name}).get("response", [])

    def get_player_seasons(self, player_id: int) -> list:
        """Return all seasons for which a player has stats."""
        return self._get("players", {"id": player_id}).get("response", [])


# ── Mapping helpers ──────────────────────────────────────────────────────────
def extract_player_profile(p: dict) -> dict:
    """Map an API-Football player object to our `players` fields."""
    birth = p.get("birth") or {}
    return {
        "full_name": f"{p.get('firstname', '')} {p.get('lastname', '')}".strip() or p.get("name", ""),
        "first_name": p.get("firstname"),
        "last_name": p.get("lastname"),
        "date_of_birth": birth.get("date") or None,
        "nationality": birth.get("country") or p.get("nationality"),
        "position": p.get("position"),
        "height_cm": _to_int(p.get("height")),
        "photo_url": p.get("photo"),
    }


def extract_player_stats(p: dict, season: str, competition_id: int = None) -> dict:
    """
    Map an API-Football player's `statistics` to our `player_stats` fields.
    A player may have multiple `statistics` entries (one per team/competition);
    `competition_id` filters to the target league so youth/loan/international
    entries don't shadow the real club season.
    """
    results = []
    for stat in p.get("statistics", []):
        team = stat.get("team") or {}
        league = stat.get("league") or {}
        if competition_id and league.get("id") != competition_id:
            continue
        games = stat.get("games") or {}
        shots = stat.get("shots") or {}
        goals = stat.get("goals") or {}
        passes = stat.get("passes") or {}
        tackles = stat.get("tackles") or {}
        duels = stat.get("duels") or {}
        rating = stat.get("rating")

        results.append({
            "club_id": team.get("id"),
            "club_name": team.get("name"),
            "competition_id": league.get("id"),
            "competition_name": league.get("name"),
            "season": season,
            "appearances": _to_int(games.get("appearences")),
            "minutes": _to_int(games.get("minutes")),
            "rating": _to_float(rating),
            # goals / assists
            "goals": _to_int(goals.get("total")),
            "assists": _to_int(goals.get("assists")),
            # shots
            "shots": _to_int(shots.get("total")),
            "shots_on_target": _to_int(shots.get("on")),
            # passes
            "key_passes": _to_int(passes.get("key")),
            "progressive_passes": _to_int(passes.get("progressive")),
            # tackles / interceptions
            "tackles": _to_int(tackles.get("total")),
            "interceptions": _to_int(tackles.get("interceptions")),
            # duels
            "duels_won": _to_int(duels.get("won")),
        })
    return results[0] if results else {}


def _to_int(v):
    if v is None or v == "":
        return None
    try:
        return int(v)
    except (ValueError, TypeError):
        return None


def _to_float(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (ValueError, TypeError):
        return None

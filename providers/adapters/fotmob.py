"""
FotMob provider — 25/26 Premier League stats from data.fotmob.com.

FotMob's main API (www.fotmob.com/api) is shut down (404), but the public
stats leaderboards on data.fotmob.com remain accessible (no Cloudflare, no JS):

    data.fotmob.com/stats/47/season/{season_id}/mins_played.json  → all players + appearances
    data.fotmob.com/stats/47/season/{season_id}/rating.json       → FotMob match rating

Fills the gaps FPL does not serve: `appearances` (player context) and
`fotmob_rating` (metric lineage). Identity is resolved by player name.

Run:  python -m providers.adapters.fotmob
"""

from __future__ import annotations

import httpx

from providers.base import CanonicalMetric, FootballDataProvider, RawSnapshot
from providers.ratelimiter import RateLimiter

FOTMOB_LEAGUE_ID = 47       # Premier League
FOTMOB_SEASON_ID = 27110    # 2025/26 (discoverable from the league page seasonStatLinks)
STATS_BASE = "https://data.fotmob.com"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/127.0.0.0 Safari/537.36"


class FotmobProvider(FootballDataProvider):
    name = "fotmob"
    priority = 5
    type = "unofficial_api"
    base_url = STATS_BASE
    supported_metrics = ["fotmob_rating"]
    supported_competitions = ["Premier League"]

    def __init__(self, limiter: RateLimiter | None = None):
        self.limiter = limiter or RateLimiter()

    def get_available_competitions(self) -> list[dict]:
        return [{"id": FOTMOB_LEAGUE_ID, "name": "Premier League", "country": "England"}]

    def get_available_seasons(self, competition: dict) -> list[dict]:
        return [{"id": FOTMOB_SEASON_ID, "label": "2025/26", "start_year": 2025, "end_year": 2026}]

    def _entries(self, stat: str) -> list[dict]:
        url = f"{STATS_BASE}/stats/{FOTMOB_LEAGUE_ID}/season/{FOTMOB_SEASON_ID}/{stat}.json"
        data = self.limiter.call(
            self.name, httpx.get, url,
            headers={"User-Agent": UA, "Accept": "application/json"}, timeout=30,
        ).json()
        out: list[dict] = []
        for top in data.get("TopLists", []):
            out.extend(top.get("StatList", []) or [])
        return out

    def fetch(self, competition: dict, season: dict, dataset: str | None = None) -> RawSnapshot:
        mins = self._entries("mins_played")
        rating = self._entries("rating")
        return RawSnapshot(
            provider=self.name,
            competition=competition.get("name") if competition else None,
            season=season.get("label") if season else None,
            dataset=dataset,
            row_count=len(mins),
            raw_payload={"mins_played": mins, "rating": rating},
            parser_version="v1.0",
        )

    def parse(self, raw: RawSnapshot) -> list[CanonicalMetric]:
        rating_by_id = {
            e.get("ParticiantId"): e.get("StatValue")
            for e in raw.raw_payload.get("rating", [])
        }
        metrics: list[CanonicalMetric] = []
        for e in raw.raw_payload.get("mins_played", []):
            name = e.get("ParticipantName")
            pid = e.get("ParticiantId")
            r = rating_by_id.get(pid)
            if name and r is not None:
                metrics.append(CanonicalMetric(
                    metric_name="fotmob_rating", value=float(r),
                    source_provider=self.name, source_type="DIRECT",
                    player_ref=str(pid), player_name=name,
                ))
        return metrics

    def parse_players(self, raw: RawSnapshot) -> list[dict]:
        """Return per-player season context — appearances only (FPL supplies
        minutes/position/starts; we must not overwrite them)."""
        rows: list[dict] = []
        for e in raw.raw_payload.get("mins_played", []):
            name = e.get("ParticipantName")
            if not name:
                continue
            rows.append({
                "player_ref": str(e.get("ParticiantId")),
                "player_name": name,
                "appearances": e.get("MatchesPlayed"),
            })
        return rows


if __name__ == "__main__":
    from providers.ingest import ingest_provider

    provider = FotmobProvider()
    comp = provider.get_available_competitions()[0]
    season = provider.get_available_seasons(comp)[0]
    result = ingest_provider(provider, comp, season, force=True)
    print(result)

"""
Disabled providers — SofaScore (403 WAF).

Registered so the ProviderRegistry / health surface knows it exists, but it is
disabled. We do NOT scrape it and do NOT bypass its access controls (spec §5).
Its `fetch` raises ProviderUnavailable. (FotMob now has a working adapter —
see providers/adapters/fotmob.py.)
"""

from providers.base import CanonicalMetric, FootballDataProvider, RawSnapshot


class ProviderUnavailable(RuntimeError):
    pass


class SofaScoreProvider(FootballDataProvider):
    name = "sofascore"
    priority = 6
    type = "unofficial_api"
    base_url = "https://api.sofascore.com/api/v1"

    def get_available_competitions(self) -> list[dict]:
        return []

    def get_available_seasons(self, competition: dict) -> list[dict]:
        return []

    def fetch(self, competition: dict, season: dict, dataset: str | None = None) -> RawSnapshot:
        raise ProviderUnavailable("SofaScore 403 WAF — disabled (never bypass)")

    def parse(self, raw: RawSnapshot) -> list[CanonicalMetric]:
        return []

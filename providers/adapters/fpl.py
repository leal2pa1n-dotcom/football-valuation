"""
FPL (Fantasy Premier League) provider adapter.

`bootstrap-static` gives current-season base stats (goals/xg/assists/xa/ICT/
recoveries/clearances) for ~600 PL players — the primary current-season source.
"""

import httpx

from providers.base import CanonicalMetric, FootballDataProvider, RawSnapshot
from providers.ratelimiter import RateLimiter

FPL_BOOTSTRAP = "https://fantasy.premierleague.com/api/bootstrap-static/"
FPL_POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}

# FPL element field → (canonical metric_name, source_type)
FPL_METRIC_MAP = [
    ("goals_scored", "goals", "DIRECT"),
    ("assists", "assists", "DIRECT"),
    ("expected_goals", "xg", "DIRECT"),
    ("expected_assists", "xa", "DIRECT"),
    ("tackles", "tackles", "DIRECT"),
    ("saves", "saves", "DIRECT"),
    ("clean_sheets", "clean_sheets", "DIRECT"),
    ("goals_conceded", "goals_conceded", "DIRECT"),
    ("recoveries", "recoveries", "DIRECT"),
    ("clearances_blocks_interceptions", "clearances_blocks_interceptions", "DIRECT"),
    ("influence", "influence", "DIRECT"),
    ("creativity", "creativity", "DIRECT"),
    ("threat", "threat", "DIRECT"),
]


def _to_float(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class FplProvider(FootballDataProvider):
    name = "fpl"
    priority = 1
    type = "official_api"
    base_url = "https://fantasy.premierleague.com/api"
    supported_metrics = [m for _, m, _ in FPL_METRIC_MAP]
    supported_competitions = ["Premier League"]

    def __init__(self, limiter: RateLimiter | None = None):
        self.limiter = limiter or RateLimiter()

    def get_available_competitions(self) -> list[dict]:
        return [{"id": 39, "name": "Premier League", "country": "England"}]

    def get_available_seasons(self, competition: dict) -> list[dict]:
        return [{"id": None, "label": "2025/26", "start_year": 2025, "end_year": 2026}]

    def fetch(self, competition: dict, season: dict, dataset: str | None = None) -> RawSnapshot:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
        }
        data = self.limiter.call(
            self.name, httpx.get, FPL_BOOTSTRAP, headers=headers, timeout=30
        ).json()
        return RawSnapshot(
            provider=self.name,
            competition=competition.get("name") if competition else None,
            season=season.get("label") if season else None,
            dataset=dataset,
            row_count=len(data.get("elements", [])),
            raw_payload=data,
            parser_version="v1.0",
        )

    def parse(self, raw: RawSnapshot) -> list[CanonicalMetric]:
        metrics: list[CanonicalMetric] = []
        for el in raw.raw_payload.get("elements", []):
            pid = str(el.get("id"))
            name = f"{el.get('first_name', '')} {el.get('second_name', '')}".strip()
            for src_field, metric_name, stype in FPL_METRIC_MAP:
                v = _to_float(el.get(src_field))
                if v is None:
                    continue
                metrics.append(CanonicalMetric(
                    metric_name=metric_name, value=v,
                    source_provider=self.name, source_type=stype,
                    player_ref=pid, player_name=name,
                ))
        return metrics

    def parse_players(self, raw: RawSnapshot) -> list[dict]:
        rows = []
        for el in raw.raw_payload.get("elements", []):
            rows.append({
                "player_ref": str(el.get("id")),
                "player_name": f"{el.get('first_name', '')} {el.get('second_name', '')}".strip(),
                "position": FPL_POS.get(el.get("element_type"), "MID"),
                "minutes": el.get("minutes"),
                "appearances": None,
                "starts": el.get("starts"),
            })
        return rows

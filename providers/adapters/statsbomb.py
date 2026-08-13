"""
StatsBomb Open Data provider adapter (event-level).

Reconstructs advanced metrics from raw events: shots, key passes, progressive
passes/carries, dribbles, aerial duels, pressures, interceptions, recoveries,
tackles. Open Data covers selected competitions (e.g. PL 2015/16), NOT the
current PL season (which is commercial).
"""

import json
import os
import time

import httpx

from providers.base import CanonicalMetric, FootballDataProvider, RawSnapshot
from providers.ratelimiter import RateLimiter

GITHUB_RAW = "https://cdn.jsdelivr.net/gh/statsbomb/open-data@master/data"
CACHE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data", "statsbomb",
)

SB_METRICS = [
    "shots", "shots_on_target", "key_passes", "progressive_passes",
    "progressive_carries", "take_ons", "take_on_attempts", "aerial_duels_won",
    "pressures", "interceptions", "recoveries", "tackles",
    "passes_attempted", "passes_completed", "pass_completion_pct",
]
# internal event-metric keys we don't emit as canonical metrics
_SKIP = {"aerial_duels"}


def _cache_path(*parts):
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, "_".join(str(p) for p in parts) + ".json")


def _fetch_json(path, *cache_parts):
    cp = _cache_path(*cache_parts)
    if os.path.exists(cp):
        with open(cp, "r", encoding="utf-8") as f:
            return json.load(f)
    url = f"{GITHUB_RAW}/{path}"
    r = httpx.get(url, timeout=60, follow_redirects=True)
    r.raise_for_status()
    data = r.json()
    with open(cp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return data


def _is_progressive_pass(ev):
    loc = ev.get("location")
    end = ev.get("pass", {}).get("end_location")
    if not loc or not end:
        return False
    start_x, end_x = loc[0], end[0]
    return (end_x - start_x >= 20) or (start_x < 80 <= end_x)


def _is_progressive_carry(ev):
    loc = ev.get("location")
    end = ev.get("carry", {}).get("end_location")
    if not loc or not end:
        return False
    return (end[0] - loc[0]) >= 10


def compute_player_metrics(all_events):
    """Aggregate events → {player_name: {metric: value}}."""
    shot_assist_pass_ids = set()
    for ev in all_events:
        p = ev.get("pass") or {}
        if p.get("shot_assist") or p.get("goal_assist"):
            shot_assist_pass_ids.add(ev.get("id"))

    metrics = {}

    def inc(name, key, amount=1):
        metrics.setdefault(name, {}).setdefault(key, 0)
        metrics[name][key] += amount

    for ev in all_events:
        p = ev.get("player")
        if not p:
            continue
        name = p.get("name")
        if not name:
            continue
        etype = (ev.get("type") or {}).get("name", "")

        if etype == "Shot":
            inc(name, "shots")
            outcome = (ev.get("shot") or {}).get("outcome", {})
            if isinstance(outcome, dict):
                outcome = outcome.get("name")
            if outcome in ("Goal", "Saved", "Saved Off Target"):
                inc(name, "shots_on_target")
        elif etype == "Pass":
            inc(name, "passes_attempted")
            outcome = (ev.get("pass") or {}).get("outcome")
            outcome_name = outcome.get("name") if isinstance(outcome, dict) else None
            if outcome_name is None:
                inc(name, "passes_completed")
            if ev.get("id") in shot_assist_pass_ids:
                inc(name, "key_passes")
            if _is_progressive_pass(ev):
                inc(name, "progressive_passes")
        elif etype == "Carry":
            if _is_progressive_carry(ev):
                inc(name, "progressive_carries")
        elif etype == "Dribble":
            inc(name, "take_on_attempts")
            if (ev.get("dribble") or {}).get("outcome", {}).get("name") == "Complete":
                inc(name, "take_ons")
        elif etype == "Duel":
            dtype = (ev.get("duel") or {}).get("type", {}).get("name", "")
            if "Aerial" in dtype:
                inc(name, "aerial_duels")
                if "Won" in dtype or (ev.get("duel") or {}).get("outcome", {}).get("name") == "Won":
                    inc(name, "aerial_duels_won")
            elif "Tackle" in dtype:
                inc(name, "tackles")
        elif etype == "Pressure":
            inc(name, "pressures")
        elif etype == "Interception":
            inc(name, "interceptions")
        elif etype == "Ball Recovery":
            inc(name, "recoveries")

    return metrics


class StatsBombProvider(FootballDataProvider):
    name = "statsbomb"
    priority = 1
    type = "open_data"
    base_url = GITHUB_RAW
    supported_metrics = SB_METRICS
    supported_competitions = ["Premier League", "La Liga", "Bundesliga", "Serie A", "Ligue 1"]

    def __init__(self, limiter: RateLimiter | None = None, max_matches: int | None = None):
        self.limiter = limiter or RateLimiter()
        self.max_matches = max_matches

    def get_available_competitions(self) -> list[dict]:
        comps = _fetch_json("competitions.json", "competitions")
        return [
            {"id": c["competition_id"], "name": c["competition_name"],
             "season_id": c["season_id"], "season_name": c["season_name"]}
            for c in comps
        ]

    def get_available_seasons(self, competition: dict) -> list[dict]:
        return [{
            "id": competition.get("season_id"),
            "label": competition.get("season_name"),
        }]

    def fetch(self, competition: dict, season: dict, dataset: str | None = None) -> RawSnapshot:
        comp_id = competition.get("id")
        season_id = season.get("id")
        matches = _fetch_json(f"matches/{comp_id}/{season_id}.json", "matches", comp_id, season_id)
        if self.max_matches:
            matches = matches[:self.max_matches]
        events = []
        for m in matches:
            events.extend(_fetch_json(f"events/{m['match_id']}.json", "events", m["match_id"]))
            time.sleep(0.05)
        return RawSnapshot(
            provider=self.name,
            competition=str(comp_id),
            season=season.get("label") or str(season_id),
            dataset=dataset,
            row_count=len(events),
            raw_payload={"matches": matches, "events": events},
            parser_version="v1.0",
        )

    def parse(self, raw: RawSnapshot) -> list[CanonicalMetric]:
        metrics = compute_player_metrics(raw.raw_payload["events"])
        out: list[CanonicalMetric] = []
        for name, vals in metrics.items():
            for k, v in vals.items():
                if k in _SKIP:
                    continue
                out.append(CanonicalMetric(
                    metric_name=k, value=float(v),
                    source_provider=self.name, source_type="STATSBOMB_DERIVED",
                    player_name=name,
                ))
            if vals.get("passes_attempted"):
                pct = round(vals.get("passes_completed", 0) / vals["passes_attempted"] * 100, 2)
                out.append(CanonicalMetric(
                    metric_name="pass_completion_pct", value=pct,
                    source_provider=self.name, source_type="STATSBOMB_DERIVED",
                    player_name=name,
                ))
        return out

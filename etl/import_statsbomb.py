"""
StatsBomb Open Data importer — reconstruct advanced metrics from event data.

StatsBomb Open Data is FREE event data for SELECTED competitions/matches
(NOT the full Premier League 25/26 — that is commercial). It includes PL
2015/16, UEFA Euro, WWC, etc. This importer demonstrates the full
DIRECT → STATSBOMB → DERIVED → PROXY → MISSING pipeline.

From event data we reconstruct: shots, shots_on_target, key passes,
progressive passes/carries, dribbles, aerial duels, pressures, interceptions,
recoveries, tackles — all the metrics FPL/API-Football cannot provide.

Data source: https://github.com/statsbomb/open-data (raw JSON over GitHub)

Run:  python -m etl.import_statsbomb --comp 2 --season 27 --season-label "2015/16" --max-matches 10
"""

import argparse
import json
import os
import time

import httpx

from sqlalchemy import select

from db import models
from db.connection import get_session
from etl.normalize import names_match

GITHUB_RAW = "https://cdn.jsdelivr.net/gh/statsbomb/open-data@master/data"
CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "statsbomb")


def _cache_path(*parts):
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, "_".join(str(p) for p in parts) + ".json")


def _fetch_json(path: str, *cache_parts):
    """Fetch a StatsBomb JSON file (with local cache)."""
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


def list_competitions():
    return _fetch_json("competitions.json", "competitions")


def get_matches(comp_id, season_id):
    return _fetch_json(f"matches/{comp_id}/{season_id}.json", "matches", comp_id, season_id)


def get_events(match_id):
    return _fetch_json(f"events/{match_id}.json", "events", match_id)


def get_lineups(match_id):
    return _fetch_json(f"lineups/{match_id}.json", "lineups", match_id)


# ── event → metric computation ──────────────────────────────────────────────
def _is_progressive_pass(ev):
    """A pass that moves the ball significantly toward the opponent goal."""
    loc = ev.get("location")
    end = ev.get("pass", {}).get("end_location")
    if not loc or not end:
        return False
    start_x, end_x = loc[0], end[0]
    # 20+ yards forward, or into the final third from outside it
    return (end_x - start_x >= 20) or (start_x < 80 <= end_x)


def _is_progressive_carry(ev):
    loc = ev.get("location")
    end = ev.get("carry", {}).get("end_location")
    if not loc or not end:
        return False
    return (end[0] - loc[0]) >= 10


def compute_player_metrics(all_events):
    """
    Aggregate a list of events into per-player metrics.
    Returns {player_name: {metric: value}}.
    """
    # first, build a set of "passes leading to a shot" (key passes)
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
            if outcome_name is None:  # no outcome → completed pass
                inc(name, "passes_completed")
            if ev.get("id") in shot_assist_pass_ids:
                inc(name, "key_passes")
            if _is_progressive_pass(ev):
                inc(name, "progressive_passes")
        elif etype == "Carry":
            if _is_progressive_carry(ev):
                inc(name, "progressive_carries")
        elif etype == "Dribble":
            inc(name, "dribble_attempts")
            if (ev.get("dribble") or {}).get("outcome", {}).get("name") == "Complete":
                inc(name, "take_ons")  # successful dribbles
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


# ── import ──────────────────────────────────────────────────────────────────
def import_statsbomb(comp_id, season_id, season_label, max_matches=None) -> dict:
    matches = get_matches(comp_id, season_id)
    if max_matches:
        matches = matches[:max_matches]

    all_events = []
    for i, m in enumerate(matches):
        match_id = m["match_id"]
        print(f"  fetching events {i+1}/{len(matches)} (match {match_id})…")
        all_events.extend(get_events(match_id))
        time.sleep(0.2)

    print(f"  total events: {len(all_events)}")
    metrics = compute_player_metrics(all_events)
    print(f"  players with metrics: {len(metrics)}")

    with get_session() as session:
        rows = session.execute(select(models.Player.id, models.Player.full_name)).all()
        db_players = {pid: full_name for pid, full_name in rows}

        imported = 0
        for name, m in metrics.items():
            pid = None
            for db_id, db_name in db_players.items():
                if names_match(db_name, name):
                    pid = db_id
                    break
            if not pid:
                # create new player (different season — may not exist yet)
                new = models.Player(full_name=name)
                session.add(new)
                session.flush()
                pid = new.id
                db_players[pid] = name

            # store stats with source_type = STATSBOMB
            stat = models.PlayerStats(player_id=pid, season=season_label)
            for col in ["shots", "shots_on_target", "key_passes", "progressive_passes",
                        "progressive_carries", "take_ons", "aerial_duels_won",
                        "pressures", "interceptions", "recoveries", "tackles"]:
                if col in m:
                    setattr(stat, col, m[col])
            # dribble attempts → take_on_attempts
            if "dribble_attempts" in m:
                stat.take_on_attempts = m["dribble_attempts"]
            # pass completion %
            if m.get("passes_attempted"):
                stat.pass_completion = round(
                    m.get("passes_completed", 0) / m["passes_attempted"] * 100, 2
                )
            session.add(stat)

            # provenance
            for metric, value in m.items():
                session.add(models.StatProvenance(
                    player_id=pid, season=season_label, metric=metric,
                    value=value, source="statsbomb", source_type="STATSBOMB",
                    calculation_version="v1.0", quality="A",
                ))
            imported += 1

        session.commit()
        return {"matches": len(matches), "events": len(all_events),
                "players": len(metrics), "imported": imported}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import StatsBomb Open Data.")
    parser.add_argument("--comp", type=int, default=2, help="Competition id (2 = Premier League)")
    parser.add_argument("--season", type=int, default=27, help="Season id (27 = 2015/16)")
    parser.add_argument("--season-label", default="2015/16")
    parser.add_argument("--max-matches", type=int, default=None)
    args = parser.parse_args()

    result = import_statsbomb(args.comp, args.season, args.season_label, args.max_matches)
    print(json.dumps(result, indent=2))

"""
Export a self-contained static HTML snapshot (no server / DB needed to open).

Queries the DB once, embeds the data as `window.EMBEDDED`, and writes
`export.html` (a copy of the Vue frontend that reads embedded data instead of
fetching). Double-click `export.html` to browse/compare/rank.

Run:  python -m etl.export_static   (or python etl/export_static.py)
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select

from db import models
from db.connection import get_session
from rating.ability import coverage_tier

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "export.html")
TEMPLATE = os.path.join(ROOT, "api", "static", "index.html")


def _f(v):
    return float(v) if v is not None else None


def collect() -> dict:
    with get_session() as s:
        # ratings list (mirrors /ratings — includes the 8 dimensions for radar/compare)
        rows = s.execute(
            select(models.PlayerDimensionScore, models.Player,
                   models.PlayerStats, models.Club.name.label("club_name"))
            .join(models.Player, models.Player.id == models.PlayerDimensionScore.player_id)
            .outerjoin(models.PlayerStats,
                       (models.PlayerStats.player_id == models.PlayerDimensionScore.player_id)
                       & (models.PlayerStats.season == "2025/26"))
            .outerjoin(models.PlayerClubHistory,
                       (models.PlayerClubHistory.player_id == models.Player.id)
                       & (models.PlayerClubHistory.is_current.is_(True)))
            .outerjoin(models.Club, models.Club.id == models.PlayerClubHistory.club_id)
            .order_by(models.PlayerDimensionScore.overall_score.desc())
        ).all()

        ratings = []
        for ds, pl, st, club in rows:
            cov = _f(ds.data_coverage)
            ratings.append({
                "player_id": ds.player_id, "full_name": pl.full_name,
                "position": ds.position, "club": club,
                "age": None, "nationality": pl.nationality,
                "overall_score": _f(ds.overall_score),
                "ability_score": _f(ds.ability_score),
                "potential_score": _f(ds.potential_score),
                "base_potential_score": _f(ds.base_potential_score),
                "data_coverage": cov, "confidence": _f(ds.confidence),
                "coverage_tier": coverage_tier(cov),
                "is_formal": coverage_tier(cov) == "eligible",
                "scoring": _f(ds.scoring_score), "creating": _f(ds.creating_score),
                "progression": _f(ds.progression_score), "ball_control": _f(ds.ball_control_score),
                "dribbling": _f(ds.dribbling_score), "defending": _f(ds.defending_score),
                "pressing_proxy": _f(ds.pressing_proxy_score), "aerial": _f(ds.aerial_score),
                "goals": _f(st.goals) if st else None, "assists": _f(st.assists) if st else None,
                "xg": _f(st.xg) if st else None, "xa": _f(st.xa) if st else None,
            })

        # FM / Sofifa attributes keyed by player_id
        fm = {}
        for r in s.execute(select(models.FmAttribute)).scalars().all():
            fm.setdefault(r.player_id, []).append({
                "edition": r.edition, "ca": r.ca, "pa": r.pa,
                "position": r.position, "club": r.club,
                "technical": r.technical, "mental": r.mental, "physical": r.physical,
                "normalized": r.attributes_normalized or {
                    "technical": None, "mental": None, "physical": None, "goalkeeping": None,
                },
            })
        sofifa = {}
        for r in s.execute(select(models.SofifaAttribute)).scalars().all():
            sofifa.setdefault(r.player_id, []).append({
                "edition": r.edition, "overall": r.overall, "potential": r.potential,
                "pace": r.pace, "shooting": r.shooting, "passing": r.passing,
                "dribbling": r.dribbling, "defending": r.defending, "physical": r.physical,
                "attributes": r.attributes,
            })

    # static config: position weights + league registry + coverage tiers + providers
    def _load(name):
        with open(os.path.join(ROOT, "config", name), "r", encoding="utf-8") as f:
            return json.load(f)

    positions = _load("position_weights.json")
    competitions = {
        "tiers": _load("coverage_priority.json"),
        "competitions": [
            {**lg, "imported": False} for lg in _load("leagues.json")["leagues"]
        ],
    }
    providers = {"summary": {"total": 0, "enabled": 0}, "providers": []}

    return {"ratings": ratings, "positions": positions, "competitions": competitions,
            "providers": providers, "fm": fm, "sofifa": sofifa}


def main():
    data = collect()
    with open(TEMPLATE, "r", encoding="utf-8") as f:
        html = f.read()

    embedded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    inject = f"<script>window.EMBEDDED = {embedded};</script>"
    # inject right before the Vue app script (the first <script> after the CDN tags)
    html = html.replace("<script>\nconst { createApp } = Vue;",
                        inject + "\n<script>\nconst { createApp } = Vue;")

    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Exported: {OUT} ({os.path.getsize(OUT):,} bytes, "
          f"{len(data['ratings'])} players, {len(data['fm'])} FM, {len(data['sofifa'])} Sofifa)")


if __name__ == "__main__":
    main()

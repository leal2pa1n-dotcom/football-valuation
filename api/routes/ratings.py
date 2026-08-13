"""
Rating endpoints — 8-dimension scores + ability/potential + coverage/confidence,
plus a rich player-list projection (club/age/nationality/goals/assists/xg/xa)
for the frontend list view (Phase 12/13).
"""

from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.connection import get_session
from db import models
from rating.ability import min_coverage, coverage_tier

router = APIRouter(prefix="/ratings", tags=["ratings"])


class RatingOut(BaseModel):
    player_id: int
    full_name: str
    name_zh: str | None = None
    position: str | None = None
    club: str | None = None
    age: int | None = None
    nationality: str | None = None
    overall_score: float | None = None
    ability_score: float | None = None
    potential_score: float | None = None
    base_potential_score: float | None = None
    data_coverage: float | None = None
    confidence: float | None = None
    is_formal: bool = False
    coverage_tier: str = "insufficient_data"
    scoring: float | None = None
    creating: float | None = None
    progression: float | None = None
    ball_control: float | None = None
    dribbling: float | None = None
    defending: float | None = None
    pressing_proxy: float | None = None
    aerial: float | None = None
    model_value_eur: float | None = None
    goals: float | None = None
    assists: float | None = None
    xg: float | None = None
    xa: float | None = None


def get_db():
    with get_session() as session:
        yield session


def _f(v):
    return float(v) if v is not None else None


def _age(dob) -> int | None:
    if not dob:
        return None
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


@router.get("", response_model=list[RatingOut])
def list_ratings(
    search: str = Query(None, description="Name search"),
    position: str = Query(None),
    club: str = Query(None, description="Club name (partial match)"),
    nationality: str = Query(None),
    age_min: int = Query(None),
    age_max: int = Query(None),
    min_rating: float = Query(None),
    sort_by: str = Query("overall_score"),
    sort_dir: str = Query("desc"),
    limit: int = Query(200, le=500),
    db: Session = Depends(get_db),
):
    q = (
        select(
            models.PlayerDimensionScore,
            models.Player.full_name, models.Player.name_zh,
            models.Player.date_of_birth, models.Player.nationality,
            models.PlayerMarketValue.value_eur,
            models.PlayerStats.goals, models.PlayerStats.assists,
            models.PlayerStats.xg, models.PlayerStats.xa,
            models.Club.name.label("club_name"),
        )
        .join(models.Player, models.Player.id == models.PlayerDimensionScore.player_id)
        .outerjoin(
            models.PlayerMarketValue,
            (models.PlayerMarketValue.player_id == models.PlayerDimensionScore.player_id)
            & (models.PlayerMarketValue.provider == "MODEL")
            & (models.PlayerMarketValue.valuation_type == "model_value"),
        )
        .outerjoin(
            models.PlayerStats,
            (models.PlayerStats.player_id == models.PlayerDimensionScore.player_id)
            & (models.PlayerStats.season == "2025/26"),
        )
        .outerjoin(
            models.PlayerClubHistory,
            (models.PlayerClubHistory.player_id == models.Player.id)
            & (models.PlayerClubHistory.is_current.is_(True)),
        )
        .outerjoin(models.Club, models.Club.id == models.PlayerClubHistory.club_id)
    )

    if search:
        q = q.where(models.Player.full_name.ilike(f"%{search}%"))
    if position:
        q = q.where(models.PlayerDimensionScore.position == position)
    if club:
        q = q.where(models.Club.name.ilike(f"%{club}%"))
    if nationality:
        q = q.where(models.Player.nationality == nationality)
    if age_min is not None or age_max is not None:
        # age filter via date_of_birth bounds (approximate year band)
        today = date.today()
        if age_min is not None:
            q = q.where(models.Player.date_of_birth <= date(today.year - age_min, today.month, today.day))
        if age_max is not None:
            q = q.where(models.Player.date_of_birth >= date(today.year - age_max - 1, today.month, today.day))
    if min_rating is not None:
        q = q.where(models.PlayerDimensionScore.overall_score >= min_rating)

    # sanitized sort (numeric columns default desc)
    allowed = {"overall_score", "ability_score", "potential_score", "model_value_eur",
               "goals", "assists", "xg", "xa", "data_coverage", "full_name", "age", "position"}
    if sort_by not in allowed:
        sort_by = "overall_score"
    col = getattr(models.PlayerDimensionScore, sort_by) if sort_by in (
        "overall_score", "ability_score", "potential_score", "data_coverage",
    ) else None
    if col is None and sort_by == "model_value_eur":
        col = models.PlayerMarketValue.value_eur
    if col is None and sort_by in ("goals", "assists", "xg", "xa"):
        col = getattr(models.PlayerStats, sort_by)
    if col is None and sort_by == "full_name":
        col = models.Player.full_name
    if col is None:
        col = models.PlayerDimensionScore.overall_score
    q = q.order_by(col.desc() if sort_dir.lower() == "desc" else col.asc()).limit(limit)

    rows = db.execute(q).all()
    return [
        RatingOut(
            player_id=r.PlayerDimensionScore.player_id,
            full_name=r.full_name,
            name_zh=r.name_zh,
            position=r.PlayerDimensionScore.position,
            club=r.club_name,
            age=_age(r.date_of_birth),
            nationality=r.nationality,
            overall_score=_f(r.PlayerDimensionScore.overall_score),
            ability_score=_f(r.PlayerDimensionScore.ability_score),
            potential_score=_f(r.PlayerDimensionScore.potential_score),
            base_potential_score=_f(r.PlayerDimensionScore.base_potential_score),
            data_coverage=_f(r.PlayerDimensionScore.data_coverage),
            confidence=_f(r.PlayerDimensionScore.confidence),
            coverage_tier=coverage_tier(_f(r.PlayerDimensionScore.data_coverage)),
            is_formal=coverage_tier(_f(r.PlayerDimensionScore.data_coverage)) == "eligible",
            scoring=_f(r.PlayerDimensionScore.scoring_score),
            creating=_f(r.PlayerDimensionScore.creating_score),
            progression=_f(r.PlayerDimensionScore.progression_score),
            ball_control=_f(r.PlayerDimensionScore.ball_control_score),
            dribbling=_f(r.PlayerDimensionScore.dribbling_score),
            defending=_f(r.PlayerDimensionScore.defending_score),
            pressing_proxy=_f(r.PlayerDimensionScore.pressing_proxy_score),
            aerial=_f(r.PlayerDimensionScore.aerial_score),
            model_value_eur=_f(r.value_eur),
            goals=_f(r.goals),
            assists=_f(r.assists),
            xg=_f(r.xg),
            xa=_f(r.xa),
        )
        for r in rows
    ]

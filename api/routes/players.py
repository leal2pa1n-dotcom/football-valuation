"""
Player endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session, selectinload

from db.connection import get_session
from db import models
from api.schemas import PlayerSummary, PlayerDetail
from providers.mapper import source_chain
from rating.ability import normalize_fm_bucket

router = APIRouter(prefix="/players", tags=["players"])


def get_db():
    with get_session() as session:
        yield session


@router.get("", response_model=list[PlayerSummary])
def list_players(
    league: str = Query(None, description="Competition name (e.g. Premier League)"),
    club: str = Query(None, description="Club name filter"),
    position: str = Query(None, description="Position filter (GK/DEF/MID/FWD)"),
    search: str = Query(None, description="Name search"),
    limit: int = Query(50, le=200),
    db: Session = Depends(get_db),
):
    """List players with optional filters and current club + latest valuation."""
    q = select(models.Player).options(selectinload(models.Player.club_history))

    if search:
        q = q.where(models.Player.full_name.ilike(f"%{search}%"))
    if position:
        q = q.where(models.Player.position == position)

    if club or league:
        # join through current club history
        q = q.join(models.PlayerClubHistory,
                   models.PlayerClubHistory.player_id == models.Player.id)
        q = q.where(models.PlayerClubHistory.is_current.is_(True))
        q = q.join(models.Club, models.Club.id == models.PlayerClubHistory.club_id)
        if club:
            q = q.where(models.Club.name.ilike(f"%{club}%"))
        if league:
            # league filter via competition on stats or club country; here by club country
            pass

    players = db.execute(q.limit(limit)).scalars().unique().all()

    result = []
    for p in players:
        current_club = None
        for ch in p.club_history:
            if ch.is_current:
                current_club = ch.club.name if ch.club else None
                break
        latest = db.execute(
            select(models.PlayerMarketValue)
            .where(models.PlayerMarketValue.player_id == p.id)
            .order_by(models.PlayerMarketValue.valuation_date.desc())
            .limit(1)
        ).scalar_one_or_none()

        result.append(PlayerSummary(
            id=p.id, full_name=p.full_name, name_zh=p.name_zh,
            first_name=p.first_name,
            last_name=p.last_name, date_of_birth=p.date_of_birth,
            nationality=p.nationality, position=p.position,
            preferred_foot=p.preferred_foot, height_cm=p.height_cm,
            photo_url=p.photo_url, current_club=current_club,
            latest_market_value_eur=float(latest.value_eur) if latest and latest.value_eur else None,
            latest_valuation_date=latest.valuation_date if latest else None,
        ))
    return result


@router.get("/{player_id}", response_model=PlayerDetail)
def get_player(player_id: int, db: Session = Depends(get_db)):
    """Full player detail: external IDs, club history, stats, market values."""
    player = db.execute(
        select(models.Player)
        .where(models.Player.id == player_id)
        .options(
            selectinload(models.Player.external_ids),
            selectinload(models.Player.club_history).selectinload(models.PlayerClubHistory.club),
            selectinload(models.Player.stats),
            selectinload(models.Player.market_values),
        )
    ).scalar_one_or_none()

    if not player:
        raise HTTPException(status_code=404, detail="Player not found")

    return PlayerDetail(
        id=player.id, full_name=player.full_name, name_zh=player.name_zh,
        first_name=player.first_name,
        last_name=player.last_name, date_of_birth=player.date_of_birth,
        nationality=player.nationality, position=player.position,
        preferred_foot=player.preferred_foot, height_cm=player.height_cm,
        photo_url=player.photo_url,
        external_ids=[{"provider": e.provider, "id": e.provider_player_id} for e in player.external_ids],
        club_history=[{
            "club": ch.club.name if ch.club else None,
            "start_date": ch.start_date, "end_date": ch.end_date,
            "shirt_number": ch.shirt_number, "is_current": ch.is_current,
        } for ch in player.club_history],
        stats=[{
            "season": s.season, "club_id": s.club_id, "competition_id": s.competition_id,
            "appearances": s.appearances, "goals": s.goals, "assists": s.assists,
            "rating": float(s.rating) if s.rating else None,
        } for s in player.stats],
        market_values=[{
            "date": mv.valuation_date, "provider": mv.provider,
            "type": mv.valuation_type, "value_eur": float(mv.value_eur) if mv.value_eur else None,
        } for mv in player.market_values],
    )


# ── Phase 12: player sub-resources ─────────────────────────────────────────────

def _f(v):
    return float(v) if v is not None else None


def _season_id(db: Session, label: str | None) -> int | None:
    if not label:
        return None
    return db.execute(
        select(models.Season.id).where(models.Season.label == label)
    ).scalar_one_or_none()


@router.get("/{player_id}/ratings")
def player_ratings(player_id: int, season: str = Query("2025/26"),
                   db: Session = Depends(get_db)):
    """Performance (8-dim) + ability + potential for one player/season."""
    ds = db.execute(
        select(models.PlayerDimensionScore).where(
            models.PlayerDimensionScore.player_id == player_id,
            models.PlayerDimensionScore.season == season,
        )
    ).scalar_one_or_none()
    if not ds:
        raise HTTPException(404, "No rating for this player/season")
    return {
        "player_id": player_id, "season": season, "position": ds.position,
        "overall_score": _f(ds.overall_score),
        "ability_score": _f(ds.ability_score),
        "potential_score": _f(ds.potential_score),
        "data_coverage": _f(ds.data_coverage),
        "confidence": _f(ds.confidence),
        "dimensions": {
            "SCORING": _f(ds.scoring_score), "CREATING": _f(ds.creating_score),
            "PROGRESSION": _f(ds.progression_score), "BALL_CONTROL": _f(ds.ball_control_score),
            "DRIBBLING": _f(ds.dribbling_score), "DEFENDING": _f(ds.defending_score),
            "PRESSING_PROXY": _f(ds.pressing_proxy_score), "AERIAL": _f(ds.aerial_score),
        },
    }


@router.get("/{player_id}/history")
def player_history(player_id: int, db: Session = Depends(get_db)):
    """Season-by-season rating trend (performance + ability + potential)."""
    rows = db.execute(
        select(models.PlayerDimensionScore)
        .where(models.PlayerDimensionScore.player_id == player_id)
        .order_by(models.PlayerDimensionScore.season)
    ).scalars().all()
    if not rows:
        raise HTTPException(404, "No rating history for this player")
    return {
        "player_id": player_id,
        "history": [{
            "season": ds.season, "position": ds.position,
            "overall_score": _f(ds.overall_score),
            "ability_score": _f(ds.ability_score),
            "potential_score": _f(ds.potential_score),
            "data_coverage": _f(ds.data_coverage),
            "confidence": _f(ds.confidence),
        } for ds in rows],
    }


@router.get("/{player_id}/radar")
def player_radar(player_id: int, season: str = Query("2025/26"),
                 db: Session = Depends(get_db)):
    """Radar-chart payload (ECharts-ready): dimensions as [{name, value}]."""
    ds = db.execute(
        select(models.PlayerDimensionScore).where(
            models.PlayerDimensionScore.player_id == player_id,
            models.PlayerDimensionScore.season == season,
        )
    ).scalar_one_or_none()
    if not ds:
        raise HTTPException(404, "No rating for this player/season")
    dims = {
        "SCORING": _f(ds.scoring_score), "CREATING": _f(ds.creating_score),
        "PROGRESSION": _f(ds.progression_score), "BALL_CONTROL": _f(ds.ball_control_score),
        "DRIBBLING": _f(ds.dribbling_score), "DEFENDING": _f(ds.defending_score),
        "PRESSING_PROXY": _f(ds.pressing_proxy_score), "AERIAL": _f(ds.aerial_score),
    }
    return {
        "player_id": player_id, "position": ds.position,
        "overall_score": _f(ds.overall_score),
        "ability_score": _f(ds.ability_score),
        "potential_score": _f(ds.potential_score),
        "base_potential_score": _f(ds.base_potential_score),
        "data_coverage": _f(ds.data_coverage),
        "confidence": _f(ds.confidence),
        "dimensions": [{"name": k, "value": v} for k, v in dims.items() if v is not None],
    }


@router.get("/{player_id}/attributes/fm")
def player_fm_attributes(player_id: int, db: Session = Depends(get_db)):
    rows = db.execute(
        select(models.FmAttribute).where(models.FmAttribute.player_id == player_id)
    ).scalars().all()
    if not rows:
        raise HTTPException(404, "No FM attributes for this player")
    return [{
        "edition": r.edition, "ca": r.ca, "pa": r.pa, "position": r.position,
        "club": r.club, "technical": r.technical, "mental": r.mental,
        "physical": r.physical, "goalkeeping": r.goalkeeping,
        "normalized": {                       # 1-20 → 0-100 (spec §17)
            "technical": normalize_fm_bucket(r.technical),
            "mental": normalize_fm_bucket(r.mental),
            "physical": normalize_fm_bucket(r.physical),
            "goalkeeping": normalize_fm_bucket(r.goalkeeping),
        },
    } for r in rows]


@router.get("/{player_id}/attributes/sofifa")
def player_sofifa_attributes(player_id: int, db: Session = Depends(get_db)):
    rows = db.execute(
        select(models.SofifaAttribute).where(models.SofifaAttribute.player_id == player_id)
    ).scalars().all()
    if not rows:
        raise HTTPException(404, "No Sofifa attributes for this player")
    return [{
        "edition": r.edition, "overall": r.overall, "potential": r.potential,
        "pace": r.pace, "shooting": r.shooting, "passing": r.passing,
        "dribbling": r.dribbling, "defending": r.defending, "physical": r.physical,
        "attributes": r.attributes,
    } for r in rows]


@router.get("/{player_id}/metrics")
def player_metrics(player_id: int, season: str = Query("2025/26"),
                   db: Session = Depends(get_db)):
    """Resolved canonical metrics (best source value per metric)."""
    sid = _season_id(db, season)
    rows = db.execute(
        select(models.MetricProvenance).where(
            models.MetricProvenance.player_id == player_id,
            models.MetricProvenance.season_id == sid,
        )
    ).scalars().all()
    if not rows:
        raise HTTPException(404, "No metrics for this player/season")
    grouped: dict[str, list] = {}
    for m in rows:
        grouped.setdefault(m.metric_name, []).append(m)
    metrics = {}
    for metric, ms in grouped.items():
        chain = source_chain(metric)
        rank = {p: i for i, p in enumerate(chain)}
        best = min(ms, key=lambda m: rank.get(m.source_provider, len(chain)))
        metrics[metric] = {
            "value": _f(best.value), "source_provider": best.source_provider,
            "source_type": best.source_type,
        }
    return {"player_id": player_id, "season": season, "metrics": metrics}


@router.get("/{player_id}/sources")
def player_sources(player_id: int, season: str = Query("2025/26"),
                   db: Session = Depends(get_db)):
    """Full source lineage (every canonical_metrics row for this player)."""
    sid = _season_id(db, season)
    rows = db.execute(
        select(models.MetricProvenance).where(
            models.MetricProvenance.player_id == player_id,
            models.MetricProvenance.season_id == sid,
        )
    ).scalars().all()
    return {
        "player_id": player_id, "season": season,
        "sources": [{
            "metric_name": m.metric_name, "value": _f(m.value),
            "source_provider": m.source_provider, "source_type": m.source_type,
            "confidence": _f(m.confidence),
        } for m in rows],
    }


@router.get("/{player_id}/market-value")
def player_market_value(player_id: int, db: Session = Depends(get_db)):
    """Latest valuation (any provider) + latest MODEL estimate."""
    latest = db.execute(
        select(models.PlayerMarketValue)
        .where(models.PlayerMarketValue.player_id == player_id)
        .order_by(models.PlayerMarketValue.valuation_date.desc())
        .limit(1)
    ).scalar_one_or_none()
    model = db.execute(
        select(models.PlayerMarketValue)
        .where(models.PlayerMarketValue.player_id == player_id,
               models.PlayerMarketValue.provider == "MODEL")
        .order_by(models.PlayerMarketValue.valuation_date.desc())
        .limit(1)
    ).scalar_one_or_none()

    def _mv(m):
        return {
            "valuation_date": m.valuation_date, "provider": m.provider,
            "valuation_type": m.valuation_type,
            "value_eur": _f(m.value_eur), "currency": m.currency,
        } if m else None

    return {"player_id": player_id, "latest": _mv(latest), "model": _mv(model)}

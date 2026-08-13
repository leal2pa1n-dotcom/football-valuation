"""
Market value endpoints.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from db.connection import get_session
from db import models
from api.schemas import MarketValueOut

router = APIRouter(prefix="/market-values", tags=["market-values"])


def get_db():
    with get_session() as session:
        yield session


@router.get("", response_model=list[MarketValueOut])
def list_market_values(
    player_id: int = Query(None),
    provider: str = Query(None, description="TM / CIES / KPMG / MODEL"),
    as_of: str = Query(None, description="Date filter (YYYY-MM-DD)"),
    limit: int = Query(100, le=500),
    db: Session = Depends(get_db),
):
    """List market valuations, optionally filtered by player/provider/date."""
    q = (
        select(models.PlayerMarketValue, models.Player.full_name.label("player_name"))
        .join(models.Player, models.Player.id == models.PlayerMarketValue.player_id)
    )
    if player_id:
        q = q.where(models.PlayerMarketValue.player_id == player_id)
    if provider:
        q = q.where(models.PlayerMarketValue.provider == provider.upper())
    if as_of:
        q = q.where(models.PlayerMarketValue.valuation_date == as_of)

    q = q.order_by(models.PlayerMarketValue.valuation_date.desc()).limit(limit)
    rows = db.execute(q).all()

    return [
        MarketValueOut(
            player_id=mv.player_id, player_name=name,
            valuation_date=mv.valuation_date, provider=mv.provider,
            valuation_type=mv.valuation_type,
            value_eur=float(mv.value_eur) if mv.value_eur else None,
            currency=mv.currency, confidence=float(mv.confidence) if mv.confidence else None,
            source_url=mv.source_url,
        )
        for mv, name in rows
    ]


@router.get("/history/{player_id}", response_model=list[MarketValueOut])
def market_value_history(
    player_id: int,
    provider: str = Query(None),
    db: Session = Depends(get_db),
):
    """Full valuation history for one player."""
    q = (
        select(models.PlayerMarketValue)
        .where(models.PlayerMarketValue.player_id == player_id)
        .order_by(models.PlayerMarketValue.valuation_date)
    )
    if provider:
        q = q.where(models.PlayerMarketValue.provider == provider.upper())
    mvs = db.execute(q).scalars().all()
    return [
        MarketValueOut(
            player_id=mv.player_id, valuation_date=mv.valuation_date,
            provider=mv.provider, valuation_type=mv.valuation_type,
            value_eur=float(mv.value_eur) if mv.value_eur else None,
            currency=mv.currency, confidence=float(mv.confidence) if mv.confidence else None,
            source_url=mv.source_url,
        )
        for mv in mvs
    ]

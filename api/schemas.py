"""
Pydantic response schemas for the valuation API.
"""

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class PlayerBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    name_zh: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    date_of_birth: Optional[date] = None
    nationality: Optional[str] = None
    position: Optional[str] = None
    preferred_foot: Optional[str] = None
    height_cm: Optional[int] = None
    photo_url: Optional[str] = None


class PlayerSummary(PlayerBase):
    """Player with current club and latest market value."""
    current_club: Optional[str] = None
    latest_market_value_eur: Optional[float] = None
    latest_valuation_date: Optional[date] = None


class PlayerDetail(PlayerBase):
    """Full player with external IDs, club history, stats, and values."""
    external_ids: list[dict] = []
    club_history: list[dict] = []
    stats: list[dict] = []
    market_values: list[dict] = []


class MarketValueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    player_id: int
    player_name: Optional[str] = None
    valuation_date: date
    provider: str
    valuation_type: str
    value_eur: Optional[float] = None
    currency: str = "EUR"
    confidence: Optional[float] = None
    source_url: Optional[str] = None


class ClubOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    short_name: Optional[str] = None
    country: Optional[str] = None
    logo_url: Optional[str] = None

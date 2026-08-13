"""
Club endpoints.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.connection import get_session
from db import models
from api.schemas import ClubOut

router = APIRouter(prefix="/clubs", tags=["clubs"])


def get_db():
    with get_session() as session:
        yield session


@router.get("", response_model=list[ClubOut])
def list_clubs(
    country: str = Query(None),
    limit: int = Query(50, le=200),
    db: Session = Depends(get_db),
):
    q = select(models.Club)
    if country:
        q = q.where(models.Club.country == country)
    clubs = db.execute(q.limit(limit)).scalars().all()
    return clubs

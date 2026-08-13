"""
Competition / League Registry endpoints — expose the self-maintained league
hierarchy (code / country / pyramid_level / coverage_priority / providers)
plus the coverage-tier definitions, so the frontend can present it.
"""

import json
import os

from fastapi import APIRouter
from sqlalchemy import select

from db import models
from db.connection import get_session

router = APIRouter(prefix="/competitions", tags=["competitions"])

CONFIG_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "config",
)


def _load(name):
    with open(os.path.join(CONFIG_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


@router.get("")
def list_competitions():
    """Return the League Registry (55+ competitions) + coverage tiers,
    with each competition's DB import status overlaid."""
    registry = _load("leagues.json")
    tiers = _load("coverage_priority.json")

    with get_session() as s:
        imported = {
            code for code in s.execute(select(models.Competition.code)).scalars() if code
        }

    return {
        "tiers": tiers,
        "competitions": [
            {**lg, "imported": lg["code"] in imported}
            for lg in registry["leagues"]
        ],
    }

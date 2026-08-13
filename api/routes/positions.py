"""
Position model endpoints — expose position weights (spec §12) so the frontend
can identify each position's *core abilities* for comparison views.
"""

import json
import os

from fastapi import APIRouter

router = APIRouter(prefix="/positions", tags=["positions"])

CONFIG_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "config",
)


@router.get("/weights")
def position_weights():
    """Return position_weights.json (dimensions + per-position weights)."""
    with open(os.path.join(CONFIG_DIR, "position_weights.json"), "r", encoding="utf-8") as f:
        return json.load(f)

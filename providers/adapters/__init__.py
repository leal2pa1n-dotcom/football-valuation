"""Concrete FootballDataProvider adapters."""

from providers.adapters.disabled import SofaScoreProvider
from providers.adapters.fbref import FbrefProvider
from providers.adapters.fotmob import FotmobProvider
from providers.adapters.fpl import FplProvider
from providers.adapters.statsbomb import StatsBombProvider
from providers.adapters.game_models import FmProvider, SofifaProvider

__all__ = [
    "FplProvider",
    "StatsBombProvider",
    "FbrefProvider",
    "FotmobProvider",
    "SofaScoreProvider",
    "FmProvider",
    "SofifaProvider",
]

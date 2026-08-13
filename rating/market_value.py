"""
Market value model — rating → market value, adjusted by age and league.

    market_value_eur = base_value(rating) × age_multiplier × league_multiplier

base_value uses a power law calibrated to realistic transfer values:
    rating 50 → ~€3M   (league average)
    rating 70 → ~€22M  (good starter)
    rating 80 → ~€50M  (very good)
    rating 90 → ~€102M (elite)
    rating 95 → ~€141M (world class)
"""

import json
import os
from datetime import date

CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")


def _load(name):
    with open(os.path.join(CONFIG_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


def base_value(rating: float) -> float:
    """Power-law mapping from 0-100 rating to base market value (EUR)."""
    if rating is None:
        rating = 50.0
    rating = max(10.0, min(100.0, rating))
    return 3_000_000 * (rating / 50.0) ** 6


def age_multiplier(age: int | None) -> float:
    """Age multiplier from age_curve.json."""
    cfg = _load("age_curve.json")
    if age is None:
        return cfg["default"]
    for band in cfg["curve"]:
        if band["min_age"] <= age <= band["max_age"]:
            return band["multiplier"]
    return cfg["default"]


def league_multiplier(league: str | None) -> float:
    """League strength multiplier from league_strength.json."""
    cfg = _load("league_strength.json")
    if not league:
        return cfg["default"]
    return cfg["leagues"].get(league, cfg["default"])


def _load_factors() -> dict:
    return _load("valuation_factors.json")


def contract_multiplier(contract_years: float | None) -> float:
    """Contract-length multiplier (Phase 11): short contract → lower value.

    A player in their final contract year has depressed resale value (club loses
    leverage); a long contract adds a small stability premium. No contract info
    → neutral 1.0.
    """
    if contract_years is None:
        return 1.0
    for band in _load_factors()["contract_years"]:
        if contract_years <= band["max_years"]:
            return band["multiplier"]
    return 1.0


def international_multiplier(nationality: str | None) -> float:
    """International-level multiplier (Phase 11): elite national team → premium.

    A player capped for a top national side commands a visibility/marketing
    premium. Unknown/minnow nationalities → neutral 1.0.
    """
    if not nationality:
        return 1.0
    for tier, meta in _load_factors()["international_tiers"].items():
        if nationality in meta.get("nationalities", []):
            return meta["multiplier"]
    return 1.0


def minutes_multiplier(minutes) -> float:
    """Playing-time factor (Phase 20/B1): few minutes → unproven → discount."""
    if minutes is None:
        return 1.0
    for band in _load_factors()["minutes_factors"]:
        if float(minutes) <= band["max_minutes"]:
            return band["multiplier"]
    return 1.0


def club_level_multiplier(club: str | None) -> float:
    """Club-level factor (Phase 20/B1): top clubs command a visibility premium."""
    if not club:
        return 1.0
    cfg = _load_factors()["club_levels"]
    return cfg["clubs"].get(club, cfg["default"])


def _effective_rating(features: dict) -> float | None:
    """Blend performance + ability + potential into one valuation rating.

    spec §20 — the market value model takes all three ratings, not just
    performance. Missing ratings are dropped (weight renormalized), so with only
    a performance rating this degenerates to exactly that rating.
    """
    w = _load_factors().get("rating_blend", {"performance": 0.5, "ability": 0.3, "potential": 0.2})
    total = 0.0
    wsum = 0.0
    for key, feat_key in (("performance", "rating"), ("ability", "ability"), ("potential", "potential")):
        val = features.get(feat_key)
        if val is not None:
            total += float(val) * w[key]
            wsum += w[key]
    return (total / wsum) if wsum else None


def _trained_model_path():
    return os.path.join(CONFIG_DIR, "valuation_model.json")


def _trained_predict(rating, age, position):
    """Predict using the trained regression model (if it exists)."""
    path = _trained_model_path()
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        model = json.load(f)
    coef = model["coefficients"]
    positions = ["GK", "DEF", "MID", "FWD"]
    pos = position or "MID"
    pos_dummies = [1.0 if pos == p else 0.0 for p in positions]
    row = [1.0, float(rating), float(age), float(age) * float(age)] + pos_dummies
    log_value = sum(c * f for c, f in zip(coef, row))
    import math
    return math.exp(log_value)


def compute_market_value(features: dict) -> dict:
    """
    Standalone valuation from a feature dict — independent of the rating engine.

    features keys (rating required, the rest optional):
        rating:           float  0-100 performance rating
        age:              int | None
        league:           str | None
        position:         str | None
        contract_years:   float | None   years remaining (→ contract_multiplier)
        nationality:      str | None     (→ international_multiplier)

    Uses the trained regression model when available (config/valuation_model.json);
    otherwise falls back to the power-law model.
    """
    rating = _effective_rating(features)
    age = features.get("age")
    league = features.get("league")
    position = features.get("position")
    contract_years = features.get("contract_years")
    nationality = features.get("nationality")
    minutes = features.get("minutes")
    club = features.get("club")

    if rating is None:
        rating = 50.0
    if age is None:
        age = 25

    trained = _trained_predict(rating, age, position)
    if trained is not None:
        league_m = league_multiplier(league)
        contract_m = contract_multiplier(contract_years)
        intl_m = international_multiplier(nationality)
        min_m = minutes_multiplier(minutes)
        club_m = club_level_multiplier(club)
        return {
            "base_value_eur": round(trained),
            "age_multiplier": None,
            "league_multiplier": league_m,
            "contract_multiplier": contract_m,
            "international_multiplier": intl_m,
            "minutes_multiplier": min_m,
            "club_level_multiplier": club_m,
            "market_value_eur": round(trained * league_m * contract_m * intl_m * min_m * club_m),
            "model": "trained",
        }

    base = base_value(rating)
    age_m = age_multiplier(age)
    league_m = league_multiplier(league)
    contract_m = contract_multiplier(contract_years)
    intl_m = international_multiplier(nationality)
    min_m = minutes_multiplier(minutes)
    club_m = club_level_multiplier(club)
    value = base * age_m * league_m * contract_m * intl_m * min_m * club_m
    return {
        "base_value_eur": round(base),
        "age_multiplier": age_m,
        "league_multiplier": league_m,
        "contract_multiplier": contract_m,
        "international_multiplier": intl_m,
        "minutes_multiplier": min_m,
        "club_level_multiplier": club_m,
        "market_value_eur": round(value),
        "model": "power_law",
    }


def age_from_dob(dob) -> int | None:
    """Compute age from a date-of-birth (date object or ISO string)."""
    if not dob:
        return None
    if isinstance(dob, str):
        try:
            dob = date.fromisoformat(dob[:10])
        except ValueError:
            return None
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

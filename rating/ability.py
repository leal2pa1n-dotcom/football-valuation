"""
Game-ability (FM + Sofifa) + three-rating fusion (spec §19, Phase 10+).

Two layers:

1. **Game ability** — FM CA/PA (1-200) and Sofifa overall/potential (0-99)
   normalized to 0-100 and blended. This is *game* ability, distinct from the
   on-pitch performance rating.

2. **Three-rating fusion** — the final Ability / Potential ratings:
       Ability   = blend(Performance, game ability)        (weights in config)
       Potential = blend(game potential, performance trajectory) × age curve

All weights come from `config/rating_model.json` (configurable, not hardcoded).
"""

from __future__ import annotations

import json
import os

from sqlalchemy import select

from db import models

CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")


def _load(name):
    with open(os.path.join(CONFIG_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


# ── normalizers ───────────────────────────────────────────────────────────────

def normalize_ca(ca) -> float | None:
    """FM current/potential ability (1-200) → 0-100."""
    if ca is None:
        return None
    try:
        v = float(ca)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    return round(max(0.0, min(100.0, v / 200.0 * 100.0)), 2)


def normalize_sofifa(overall) -> float | None:
    """Sofifa (EA FC) overall/potential (0-99) → 0-100."""
    if overall is None:
        return None
    try:
        v = float(overall)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    return round(max(0.0, min(100.0, v / 99.0 * 100.0)), 2)


def normalize_fm_attribute(raw) -> float | None:
    """FM 1-20 attribute → 0-100 (spec §17: (raw - 1) / 19 * 100)."""
    if raw is None:
        return None
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None
    if v < 1:
        return None
    return round(max(0.0, min(100.0, (v - 1.0) / 19.0 * 100.0)), 1)


def normalize_fm_bucket(bucket: dict | None) -> dict | None:
    """Normalize every attribute in an FM bucket (technical/mental/…)."""
    if not bucket:
        return None
    out = {k: normalize_fm_attribute(v) for k, v in bucket.items()}
    return {k: v for k, v in out.items() if v is not None} or None


# ── game ability (FM + Sofifa) ────────────────────────────────────────────────

def _weighted_blend(pairs) -> float | None:
    """Weighted average over (value, weight) pairs, dropping missing values."""
    total = 0.0
    wsum = 0.0
    for val, w in pairs:
        if val is not None:
            total += val * w
            wsum += w
    return round(total / wsum, 2) if wsum else None


def game_ability_score(fm_ca=None, sofifa_overall=None) -> float | None:
    """Blended game ability from FM CA + Sofifa overall (FM 0.6 / Sofifa 0.4)."""
    w = _load("rating_model.json")["game_blend"]
    return _weighted_blend([
        (normalize_ca(fm_ca), w["fm"]),
        (normalize_sofifa(sofifa_overall), w["sofifa"]),
    ])


def game_potential_score(fm_pa=None, sofifa_potential=None) -> float | None:
    """Blended game potential from FM PA + Sofifa potential (FM 0.6 / Sofifa 0.4)."""
    w = _load("rating_model.json")["game_blend"]
    return _weighted_blend([
        (normalize_ca(fm_pa), w["fm"]),
        (normalize_sofifa(sofifa_potential), w["sofifa"]),
    ])


def min_coverage() -> float:
    """Minimum data coverage for a *formal* rating/ranking (spec §14/A6)."""
    return _load("rating_model.json").get("min_coverage", 0.6)


# ── three-rating fusion (spec §19) ────────────────────────────────────────────

def ability_rating(performance, game_ability) -> float | None:
    """Final Ability = blend(performance rating, game ability). Missing inputs
    are dropped (no 0/50 fill); the remaining value stands alone."""
    cfg = _load("rating_model.json")["ability"]
    if performance is None and game_ability is None:
        return None
    if performance is None:
        return round(game_ability, 2)
    if game_ability is None:
        return round(performance, 2)
    wp, wg = cfg["performance"], cfg["game"]
    return round((performance * wp + game_ability * wg) / (wp + wg), 2)


def age_potential_multiplier(age) -> float:
    """Young players get a potential premium, old players a discount."""
    if age is None:
        return 1.0
    for band in _load("rating_model.json")["age_potential_curve"]:
        if age <= band["max_age"]:
            return band["multiplier"]
    return 1.0


def base_potential(game_potential) -> float | None:
    """Base (raw) unified potential = FM 60% + Sofifa 40% (the `game_potential`
    already blends them). NEVER modified by age — preserved unchanged (spec §18)."""
    return game_potential


def development_score(base_potential, age=None) -> float | None:
    """Development score = base potential × age curve (raw potential preserved)."""
    if base_potential is None:
        return None
    return round(min(100.0, base_potential * age_potential_multiplier(age)), 2)


def potential_rating(game_potential, performance=None, age=None) -> float | None:
    """Final Potential = development score (base potential × age curve).

    `performance` is accepted for backward compatibility but is no longer part of
    Potential (spec A3 — Potential is FM/Sofifa game potential only).
    """
    return development_score(base_potential(game_potential), age)


def coverage_tier(coverage) -> str:
    """Three-tier coverage gate (spec §19/A6):
    ≥0.60 → 'eligible'; 0.40–0.60 → 'low_confidence'; <0.40 → 'insufficient_data'.
    """
    if coverage is None:
        return "insufficient_data"
    gate = _load("rating_model.json").get("coverage_gate", {"eligible": 0.60, "low_confidence": 0.40})
    if coverage >= gate["eligible"]:
        return "eligible"
    if coverage >= gate["low_confidence"]:
        return "low_confidence"
    return "insufficient_data"


# ── load game ability from DB ─────────────────────────────────────────────────

def load_game_ability(player_ids: set[int]) -> dict[int, dict]:
    """Load FM/Sofifa game ability+potential per player. Returns
    {player_id: {"ability": float|None, "potential": float|None, "source": str}}.

    Reads the latest FM and Sofifa attribute rows for each player and blends
    across the two models where both are present. ORM attribute values are
    extracted into plain dicts *inside* the session so nothing lazy-loads after
    it closes.
    """
    out: dict[int, dict] = {pid: {"ability": None, "potential": None, "source": None}
                            for pid in player_ids}

    from db.connection import get_session
    with get_session() as s:
        fm_data: dict[int, dict] = {}
        for r in s.execute(
            select(models.FmAttribute).where(models.FmAttribute.player_id.in_(player_ids))
        ).scalars().all():
            cur = fm_data.get(r.player_id)
            entry = {"ca": r.ca, "pa": r.pa, "edition": r.edition or ""}
            if cur is None or entry["edition"] >= cur["edition"]:
                fm_data[r.player_id] = entry

        sf_data: dict[int, dict] = {}
        for r in s.execute(
            select(models.SofifaAttribute).where(models.SofifaAttribute.player_id.in_(player_ids))
        ).scalars().all():
            cur = sf_data.get(r.player_id)
            entry = {"overall": r.overall, "potential": r.potential, "edition": r.edition or ""}
            if cur is None or entry["edition"] >= cur["edition"]:
                sf_data[r.player_id] = entry

    for pid in player_ids:
        fm = fm_data.get(pid)
        sf = sf_data.get(pid)
        if fm is None and sf is None:
            continue
        out[pid]["ability"] = game_ability_score(
            fm_ca=fm["ca"] if fm else None,
            sofifa_overall=sf["overall"] if sf else None,
        )
        out[pid]["potential"] = game_potential_score(
            fm_pa=fm["pa"] if fm else None,
            sofifa_potential=sf["potential"] if sf else None,
        )
        sources = [x for x in (("fm" if fm else None), ("sofifa" if sf else None)) if x]
        out[pid]["source"] = "+".join(sources)
    return out


if __name__ == "__main__":
    import json
    print(json.dumps({
        "game_ability(150,88)": game_ability_score(150, 88),
        "ability(performance=70, game=90)": ability_rating(70.0, 90.0),
        "ability(performance=70, game=None)": ability_rating(70.0, None),
        "potential(game=88, perf=65, age=20)": potential_rating(88.0, 65.0, 20),
        "potential(game=88, perf=65, age=31)": potential_rating(88.0, 65.0, 31),
        "fm_attr(20)": normalize_fm_attribute(20),
    }, indent=2))

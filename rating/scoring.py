"""
Dimension scoring → overall rating, with weight renormalization,
data coverage, and confidence.

Key rules (per the 100-field model):
  - Missing data is NEVER filled with 0 or 50. Weights are renormalized:
      * within a dimension → over the available stat weights
      * across dimensions → over the dimensions that have ANY data
  - data_coverage = weighted fraction of the ideal data we actually have.
  - confidence = coverage scaled by sample minutes.
"""

import json
import os

from rating.normalization import per90, compute_percentiles

CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")

BROAD_TO_SPECIFIC = {
    "GK": "GK", "Goalkeeper": "GK",
    "DEF": "CB", "Defender": "CB",
    "MID": "CM", "Midfielder": "CM",
    "FWD": "ST", "Attacker": "ST", "Forward": "ST",
}

# 12-position model (config/position_weights.json). A source may already supply
# a specific position (FM/EAFC in Phase 10; FBref "Pos" codes map through
# BROAD_TO_SPECIFIC below). When it does, the 12-position weights apply directly.
SPECIFIC_POSITIONS = {
    "ST", "CF", "LW", "RW", "CAM", "CM", "DM", "LB", "RB", "LWB", "RWB", "CB", "GK",
}

# DB player_stats column → normalized stat key (per-90).
STAT_COLUMN_TO_KEY = {
    "goals": "goals_per90",
    "xg": "xg_per90",
    "shots": "shots_per90",
    "shots_on_target": "shots_on_target_per90",
    "assists": "assists_per90",
    "xa": "xa_per90",
    "key_passes": "key_passes_per90",
    "progressive_passes": "progressive_passes_per90",
    "progressive_carries": "progressive_carries_per90",
    "tackles": "tackles_per90",
    "interceptions": "interceptions_per90",
    "recoveries": "recoveries_per90",
    "clearances_blocks_interceptions": "clearances_blocks_interceptions_per90",
    "blocks": "blocks_per90",
    "clearances": "clearances_per90",
    "take_ons": "take_ons_per90",
    "pressures": "pressures_per90",
    "aerial_duels_won": "aerial_duels_won_per90",
}

# DB player_stats column → key (already 0-100, no per-90).
# Canonical metric names are used directly (pass_completion_pct, not the legacy
# player_stats "pass_completion").
DIRECT_STAT_TO_KEY = {
    "influence": "influence",
    "creativity": "creativity",
    "threat": "threat",
    "pass_completion_pct": "pass_completion_pct",
}

PER90_COLUMNS = list(STAT_COLUMN_TO_KEY.keys()) + ["saves", "clean_sheets"]
DIRECT_COLUMNS = list(DIRECT_STAT_TO_KEY.keys())

# Bridge: ideal field name (from stat_definitions score_weights) → available
# key in key_pct. Fields absent here are MISSING (weights renormalize over them).
IDEAL_FIELD_TO_AVAILABLE = {
    # SCORING
    "np_goals_per90": "goals_per90",
    "np_xg_per90": "xg_per90",
    "shots_per90": "shots_per90",
    "shots_on_target_per90": "shots_on_target_per90",
    # CREATING
    "xa_per90": "xa_per90",
    "key_passes_per90": "key_passes_per90",
    "assists_per90": "assists_per90",
    # PROGRESSION
    "progressive_passes_per90": "progressive_passes_per90",
    "progressive_carries_per90": "progressive_carries_per90",
    "passes_into_final_third_per90": "passes_into_final_third_per90",
    "carries_into_final_third_per90": "carries_into_final_third_per90",
    # BALL_CONTROL
    "pass_completion_pct": "pass_completion_pct",
    # DRIBBLING
    "successful_dribbles_per90": "take_ons_per90",
    # DEFENDING
    "interceptions_per90": "interceptions_per90",
    "tackles_won_per90": "tackles_per90",
    "recoveries_per90": "recoveries_per90",
    "blocks_per90": "blocks_per90",
    "clearances_per90": "clearances_per90",
    "defensive_actions_per90": "clearances_blocks_interceptions_per90",
    # PRESSING_PROXY
    "pressures_per90": "pressures_per90",
    # AERIAL
    "aerial_wins_per90": "aerial_duels_won_per90",
    # ICT proxies (directly available, used as fallback when exact field missing)
    "threat": "threat",
    "creativity": "creativity",
    "influence": "influence",
}


def _load(name):
    with open(os.path.join(CONFIG_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


def map_position(raw_position):
    """Map a source position to a specific position for the 12-position model.

    - specific positions (ST/CF/LW/RW/CAM/CM/DM/LB/RB/LWB/RWB/CB/GK) pass through
    - broad codes (GK/DEF/MID/FWD, FBref's GK/DF/MF/FW) collapse to a default
    - unknown / missing → CM
    """
    if not raw_position:
        return "CM"
    pos = raw_position.strip().upper()
    if pos in SPECIFIC_POSITIONS:
        return pos
    return BROAD_TO_SPECIFIC.get(pos, "CM")


def _dimension_score(dim_config, stat_percentiles):
    """
    Weighted average of available stat percentiles for one dimension.
    Returns (score, coverage) where coverage is the fraction of the
    dimension's stat weights that were available (after the ideal-field
    → available-key bridge).
    """
    total = 0.0
    weight_sum = 0.0
    all_weight = 0.0
    for s in dim_config.get("score_weights", []):
        field = s.get("field") or s.get("key")
        all_weight += s["weight"]
        # bridge ideal field → available key (MISSING fields stay None)
        avail_key = IDEAL_FIELD_TO_AVAILABLE.get(field, field)
        p = stat_percentiles.get(avail_key)
        if p is not None:
            total += p * s["weight"]
            weight_sum += s["weight"]
    if weight_sum == 0:
        return None, 0.0  # MISSING — no data at all
    score = total / weight_sum
    coverage = weight_sum / (all_weight or 1.0)
    return round(score, 2), round(coverage, 4)


def compute_ratings(players):
    """
    Compute ratings with coverage and confidence.

    Returns {player_id: {
        "rating": float, "position": str,
        "coverage": float, "confidence": float,
        "dimensions": {dim: score}, "dimension_coverage": {dim: coverage},
    }}
    """
    weights_cfg = _load("position_weights.json")
    stat_cfg = _load("stat_definitions.json")
    outfield_dims = weights_cfg["dimensions"]

    for p in players:
        minutes = p.get("minutes")
        for col in PER90_COLUMNS:
            p[col] = per90(p.get(col), minutes)

    percentile_map = compute_percentiles(players, PER90_COLUMNS + DIRECT_COLUMNS)

    results = {}
    for p in players:
        pid = p["id"]
        pos = map_position(p.get("position"))
        stat_pct = percentile_map.get(pid, {})

        key_pct = {}
        for col, key in STAT_COLUMN_TO_KEY.items():
            v = stat_pct.get(col)
            if v is not None:
                key_pct[key] = v
        for col, key in DIRECT_STAT_TO_KEY.items():
            v = stat_pct.get(col)
            if v is not None:
                key_pct[key] = v

        # GK uses a separate 5-dimension model
        if pos == "GK":
            dim_scores, dim_coverage = _score_gk(p, key_pct, stat_cfg, weights_cfg)
            dim_weights = weights_cfg["goalkeeper_weights"]["GK"]
            dims_list = weights_cfg["goalkeeper_dimensions"]
        else:
            dim_weights = weights_cfg["weights"].get(pos, weights_cfg["weights"]["CM"])
            dims_list = outfield_dims
            dim_scores, dim_coverage = {}, {}
            for d in outfield_dims:
                sc, cov = _dimension_score(stat_cfg["dimensions"][d], key_pct)
                if sc is not None:
                    dim_scores[d] = sc
                    dim_coverage[d] = cov

        rating, coverage = _weighted_rating(dim_scores, dim_coverage, dim_weights)
        confidence = _confidence(coverage, p.get("minutes"))

        results[pid] = {
            "rating": rating,
            "position": pos,
            "coverage": coverage,
            "confidence": confidence,
            "dimensions": dim_scores,
            "dimension_coverage": dim_coverage,
            "percentiles": key_pct,   # {canonical metric key: percentile} (B3)
        }

    return results


def _weighted_rating(dimension_scores, dimension_coverage, weights):
    """
    Position-weighted sum with cross-dimension renormalization.
    Dimensions with NO data are excluded and remaining weights renormalized.
    Returns (rating, data_coverage).
    """
    total = 0.0
    covered_raw_weight = 0.0        # sum of raw weights for dimensions WITH data
    covered_effective_weight = 0.0  # sum of weight × dimension coverage

    for dim, w in weights.items():
        if dim in dimension_scores:
            total += dimension_scores[dim] * w
            covered_raw_weight += w
            covered_effective_weight += w * dimension_coverage.get(dim, 1.0)

    if covered_raw_weight == 0:
        return None, 0.0

    # renormalized rating = weighted average over covered dimensions (0-100)
    rating = total / covered_raw_weight
    # data coverage = effective (coverage-discounted) weight / total ideal weight
    total_weight = sum(weights.values())
    data_coverage = round(covered_effective_weight / total_weight, 4)
    return round(rating, 2), data_coverage


def _confidence(coverage, minutes):
    """Confidence = data coverage scaled by sample minutes (diminishing returns)."""
    minutes_factor = 1.0
    if minutes:
        minutes_factor = min(float(minutes) / 2000.0, 1.0)
    return round(coverage * minutes_factor, 4)


def _score_gk(player, key_pct, stat_cfg, weights_cfg):
    """Goalkeeper dimension scores from available GK stats."""
    dim_scores = {}
    dim_coverage = {}
    # SHOT_STOPPING from saves_per90 (+ clean_sheets signal)
    ss = key_pct.get("saves_per90")
    if ss is not None:
        cs = key_pct.get("clean_sheets")
        if cs is not None:
            ss = round(0.7 * ss + 0.3 * cs, 2)
        dim_scores["SHOT_STOPPING"] = ss
        dim_coverage["SHOT_STOPPING"] = 0.7
    # DISTRIBUTION from pass_completion
    pc = key_pct.get("pass_completion_pct")
    if pc is not None:
        dim_scores["DISTRIBUTION"] = pc
        dim_coverage["DISTRIBUTION"] = 0.6
    # SWEEPING / CROSS_CLAIMING / ERROR_CONTROL — no data, left MISSING
    return dim_scores, dim_coverage

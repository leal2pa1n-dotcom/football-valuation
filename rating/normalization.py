"""
Data normalization — per-90 conversion and percentile ranking.

The rating model uses percentiles (0-100) within same-position populations,
not absolute values, so that a "15 goals in Eredivisie" is not directly
compared with "15 goals in Premier League" without context.
"""


def per90(value, minutes):
    """Convert a counting stat to per-90-minutes rate."""
    if value is None or minutes is None or minutes <= 0:
        return None
    try:
        value = float(value)
        minutes = float(minutes)
    except (TypeError, ValueError):
        return None
    return value / (minutes / 90.0)


def percentile_rank(value, population):
    """
    Return the percentile rank (0-100) of `value` within `population`.

    A player equal to the best in the population gets ~100, equal to the
    median gets ~50. Values are interpolated so small populations still
    spread reasonably.

    A missing value (None) returns None — it is NOT filled with 50 (spec §21:
    "缺失不填 0/50"). Downstream dimension scoring renormalizes weights over the
    stats that are actually present.
    """
    if value is None:
        return None
    values = sorted(v for v in population if v is not None)
    if not values:
        return None
    # fraction of values strictly below `value`
    below = sum(1 for v in values if v < value)
    equal = sum(1 for v in values if v == value)
    n = len(values)
    # mid-rank: (below + 0.5*equal) / n → 0..1 → scale to 0..100
    rank = (below + 0.5 * equal) / n
    return round(rank * 100, 2)


def compute_percentiles(players, stat_columns):
    """
    Compute per-stat percentiles within each position group.

    players: list of dicts with at least `id`, `position`, and each stat column.
    stat_columns: list of raw stat column names (e.g. "goals").

    Returns {player_id: {stat_col: percentile (0-100)}}.
    """
    # group players by position
    groups = {}
    for p in players:
        groups.setdefault(p.get("position") or "UNK", []).append(p)

    result = {}
    for position, members in groups.items():
        for col in stat_columns:
            population = [m.get(col) for m in members]
            for m in members:
                result.setdefault(m["id"], {})[col] = percentile_rank(m.get(col), population)
    return result

"""
CanonicalMapper (Phase 8) — identity resolution + validation + metric resolution
+ source-conflict detection.

Pipeline:
    canonical_metrics (long table, multi-source)
        → identity resolution (confidence / match_method → player_external_ids)
        → value validation
        → resolve best value per (player, season, metric) by source priority
        → detect conflicts → metric_conflicts + data_quality

The Rating Engine (Phase 9) consumes `CanonicalMapper.resolve()` and never
re-implements source priority or conflict handling itself.

Run:
    python -m providers.mapper                    # resolve + persist conflicts + summary
    python -m providers.mapper --report           # + print conflict report
    python -m providers.mapper --season 2025/26   # restrict to one season label
    python -m providers.mapper --backfill-identity  # backfill confidence on existing external ids
"""

from __future__ import annotations

import argparse
import json

from sqlalchemy import func, select

from db import models
from db.connection import get_session
from etl.normalize import name_match_confidence, normalize_name
from rating.metric_resolver import load_metric_sources

# metric_sources.json is keyed by legacy player_stats column names; some have
# been renamed in canonical_metrics. Map legacy → canonical.
LEGACY_TO_CANONICAL = {
    "pass_completion": "pass_completion_pct",
}

# Global provider priority (lower index = higher priority). Used as a *fallback*
# when the Provider Registry is unavailable. The live chain is derived from the
# registry (A1) — enabled ACTIVE/DEGRADED providers first, ordered by priority.
DEFAULT_CHAIN = ["fpl", "fbref", "statsbomb", "api_football", "fotmob", "sofascore"]

# Providers that supply on-pitch stats (game-ability models fm/sofifa are not
# stat sources and are excluded from metric resolution).
STAT_PROVIDERS = {"fpl", "fbref", "statsbomb", "api_football", "fotmob", "sofascore"}


def _registry_chain() -> list[str]:
    """Live source-priority order from the Provider Registry (fallback: DEFAULT_CHAIN)."""
    try:
        from providers.registry import registry
        order = [p for p in registry.source_priority_order() if p in STAT_PROVIDERS]
        if order:
            return order
    except Exception:
        pass
    return list(DEFAULT_CHAIN)

# Metrics expressed as percentages (0-100) — out-of-range is a validation error.
PCT_METRICS = {"pass_completion_pct", "aerial_win_pct", "dribble_success_pct",
               "tackle_success_pct", "ball_retention_rate", "pass_completion_under_pressure_pct"}


def _metric_chains() -> dict[str, list[str]]:
    """Return {canonical_metric_name: [provider priority chain]}.

    Explicit chains come from config/metric_sources.json (renamed to canonical
    names); every chain is closed with the global DEFAULT_CHAIN tail so the
    resolver always has a total order.
    """
    cfg = load_metric_sources()["metrics"]
    chains: dict[str, list[str]] = {}
    for legacy, entry in cfg.items():
        name = LEGACY_TO_CANONICAL.get(legacy, legacy)
        chains[name] = list(entry["sources"])
    for chain in chains.values():
        for p in _registry_chain():
            if p not in chain:
                chain.append(p)
    return chains


def source_chain(metric_name: str) -> list[str]:
    """Provider priority chain for a canonical metric (first = highest priority)."""
    return _metric_chains().get(metric_name, list(_registry_chain()))


def _synthetic_ref(player_name: str) -> str:
    """Stable provider-native key for name-only providers (statsbomb/fbref).

    player_external_ids.provider_player_id is NOT NULL and unique per provider,
    so name-only sources use a normalized-name slug instead of a native id.
    """
    return "name:" + normalize_name(player_name)


def _match_by_name(session, player_name: str) -> tuple[int | None, float | None]:
    rows = session.execute(select(models.Player.id, models.Player.full_name)).all()
    for pid, full_name in rows:
        conf = name_match_confidence(full_name, player_name)
        if conf is not None:
            return pid, conf
    return None, None


def resolve_identity(session, provider: str, player_ref: str | None = None,
                     player_name: str | None = None) -> dict | None:
    """Resolve (provider, ref/name) → player_id, recording confidence + match_method.

    Upserts a player_external_ids row so subsequent ingests hit the id fast-path.
    Returns {player_id, confidence, match_method} or None if unresolvable.
    """
    # 1. exact match by provider native id
    if player_ref:
        row = session.execute(
            select(models.PlayerIdentityMap).where(
                models.PlayerIdentityMap.provider == provider,
                models.PlayerIdentityMap.provider_player_id == str(player_ref),
            )
        ).scalar_one_or_none()
        if row is not None:
            if row.confidence is None:          # legacy rows (seed_fpl) lack confidence
                row.confidence = 1.0
                row.match_method = "exact_id"
                row.verified = True
            return {"player_id": row.player_id,
                    "confidence": float(row.confidence or 1.0),
                    "match_method": row.match_method or "exact_id"}
        # id not yet mapped — try to create via name, keyed by native id
        if player_name:
            pid, conf = _match_by_name(session, player_name)
            if pid is not None:
                session.add(models.PlayerIdentityMap(
                    player_id=pid, provider=provider, provider_player_id=str(player_ref),
                    provider_player_name=player_name, confidence=conf,
                    match_method="name_fuzzy", verified=False,
                ))
                return {"player_id": pid, "confidence": conf, "match_method": "name_fuzzy"}
        return None

    # 2. name-only provider (no native id available)
    if player_name:
        pid, conf = _match_by_name(session, player_name)
        if pid is not None:
            session.add(models.PlayerIdentityMap(
                player_id=pid, provider=provider, provider_player_id=_synthetic_ref(player_name),
                provider_player_name=player_name, confidence=conf,
                match_method="name_fuzzy", verified=False,
            ))
            return {"player_id": pid, "confidence": conf, "match_method": "name_fuzzy"}

    return None


def validate_value(metric_name: str, value) -> tuple[bool, str | None]:
    """Basic plausibility check. Returns (ok, reason)."""
    if value is None:
        return False, "null"
    v = float(value)
    if v < 0:
        return False, "negative"
    if metric_name in PCT_METRICS and v > 100:
        return False, "pct>100"
    return True, None


class CanonicalMapper:
    """Resolve canonical_metrics into a single best value per (player, season, metric)."""

    def __init__(self, relative_threshold: float = 0.25, absolute_floor: float = 1.0):
        self.relative_threshold = relative_threshold
        self.absolute_floor = absolute_floor

    def resolve(self, season: str | None = None) -> dict:
        """Group, validate, resolve, detect conflicts, persist. Returns a summary.

        Returns {
            "metrics": int, "resolved": int, "conflicts": int, "players": int,
            "conflict_rows": [ {player_id, season_id, metric_name, values, spread,
                                resolved_value, resolved_provider}, ... ],
            "resolved_map": { (player_id, season_id, metric_name): {
                value, provider, conflict, spread, sources: [{provider, value, source_type}] } },
        }
        """
        with get_session() as s:
            stmt = select(models.MetricProvenance)
            if season:
                stmt = (stmt
                        .join(models.Season, models.MetricProvenance.season_id == models.Season.id)
                        .where(models.Season.label == season))
            rows = s.execute(stmt).scalars().all()

            # minutes per (player, season) for small-sample flag
            minutes_map = {
                (r.player_id, r.season_id): r.minutes
                for r in s.execute(select(models.PlayerSeason)).scalars().all()
            }

            # group by (player, season, metric)
            groups: dict[tuple, list[models.MetricProvenance]] = {}
            for m in rows:
                key = (m.player_id, m.season_id, m.metric_name)
                groups.setdefault(key, []).append(m)

            chains = _metric_chains()
            conflict_rows: list[dict] = []
            resolved_map: dict[tuple, dict] = {}
            invalid = 0

            # per-player-season counters for data_quality
            player_metrics: dict[tuple, set[str]] = {}
            player_sources: dict[tuple, set[str]] = {}
            player_conflicts: dict[tuple, int] = {}

            for (pid, sid, metric), ms in groups.items():
                player_metrics.setdefault((pid, sid), set()).add(metric)
                for m in ms:
                    player_sources.setdefault((pid, sid), set()).add(m.source_provider)

                # order sources by this metric's priority chain
                chain = chains.get(metric, list(_registry_chain()))
                rank = {p: i for i, p in enumerate(chain)}
                ms = sorted(ms, key=lambda m: rank.get(m.source_provider, len(chain)))

                # drop invalid values (validation only flags — still resolve from valid ones)
                valid = []
                for m in ms:
                    ok, _ = validate_value(metric, m.value)
                    if ok:
                        valid.append(m)
                    else:
                        invalid += 1
                if not valid:
                    continue

                best = valid[0]
                values = {m.source_provider: float(m.value) for m in valid}
                spread = max(values.values()) - min(values.values())

                conflict = self._is_conflict(metric, spread, values)
                if conflict:
                    player_conflicts[(pid, sid)] = player_conflicts.get((pid, sid), 0) + 1
                    conflict_rows.append({
                        "player_id": pid, "season_id": sid, "metric_name": metric,
                        "values": values, "spread": round(spread, 3),
                        "resolved_value": float(best.value),
                        "resolved_provider": best.source_provider,
                    })

                resolved_map[(pid, sid, metric)] = {
                    "value": float(best.value),
                    "provider": best.source_provider,
                    "conflict": conflict,
                    "spread": round(spread, 3),
                    "sources": [
                        {"provider": m.source_provider, "value": float(m.value),
                         "source_type": m.source_type}
                        for m in valid
                    ],
                }

            # metric universe per season = union of distinct canonical metric names
            # seen this run for that season (so a 2015/16 player isn't penalized
            # for lacking FPL-only metrics from 2025/26).
            universe_by_season: dict[int, set[str]] = {}
            for (pid, sid, metric) in groups:
                universe_by_season.setdefault(sid, set()).add(metric)

            self._persist_conflicts(s, conflict_rows)
            self._persist_quality(s, player_metrics, player_sources, player_conflicts,
                                  {sid: len(v) for sid, v in universe_by_season.items()},
                                  minutes_map)
            s.commit()

        return {
            "metrics": sum(len(v) for v in groups.values()),
            "resolved": len(resolved_map),
            "conflicts": len(conflict_rows),
            "invalid": invalid,
            "players": len(player_metrics),
            "conflict_rows": conflict_rows,
            "resolved_map": resolved_map,
        }

    def _is_conflict(self, metric: str, spread: float, values: dict[str, float]) -> bool:
        """Two+ sources disagree materially → conflict.

        Rule: relative spread > threshold AND absolute spread ≥ floor. The floor
        suppresses flagging trivial differences on small-value metrics (0 vs 0.5).
        """
        if len(values) < 2:
            return False
        if spread < self.absolute_floor:
            return False
        denom = max(abs(v) for v in values.values()) or 1.0
        return (spread / denom) > self.relative_threshold

    def _persist_conflicts(self, session, conflict_rows: list[dict]) -> None:
        """Upsert metric_conflicts (player_id, season_id, metric_name)."""
        for c in conflict_rows:
            row = session.execute(
                select(models.MetricConflict).where(
                    models.MetricConflict.player_id == c["player_id"],
                    models.MetricConflict.season_id == c["season_id"],
                    models.MetricConflict.metric_name == c["metric_name"],
                )
            ).scalar_one_or_none()
            if row is None:
                row = models.MetricConflict(
                    player_id=c["player_id"], season_id=c["season_id"],
                    metric_name=c["metric_name"],
                )
                session.add(row)
            row.values = c["values"]
            row.spread = c["spread"]
            row.resolved_value = c["resolved_value"]
            row.conflict_detected = True

    def _persist_quality(self, session, player_metrics, player_sources,
                         player_conflicts, universe_by_season: dict[int, int],
                         minutes_map: dict) -> None:
        """Upsert data_quality (player_id, season_id): source/conflict counts + coverage.

        data_coverage = distinct metric names this player has / metric universe
        for that season (union of distinct canonical metric names seen this run).
        A rough "how complete vs the best-covered player" fraction; the precise
        dimension-level coverage is computed in Phase 9 (scoring).
        """
        for (pid, sid) in player_metrics:
            row = session.execute(
                select(models.DataQuality).where(
                    models.DataQuality.player_id == pid,
                    models.DataQuality.season_id == sid,
                )
            ).scalar_one_or_none()
            if row is None:
                row = models.DataQuality(player_id=pid, season_id=sid)
                session.add(row)
            row.source_count = len(player_sources[(pid, sid)])
            row.conflict_count = player_conflicts.get((pid, sid), 0)
            universe = universe_by_season.get(sid)
            row.data_coverage = (len(player_metrics[(pid, sid)]) / universe) if universe else None
            mins = minutes_map.get((pid, sid))
            row.small_sample = bool(mins is not None and mins < 900)


def backfill_identity_confidence() -> int:
    """Fill confidence/match_method on legacy external-id rows (seed_fpl wrote NULLs)."""
    with get_session() as s:
        rows = s.execute(
            select(models.PlayerIdentityMap).where(models.PlayerIdentityMap.confidence.is_(None))
        ).scalars().all()
        n = 0
        for r in rows:
            # legacy rows are all exact provider-id matches
            r.confidence = 1.0
            r.match_method = "exact_id"
            r.verified = True
            n += 1
        s.commit()
        return n


def build_report(summary: dict, season: str | None = None) -> str:
    """Render a human-readable conflict report from a resolve() summary."""
    lines = []
    lines.append("CanonicalMapper — source conflict report")
    lines.append("=" * 60)
    scope = season or "all seasons"
    lines.append(f"scope            : {scope}")
    lines.append(f"players          : {summary['players']}")
    lines.append(f"metrics (rows)   : {summary['metrics']}")
    lines.append(f"resolved values  : {summary['resolved']}")
    lines.append(f"invalid dropped  : {summary['invalid']}")
    lines.append(f"conflicts        : {summary['conflicts']}")
    if not summary["conflict_rows"]:
        lines.append("(no source disagreements above threshold)")
        return "\n".join(lines)

    lines.append("")
    lines.append(f"{'metric':30s} {'spread':>9s} {'resolved':>9s} {'provider':10s} sources")
    lines.append("-" * 90)
    for c in summary["conflict_rows"]:
        src = " ".join(f"{p}={v:g}" for p, v in sorted(c["values"].items()))
        lines.append(
            f"{c['metric_name']:30s} {c['spread']:9.3f} {c['resolved_value']:9.3f} "
            f"{c['resolved_provider']:10s} {src}"
        )
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="CanonicalMapper — resolve metrics + detect conflicts.")
    parser.add_argument("--season", default=None, help="season label to restrict to (e.g. 2025/26)")
    parser.add_argument("--report", action="store_true", help="print the conflict report")
    parser.add_argument("--threshold", type=float, default=0.25, help="relative conflict threshold")
    parser.add_argument("--backfill-identity", action="store_true",
                        help="backfill confidence/match_method on legacy external-id rows")
    parser.add_argument("--json", action="store_true", help="also dump full conflict rows as JSON")
    args = parser.parse_args(argv)

    if args.backfill_identity:
        n = backfill_identity_confidence()
        print(f"backfilled identity confidence on {n} external-id row(s)")

    mapper = CanonicalMapper(relative_threshold=args.threshold)
    summary = mapper.resolve(season=args.season)

    print(build_report(summary, season=args.season))
    if args.json and summary["conflict_rows"]:
        print("\n" + json.dumps(summary["conflict_rows"], indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

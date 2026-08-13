"""
Coverage gap detection — report per-dimension DATA coverage and flag gaps.

Measures the fraction of players with non-NULL stat values for each dimension's
key player_stats columns (NOT the dimension-score non-null fraction, which is
misleadingly high because the model imputes a score from ICT proxies).

Run:  python -m etl.coverage_report
"""

from sqlalchemy import select, func

from db import models
from db.connection import get_session
from rating.metric_resolver import resolve_all

# dimension → key player_stats columns (data actually required)
DIMENSION_STATS = {
    "SCORING": ["goals", "xg", "shots", "shots_on_target"],
    "CREATING": ["assists", "xa", "key_passes"],
    "PROGRESSION": ["progressive_passes", "progressive_carries"],
    "BALL_CONTROL": ["pass_completion"],
    "DRIBBLING": ["take_ons", "take_on_attempts"],
    "DEFENDING": ["tackles", "interceptions", "blocks", "clearances", "recoveries"],
    "PRESSING_PROXY": ["pressures"],
    "AERIAL": ["aerial_duels_won"],
}


def _column_coverage(session, col_name, total):
    """Fraction of players with a non-NULL value for this column."""
    col = getattr(models.PlayerStats, col_name)
    present = session.execute(
        select(func.count()).select_from(models.PlayerStats).where(col.isnot(None))
    ).scalar() or 0
    return round(present / total, 4) if total else 0.0


def report_coverage(threshold: float = 0.7):
    with get_session() as session:
        total = session.execute(
            select(func.count()).select_from(models.PlayerStats)
        ).scalar() or 0

    if total == 0:
        print("无 player_stats 数据")
        return {"dimensions": {}, "gaps": []}

    dims = {}
    gaps = []
    with get_session() as session:
        for dim, cols in DIMENSION_STATS.items():
            covs = [_column_coverage(session, c, total) for c in cols]
            avg = round(sum(covs) / len(covs), 4)
            dims[dim] = avg
            if avg < threshold:
                gaps.append({
                    "dimension": dim,
                    "coverage": avg,
                    "columns": dict(zip(cols, covs)),
                    "action": "find alternative source → proxy → missing",
                })

    print(f"数据字段覆盖率报告（{total} 条 player_stats 记录）:")
    print(f"{'维度':18s} {'覆盖率':>8s}  状态")
    print("-" * 48)
    for dim, cov in dims.items():
        pct = f"{cov*100:.0f}%"
        status = "✅" if cov >= threshold else "⚠️ 缺口"
        print(f"  {dim:18s} {pct:>8s}  {status}")
    if gaps:
        # resolve source chains for the gap dimensions
        resolutions = resolve_all()
        print(f"\n缺口维度（< {threshold*100:.0f}%）:")
        for g in gaps:
            print(f"  {g['dimension']} ({g['coverage']*100:.0f}%)")
            for c, cv in g["columns"].items():
                # find the metric resolution for this column
                res = resolutions.get(c, {})
                src = res.get("resolved_source") or "无可用源"
                chain = " → ".join(res.get("sources", []))
                print(f"      · {c}: {cv*100:.0f}%  [{src}]  ({chain})")
    else:
        print("\n无缺口（所有维度数据充足）")
    return {"dimensions": dims, "gaps": gaps, "total": total}


if __name__ == "__main__":
    report_coverage()

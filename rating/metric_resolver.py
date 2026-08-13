"""
Metric source resolver — wires config/metric_sources.json into the engine.

For each metric (a player_stats column), resolve its source priority chain and
determine which source is currently AVAILABLE (from source_status table). This
drives the DIRECT → DERIVED → ALTERNATIVE_PROVIDER → PROXY → MISSING fallback.

Run:  python -m rating.metric_resolver
"""

import json
import os

from sqlalchemy import select

from db import models
from db.connection import get_session

CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")


def load_metric_sources() -> dict:
    with open(os.path.join(CONFIG_DIR, "metric_sources.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def source_availability() -> dict:
    """Return {source: status} from the source_status table."""
    with get_session() as session:
        rows = session.scalars(select(models.SourceStatus)).all()
        return {r.source: r.status for r in rows}


def resolve_metric(metric: str, availability: dict = None) -> dict:
    """
    Resolve a metric to its dimension and source chain.

    Returns {metric, dimension, sources, available_sources, resolved_source, status}
    where resolved_source is the first AVAILABLE source (or None if all blocked).
    """
    cfg = load_metric_sources()
    entry = cfg["metrics"].get(metric)
    if not entry:
        return {"metric": metric, "dimension": None, "sources": [],
                "available_sources": [], "resolved_source": None, "status": "UNMAPPED"}

    availability = availability if availability is not None else source_availability()
    sources = entry["sources"]
    available = [s for s in sources if availability.get(s) == "AVAILABLE"]

    resolved = available[0] if available else None
    status = "RESOLVED" if resolved else "MISSING"
    # proxy is a fallback that never has a "source" (it's derived)
    if sources and sources[-1] in ("proxy", "self", "missing"):
        status = "PROXY_FALLBACK" if not resolved else status

    return {
        "metric": metric,
        "dimension": entry["dimension"],
        "sources": sources,
        "available_sources": available,
        "resolved_source": resolved,
        "status": status,
    }


def resolve_all(availability: dict = None) -> dict:
    """Resolve all metrics → {metric: resolution dict}."""
    cfg = load_metric_sources()
    availability = availability if availability is not None else source_availability()
    return {m: resolve_metric(m, availability) for m in cfg["metrics"]}


def unavailable_metrics() -> list:
    """Metrics where NO source is currently available (the real data gaps)."""
    return [m for m, r in resolve_all().items() if r["resolved_source"] is None]


if __name__ == "__main__":
    avail = source_availability()
    print("源可用性:", avail)
    print()
    print(f"{'metric':22s} {'dimension':16s} {'resolved':14s} sources")
    print("-" * 80)
    for m, r in resolve_all(avail).items():
        src = r["resolved_source"] or "MISSING"
        print(f"  {m:22s} {r['dimension'] or '-':16s} {src:14s} {' → '.join(r['sources'])}")

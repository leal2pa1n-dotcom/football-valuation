"""
Scheduled ETL jobs using APScheduler — Cloudflare-aware, source-failover.

Run the scheduler:  python -m scheduler.jobs

The pipeline NEVER halts because one source (e.g. FBref) is Cloudflare-blocked:
it health-checks each source, marks its status, and continues with whatever is
available. Coverage gaps are reported so missing dimensions are visible.
"""

import logging

from apscheduler.schedulers.blocking import BlockingScheduler

import config
from etl import source_manager
from etl.coverage_report import report_coverage
from rating.pipeline import run_pipeline
from scheduler.loader import load_schedule, build_trigger, schedule_jobs

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def _ingest_available_sources():
    """Ingest from each source that is currently AVAILABLE (skip blocked ones)."""
    summary = {}
    # 1. health-check all sources first
    for src in source_manager.SOURCES:
        status, _ = source_manager.check_source(src)
        summary[src] = status

    # 2. FPL (free, 25/26) — always available
    if summary.get("fpl") == source_manager.AVAILABLE:
        try:
            from etl.seed_fpl import seed
            n_players, n_clubs = seed()
            logger.info("FPL seeded: %d players, %d clubs", n_players, n_clubs)
        except Exception as e:
            logger.exception("FPL seed failed: %s", e)

    # 3. StatsBomb (event data) — if available
    if summary.get("statsbomb") == source_manager.AVAILABLE:
        try:
            from etl.import_statsbomb import import_statsbomb
            r = import_statsbomb(2, 27, "2015/16", max_matches=None)
            logger.info("StatsBomb imported: %s", r)
        except Exception as e:
            logger.exception("StatsBomb import failed: %s", e)

    # 4. FBref — if CLOUDFLARE_CHALLENGE, skip (manual CSV import instead)
    if summary.get("fbref") == source_manager.CLOUDFLARE_CHALLENGE:
        logger.warning("FBref is Cloudflare-blocked — falling back to manual CSV import "
                       "(data/fbref/*.csv) if present.")
        try:
            from etl.import_fbref import import_fbref
            r = import_fbref(config.DEFAULT_SEASON)
            logger.info("FBref CSV import: %s", r)
        except Exception as e:
            logger.exception("FBref CSV import failed: %s", e)

    return summary


def daily_update():
    """Daily job — refresh ratings + market values from whatever data exists."""
    logger.info("Starting daily update…")
    try:
        run_pipeline(config.DEFAULT_SEASON)
        logger.info("Daily rating pipeline complete.")
    except Exception as e:
        logger.exception("Daily rating pipeline failed: %s", e)


def weekly_full_update():
    """Weekly job — health-check sources, ingest, then recompute ratings."""
    logger.info("Starting weekly full update…")
    try:
        summary = _ingest_available_sources()
        logger.info("Source status: %s", summary)
        run_pipeline(config.DEFAULT_SEASON)
        report_coverage()
        logger.info("Weekly full update complete.")
    except Exception as e:
        logger.exception("Weekly full update failed: %s", e)


# function-name → callable registry (declarative schedule.yaml references these)
JOB_FUNCTIONS = {
    "daily_update": daily_update,
    "weekly_full_update": weekly_full_update,
}


def build_scheduler() -> BlockingScheduler:
    """Build the scheduler from config/schedule.yaml (fallback to defaults)."""
    schedule = load_schedule()
    timezone = schedule.get("timezone", "local")
    if timezone in ("local", "", None):        # "local" → APScheduler's own local tz
        timezone = None
    scheduler = BlockingScheduler(timezone=timezone)

    for job in schedule_jobs(schedule):
        func = JOB_FUNCTIONS.get(job.get("function"))
        if func is None:
            logger.warning("Unknown job function %r — skipping", job.get("function"))
            continue
        scheduler.add_job(
            func,
            build_trigger(job),
            id=job["id"],
            name=job.get("name", job["id"]),
            replace_existing=True,
        )

    return scheduler


if __name__ == "__main__":
    logger.info("Starting scheduler (daily %02d:%02d, weekly Sunday)…",
                config.DAILY_UPDATE_HOUR, config.DAILY_UPDATE_MINUTE)
    sched = build_scheduler()
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")

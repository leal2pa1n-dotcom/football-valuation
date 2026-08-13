"""
Schedule loader (Phase 14) — read jobs from config/schedule.yaml.

Keeps the schedule declarative: operators edit the YAML, not the Python module.
`build_scheduler()` in jobs.py uses this to register cron jobs; when the YAML is
absent it falls back to built-in defaults.
"""

from __future__ import annotations

import os

import yaml
from apscheduler.triggers.cron import CronTrigger

CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")
DEFAULT_PATH = os.path.join(CONFIG_DIR, "schedule.yaml")

# keys that describe the job, not the cron trigger
_NON_TRIGGER_KEYS = {"id", "name", "function", "trigger"}


def load_schedule(path: str | None = None) -> dict:
    """Return the schedule dict ({} when the file is absent or unreadable)."""
    path = path or DEFAULT_PATH
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data


def build_trigger(job: dict) -> CronTrigger:
    """Build a CronTrigger from a job spec (any extra keys become kwargs)."""
    kwargs = {k: v for k, v in job.items() if k not in _NON_TRIGGER_KEYS}
    return CronTrigger(**kwargs)


def schedule_jobs(schedule: dict) -> list[dict]:
    """Return the list of job specs (defaults to built-ins when YAML missing)."""
    jobs = schedule.get("jobs") if schedule else None
    if jobs:
        return jobs
    # built-in fallback (kept in sync with the shipped schedule.yaml)
    import config
    return [
        {"id": "daily_update", "name": "Daily rating update", "function": "daily_update",
         "trigger": "cron", "hour": config.DAILY_UPDATE_HOUR, "minute": config.DAILY_UPDATE_MINUTE},
        {"id": "weekly_full_update", "name": "Weekly full update (ingest + rate + coverage report)",
         "function": "weekly_full_update", "trigger": "cron",
         "day_of_week": "sun", "hour": config.DAILY_UPDATE_HOUR + 1,
         "minute": config.DAILY_UPDATE_MINUTE},
    ]


if __name__ == "__main__":
    import json
    print(json.dumps(schedule_jobs(load_schedule()), indent=2, ensure_ascii=False, default=str))

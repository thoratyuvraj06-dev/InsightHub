"""Makes the daily briefing at the same time every day, in the reporting timezone."""

from __future__ import annotations

from datetime import timedelta

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from .config import Settings
from .pipeline import run, save_files
from .schemas import AgentName, utc_now
from .storage import Storage


def make_briefing(settings: Settings) -> None:
    try:
        report = run(settings=settings, on_progress=lambda step: print(step.message))
        for path in save_files(report, settings.reports_dir):
            print(f"Saved {path}")
    except Exception as error:  # a bad day must not stop tomorrow's briefing
        print(f"The briefing failed: {type(error).__name__}: {error}")


def briefing_is_missing(settings: Settings, storage: Storage | None = None) -> bool:
    """True if today's briefing time has passed and yesterday has no briefing by all six agents yet."""
    now = utc_now().astimezone(settings.timezone)
    hour, minute = map(int, settings.briefing_time.split(":"))
    if (now.hour, now.minute) < (hour, minute):
        return False
    latest = (storage or Storage(settings.database_url)).latest_report("briefing", everyone=True)
    return latest is None or latest.window.last_day < now.date() - timedelta(days=1)


def daily_job(settings: Settings) -> dict:
    """When to run, for APScheduler's add_job."""
    hour, minute = map(int, settings.briefing_time.split(":"))
    return {
        "trigger": CronTrigger(hour=hour, minute=minute, timezone=settings.timezone),
        "misfire_grace_time": 6 * 3600,  # still run if the computer was asleep at that time
        "coalesce": True,
        "max_instances": 1,
    }


def start(settings: Settings) -> None:
    scheduler = BlockingScheduler(timezone=settings.timezone)
    scheduler.add_job(make_briefing, args=[settings], id="daily-briefing", **daily_job(settings))
    if briefing_is_missing(settings):
        print(f"Yesterday has no briefing by all {len(AgentName)} agents yet, so one is being made now.")
        make_briefing(settings)
    print(f"Next briefing: every day at {settings.briefing_time} ({settings.timezone.key}). Press Ctrl+C to stop.")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("Stopped.")

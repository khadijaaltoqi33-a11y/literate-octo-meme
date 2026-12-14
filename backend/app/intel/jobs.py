"""Scheduled analysis jobs (Phase 4).

Jobs
* daily_monitor   — every day: run all detectors for every active business (recommendations + notifications).
* weekly_summary  — Sundays (the Omani week starts on Sunday): summary of the previous Sunday–Saturday week.
* monthly_health  — 1st of the month: business health report for the previous month.

Each job runs at most once per run key (date / week start / month), recorded in `job_runs`. Businesses are listed
with `app_job_business_ids()` (ids only); every business is then processed in its own session with the RLS tenant
set to that business, so a job can never mix data between businesses. A failure in one business is logged and
does not stop the others.

Run manually:  python -m app.intel.jobs daily|weekly|monthly|due [--date YYYY-MM-DD]
In-process scheduler: set SCHEDULER_ENABLED=true; a pg advisory lock ensures one runner across API workers.
"""

from __future__ import annotations

import argparse
import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import cast

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.db import get_sessionmaker, set_tenant
from app.core.logging import log
from app.finance.deps import Ctx
from app.finance.transactions import today_muscat
from app.intel import monitor
from app.models import Business, JobRun, User
from app.platform.plans import has_feature

LOCK_KEY = 72_410_004   # arbitrary constant for pg_try_advisory_lock


def run_key(job: str, d: date) -> str:
    if job == "weekly_summary":
        return (d - timedelta(days=(d.weekday() + 1) % 7)).isoformat()     # this week's Sunday
    if job == "monthly_health":
        return d.isoformat()[:7]
    return d.isoformat()


JOBS: dict[str, Callable[[Ctx, date], Awaitable[dict]]] = {
    "daily_monitor": lambda ctx, d: monitor.run_monitor(ctx, d, "scheduled"),
    "weekly_summary": monitor.run_weekly,
    "monthly_health": monitor.run_monthly,
}


def due(d: date) -> list[str]:
    out = ["daily_monitor"]
    if d.weekday() == 6:      # Sunday
        out.append("weekly_summary")
    if d.day == 1:
        out.append("monthly_health")
    return out


async def run_job(job: str, d: date | None = None, force: bool = False) -> dict:
    """Run one job for all active businesses. Returns stats. Idempotent per run key unless force=True."""
    if job not in JOBS:
        raise ValueError(f"unknown job {job}")
    day = d or today_muscat()
    key = run_key(job, day)
    sm = get_sessionmaker()
    async with sm() as db:
        existing = (await db.execute(select(JobRun).where(
            JobRun.job_name == job, JobRun.run_key == key))).scalar_one_or_none()
        if existing is not None and not force and existing.status in ("ok", "running"):
            return {"job": job, "run_key": key, "status": "skipped", "reason": "already_ran"}
        if existing is None:
            run = JobRun(id=uuid.uuid4(), job_name=job, run_key=key, status="running")
            db.add(run)
            try:
                await db.commit()
            except IntegrityError:
                return {"job": job, "run_key": key, "status": "skipped", "reason": "concurrent"}
        else:
            run = existing
            run.status, run.started_at, run.error = "running", datetime.now(UTC), None
            await db.commit()
        run_id = run.id
        ids = [r[0] for r in (await db.execute(text("SELECT app_job_business_ids()"))).all()]
    totals: dict[str, int] = {"businesses": 0, "errors": 0}
    for bid in ids:
        async with sm() as db:
            try:
                set_tenant(db, business_id=bid)
                await db.commit()
                is_demo = (await db.execute(select(Business.is_demo).where(Business.id == bid))).scalar_one()
                # system context: no acting user; monitor code never writes transactions or uses ctx.user
                ctx = Ctx(db=db, user=cast(User, None), business_id=bid, is_demo=is_demo)
                if not await has_feature(ctx, "recommendations"):   # proactive analysis is a Professional feature
                    totals["skipped_plan"] = totals.get("skipped_plan", 0) + 1
                    continue
                stats = await JOBS[job](ctx, day)
                await db.commit()
                totals["businesses"] += 1
                for k, v in stats.items():
                    if isinstance(v, int):
                        totals[k] = totals.get(k, 0) + v
            except Exception as e:  # noqa: BLE001 - one business must not stop the others
                await db.rollback()
                totals["errors"] += 1
                # first line only: SQL parameters (business figures) are never logged
                log.error("job.business_failed", job=job, business_id=str(bid), error=type(e).__name__,
                          detail=str(getattr(e, "orig", e)).splitlines()[0][:200])
    async with sm() as db:
        run = await db.get(JobRun, run_id)
        assert run is not None
        # ok: every business processed · partial: some failed (retried on the next scheduler tick; dedupe makes
        # re-processing safe) · error: none succeeded
        run.status = ("ok" if not totals["errors"] else "partial" if totals["businesses"] else "error")
        run.finished_at = datetime.now(UTC)
        run.businesses = totals["businesses"]
        run.stats = totals
        run.error = f"{totals['errors']} business(es) failed" if totals["errors"] else None
        await db.commit()
        log.info("job.finished", job=job, run_key=key, **totals)
        status = run.status
    return {"job": job, "run_key": key, "status": status, **totals}


async def run_due(d: date | None = None) -> list[dict]:
    day = d or today_muscat()
    out = [await run_job(j, day) for j in due(day)]
    # account deletions whose 7-day grace period has ended (idempotent; nothing to do most days)
    from app.auth.account import purge_due_accounts
    purged = await purge_due_accounts()
    if purged:
        log.info("accounts.purged", count=len(purged))
        out.append({"job": "account_purge", "purged": len(purged)})
    return out


async def scheduler_loop(interval_s: int = 600) -> None:
    """Checks every `interval_s` whether jobs are due (after 06:00 Muscat); one runner via advisory lock."""
    while True:
        try:
            now_muscat = datetime.now(UTC) + timedelta(hours=4)
            if now_muscat.hour >= 6:
                async with get_sessionmaker()() as db:
                    got = (await db.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})).scalar_one()
                    if got:
                        try:
                            await run_due(now_muscat.date())
                        finally:
                            await db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
                            await db.commit()
        except Exception as e:  # noqa: BLE001 - keep the scheduler alive
            log.error("scheduler.error", error=type(e).__name__)
        await asyncio.sleep(interval_s)


def main() -> None:
    ap = argparse.ArgumentParser(description="Run Dafter scheduled analysis jobs")
    ap.add_argument("job", choices=["daily", "weekly", "monthly", "due"])
    ap.add_argument("--date", type=date.fromisoformat, default=None)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    names = {"daily": "daily_monitor", "weekly": "weekly_summary", "monthly": "monthly_health"}
    res = asyncio.run(run_due(a.date) if a.job == "due" else run_job(names[a.job], a.date, a.force))
    print(res)


if __name__ == "__main__":
    main()

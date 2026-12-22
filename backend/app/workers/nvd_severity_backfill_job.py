"""Scheduled backfill for CVEs stored with a CVSS score but no severity.

Before ``_normalize_nvd_cve`` read v2 ``baseSeverity`` from the metric entry,
v2-only CVEs were stored with ``cvss_score`` set and ``severity`` NULL. The
nightly NVD ingest re-fetches only its latest window, so older rows keep the
NULL. This job re-fetches them by ID through
``backfill_missing_nvd_fields_for_existing_cves``.

Selection is the bug's signature (score present, severity missing), so the set
shrinks as rows are fixed. Rows NVD can never fill (404, unknown label) stay in
it and are re-fetched each night; random order stops them taking every run's
quota, and a WARNING with the count makes a permanent residue visible.

Bounded per run, and it shares ``NVD_BACKFILL_LOCK`` with the CPE backfill so
the two never split NVD's rate limit between them.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.engine import AsyncSessionLocal, engine
from app.db.models import CVE
from app.ingestors.nvd import backfill_missing_nvd_fields_for_existing_cves
from app.services.ingest_lock import release_or_invalidate, try_acquire_lock
from app.workers.cpe_backfill_job import NVD_BACKFILL_LOCK

logger = logging.getLogger(__name__)

_LOCK_SOURCE = NVD_BACKFILL_LOCK
# Without an NVD key each request waits 6 s; cap the run at 10 minutes.
_NO_KEY_MAX_PER_RUN = 100


async def run_nvd_severity_backfill_sweep(*, trigger: str = "scheduled") -> dict[str, int]:
    """Re-fetch up to ``NVD_SEVERITY_BACKFILL_MAX_PER_RUN`` score-without-severity CVEs.

    Returns the backfill result counts, or an empty dict if the lock was held or
    no row needs a backfill.
    """
    settings = get_settings()
    limit = settings.NVD_SEVERITY_BACKFILL_MAX_PER_RUN
    if not settings.NVD_API_KEY:
        limit = min(limit, _NO_KEY_MAX_PER_RUN)
    if limit <= 0:
        return {}
    # Session-level advisory lock on a dedicated connection held for the whole
    # run (see cpe_backfill_job for why the ORM session can't hold it).
    async with engine.connect() as lock_conn, AsyncSessionLocal() as db:
        if not await try_acquire_lock(lock_conn, _LOCK_SOURCE):
            logger.info(
                "NVD severity backfill lock held — skipping run", extra={"trigger": trigger}
            )
            return {}
        try:
            cve_ids = list(
                (
                    await db.execute(
                        select(CVE.cve_id)
                        .where(CVE.cvss_score.is_not(None), CVE.severity.is_(None))
                        .order_by(func.random())
                        .limit(limit)
                    )
                )
                .scalars()
                .all()
            )
            # An empty cve_ids means "no filter" to the backfill, which would
            # then re-fetch every row with any NULL field. Stop here instead.
            if not cve_ids:
                logger.info("NVD severity backfill: nothing to do", extra={"trigger": trigger})
                return {}
            result = await backfill_missing_nvd_fields_for_existing_cves(
                db,
                cve_ids=cve_ids,
                limit=limit,
                max_published_date=datetime.now(UTC).date(),
            )
            logger.info("NVD severity backfill complete", extra={"trigger": trigger, **result})
            # Count from the table, not the backfill's counters: a 404, an
            # unknown label and a still-missing severity all leave the row here.
            unfilled = (
                await db.execute(
                    select(func.count())
                    .select_from(CVE)
                    .where(
                        CVE.cve_id.in_(cve_ids),
                        CVE.cvss_score.is_not(None),
                        CVE.severity.is_(None),
                    )
                )
            ).scalar_one()
            if unfilled:
                logger.warning(
                    "NVD severity backfill: %d rows NVD could not fill; they are retried nightly",
                    unfilled,
                    extra={"trigger": trigger},
                )
            return {**result, "unfilled": unfilled}
        except Exception:
            logger.exception("NVD severity backfill failed", extra={"trigger": trigger})
            raise
        finally:
            await release_or_invalidate(lock_conn, _LOCK_SOURCE)


__all__ = ["run_nvd_severity_backfill_sweep"]

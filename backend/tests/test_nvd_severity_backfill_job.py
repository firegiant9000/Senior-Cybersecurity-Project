"""Unit tests for the scheduled NVD severity backfill job.

Mirrors test_cpe_backfill_job: advisory-lock gating, selection and session
lifecycle with mocked dependencies — no live database required.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.dialects import postgresql

from app.workers import nvd_severity_backfill_job as job

# Shared with the CPE backfill so the two never split NVD's rate limit.
_LOCK = "nvd_backfill"


def _fake_session_factory(selected_ids: list[str], unfilled: int = 0):
    """First execute = the selection, second = the post-run unfilled count."""
    selection = MagicMock()
    selection.scalars.return_value.all.return_value = selected_ids
    count = MagicMock()
    count.scalar_one.return_value = unfilled
    db = MagicMock()
    db.execute = AsyncMock(side_effect=[selection, count])

    @asynccontextmanager
    async def _factory():
        yield db

    return _factory, db


def _fake_engine():
    conn = MagicMock()

    @asynccontextmanager
    async def _connect():
        yield conn

    engine = MagicMock()
    engine.connect = _connect
    return engine, conn


def _patches(factory, engine, *, acquired=True, backfill=None, max_per_run=200, api_key="k"):
    settings = MagicMock(NVD_SEVERITY_BACKFILL_MAX_PER_RUN=max_per_run, NVD_API_KEY=api_key)
    return (
        patch.object(job, "AsyncSessionLocal", factory),
        patch.object(job, "engine", engine),
        patch.object(job, "try_acquire_lock", AsyncMock(return_value=acquired)),
        patch.object(job, "release_or_invalidate", AsyncMock()),
        patch.object(
            job,
            "backfill_missing_nvd_fields_for_existing_cves",
            backfill or AsyncMock(return_value={"checked": 0}),
        ),
        patch.object(job, "get_settings", return_value=settings),
    )


@pytest.mark.asyncio
async def test_skips_when_lock_held():
    factory, db = _fake_session_factory(["CVE-2010-0001"])
    engine, conn = _fake_engine()
    p = _patches(factory, engine, acquired=False)
    with p[0], p[1], p[2] as acquire, p[3] as release, p[4] as backfill, p[5]:
        result = await job.run_nvd_severity_backfill_sweep()

    assert result == {}
    acquire.assert_awaited_once_with(conn, _LOCK)
    db.execute.assert_not_called()
    backfill.assert_not_called()
    release.assert_not_called()


@pytest.mark.asyncio
async def test_nothing_selected_never_calls_backfill():
    # An empty cve_ids would mean "no filter" to the backfill and re-fetch every
    # row with any NULL field, so the job must stop before calling it.
    factory, _db = _fake_session_factory([])
    engine, conn = _fake_engine()
    p = _patches(factory, engine)
    with p[0], p[1], p[2], p[3] as release, p[4] as backfill, p[5]:
        result = await job.run_nvd_severity_backfill_sweep()

    assert result == {}
    backfill.assert_not_called()
    release.assert_awaited_once_with(conn, _LOCK)


@pytest.mark.asyncio
async def test_selects_score_without_severity_and_passes_ids_and_cap():
    ids = ["CVE-2009-1234", "CVE-2012-0042"]
    factory, db = _fake_session_factory(ids)
    engine, conn = _fake_engine()
    counts = {"checked": 2, "updated": 2, "unchanged": 0, "missing_upstream": 0}
    p = _patches(factory, engine, backfill=AsyncMock(return_value=counts), max_per_run=150)
    with p[0], p[1], p[2], p[3] as release, p[4] as backfill, p[5]:
        result = await job.run_nvd_severity_backfill_sweep(trigger="manual")

    assert result == {**counts, "unfilled": 0}
    sql = str(
        db.execute.await_args_list[0]
        .args[0]
        .compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert "cves.cvss_score IS NOT NULL" in sql
    assert "cves.severity IS NULL" in sql
    assert "published_date" not in sql.split("WHERE", 1)[1]
    assert "random()" in sql
    assert "LIMIT 150" in sql

    backfill.assert_awaited_once()
    assert backfill.await_args.args[0] is db
    kwargs = backfill.await_args.kwargs
    assert kwargs["cve_ids"] == ids
    assert kwargs["limit"] == 150
    assert kwargs["max_published_date"] is not None
    release.assert_awaited_once_with(conn, _LOCK)


@pytest.mark.asyncio
async def test_releases_on_error():
    factory, _db = _fake_session_factory(["CVE-2010-0001"])
    engine, conn = _fake_engine()
    p = _patches(factory, engine, backfill=AsyncMock(side_effect=RuntimeError("nvd down")))
    with p[0], p[1], p[2], p[3] as release, p[4], p[5], pytest.raises(RuntimeError):
        await job.run_nvd_severity_backfill_sweep()

    release.assert_awaited_once_with(conn, _LOCK)


def test_shares_lock_with_cpe_backfill():
    from app.workers import cpe_backfill_job

    assert job._LOCK_SOURCE == cpe_backfill_job._LOCK_SOURCE == _LOCK


@pytest.mark.asyncio
async def test_without_api_key_caps_run_at_100():
    factory, db = _fake_session_factory(["CVE-2010-0001"])
    engine, _conn = _fake_engine()
    p = _patches(factory, engine, max_per_run=200, api_key="")
    with p[0], p[1], p[2], p[3], p[4] as backfill, p[5]:
        await job.run_nvd_severity_backfill_sweep()

    sql = str(
        db.execute.await_args_list[0]
        .args[0]
        .compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert "LIMIT 100" in sql
    assert backfill.await_args.kwargs["limit"] == 100


@pytest.mark.asyncio
async def test_warns_on_unfilled_rows_even_when_backfill_reports_unchanged(caplog):
    # An unknown severity label comes back "unchanged", not "missing_upstream";
    # the warning must come from the table count, not the backfill's counters.
    ids = ["CVE-2010-0001", "CVE-2010-0002"]
    factory, db = _fake_session_factory(ids, unfilled=1)
    engine, _conn = _fake_engine()
    counts = {"checked": 2, "updated": 1, "unchanged": 1, "missing_upstream": 0}
    p = _patches(factory, engine, backfill=AsyncMock(return_value=counts))
    with p[0], p[1], p[2], p[3], p[4], p[5], caplog.at_level("WARNING"):
        result = await job.run_nvd_severity_backfill_sweep()

    assert result["unfilled"] == 1
    assert any(
        r.levelname == "WARNING" and "1 rows NVD could not fill" in r.getMessage()
        for r in caplog.records
    )
    count_sql = str(
        db.execute.await_args_list[1]
        .args[0]
        .compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert "count(*)" in count_sql
    assert "'CVE-2010-0001'" in count_sql and "'CVE-2010-0002'" in count_sql
    assert "cves.cvss_score IS NOT NULL" in count_sql
    assert "cves.severity IS NULL" in count_sql


@pytest.mark.asyncio
async def test_no_warning_when_every_row_filled(caplog):
    factory, _db = _fake_session_factory(["CVE-2010-0001"], unfilled=0)
    engine, _conn = _fake_engine()
    counts = {"checked": 1, "updated": 1, "unchanged": 0, "missing_upstream": 0}
    p = _patches(factory, engine, backfill=AsyncMock(return_value=counts))
    with p[0], p[1], p[2], p[3], p[4], p[5], caplog.at_level("WARNING"):
        await job.run_nvd_severity_backfill_sweep()

    assert not any(r.levelname == "WARNING" for r in caplog.records)


@pytest.mark.asyncio
async def test_zero_cap_disables_without_touching_db_or_lock():
    factory, db = _fake_session_factory(["CVE-2010-0001"])
    engine, _conn = _fake_engine()
    p = _patches(factory, engine, max_per_run=0)
    with p[0], p[1], p[2] as acquire, p[3], p[4] as backfill, p[5]:
        result = await job.run_nvd_severity_backfill_sweep()

    assert result == {}
    acquire.assert_not_called()
    db.execute.assert_not_called()
    backfill.assert_not_called()

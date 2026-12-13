"""Boundary tests for the retention sweep (``app.services.retention``).

Uses synthetic orgs/rows and per-org sweeps only (``org_id`` set), so rows owned by
other tests are never touched. The clock is pinned by replacing the module's
``datetime`` with a subclass whose ``now`` is fixed, which makes the exact-cutoff
case deterministic. Contract under test: a row is pruned only when strictly older
than the cutoff (``<``); the per-org ceiling keeps the newest N by ``started_at``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.db.audit_log import AuditLog
from app.db.engine import AsyncSessionLocal
from app.db.organization import Organization
from app.db.scan_run import ScanRun
from app.services import retention
from app.services.retention import RetentionPolicy, run_retention_sweep

NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC)
SCAN_DAYS = 30
AUDIT_DAYS = 20
CEILING = 3
POLICY = RetentionPolicy(
    scan_run_retention_days=SCAN_DAYS,
    max_scan_runs_per_org=CEILING,
    audit_log_retention_days=AUDIT_DAYS,
)
SCAN_CUTOFF = NOW - timedelta(days=SCAN_DAYS)
AUDIT_CUTOFF = NOW - timedelta(days=AUDIT_DAYS)
EPS = timedelta(seconds=1)


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz is None else NOW.astimezone(tz)


@pytest.fixture(autouse=True)
def _pin_clock_and_policy(monkeypatch):
    monkeypatch.setattr(retention, "datetime", _FixedDatetime)
    monkeypatch.setattr(retention, "get_policy", lambda: POLICY)


@pytest_asyncio.fixture
async def orgs():
    """Two synthetic orgs; all rows created here are removed afterwards."""
    async with AsyncSessionLocal() as s:
        a = Organization(name=f"RetA-{uuid4().hex[:8]}")
        b = Organization(name=f"RetB-{uuid4().hex[:8]}")
        s.add_all([a, b])
        await s.commit()
        ids = (a.id, b.id)
    yield ids
    async with AsyncSessionLocal() as s:
        # audit_log.org_id is ON DELETE SET NULL, so delete our audit rows explicitly.
        await s.execute(delete(AuditLog).where(AuditLog.org_id.in_(ids)))
        await s.execute(delete(ScanRun).where(ScanRun.org_id.in_(ids)))
        await s.execute(delete(Organization).where(Organization.id.in_(ids)))
        await s.commit()


async def _add_runs(org_id: int, started: list[datetime]) -> dict[datetime, int]:
    async with AsyncSessionLocal() as s:
        rows = [ScanRun(org_id=org_id, source="csv", started_at=t) for t in started]
        s.add_all(rows)
        await s.commit()
        return {r.started_at: r.id for r in rows}


async def _add_audit(org_id: int, created: list[datetime]) -> dict[datetime, int]:
    async with AsyncSessionLocal() as s:
        rows = [AuditLog(org_id=org_id, action="test", created_at=t) for t in created]
        s.add_all(rows)
        await s.commit()
        return {r.created_at: r.id for r in rows}


async def _run_ids(org_id: int) -> set[int]:
    async with AsyncSessionLocal() as s:
        res = await s.execute(select(ScanRun.id).where(ScanRun.org_id == org_id))
        return set(res.scalars())


async def _audit_ids(org_id: int) -> set[int]:
    async with AsyncSessionLocal() as s:
        res = await s.execute(select(AuditLog.id).where(AuditLog.org_id == org_id))
        return set(res.scalars())


def test_default_policy_contract():
    p = RetentionPolicy()
    assert p.scan_run_retention_days == 400
    assert p.max_scan_runs_per_org == 2000
    assert p.audit_log_retention_days == 365


@pytest.mark.asyncio
async def test_scan_runs_age_boundary(orgs):
    org_a, _ = orgs
    old = SCAN_CUTOFF - EPS
    edge = SCAN_CUTOFF
    recent = SCAN_CUTOFF + EPS
    ids = await _add_runs(org_a, [old, edge, recent])

    counts = await run_retention_sweep(org_id=org_a)

    assert counts["scan_runs"] == 1
    assert await _run_ids(org_a) == {ids[edge], ids[recent]}


@pytest.mark.asyncio
async def test_scan_runs_ceiling_keeps_newest_n(orgs):
    org_a, _ = orgs
    # All within the age window; 5 rows with a ceiling of 3 -> the 2 oldest go.
    times = [NOW - timedelta(days=i) for i in range(1, 6)]  # newest first
    ids = await _add_runs(org_a, times)

    counts = await run_retention_sweep(org_id=org_a)

    assert counts["scan_runs"] == 2
    assert await _run_ids(org_a) == {ids[t] for t in times[:CEILING]}


@pytest.mark.asyncio
async def test_scan_runs_exactly_at_ceiling_is_kept(orgs):
    org_a, _ = orgs
    ids = await _add_runs(org_a, [NOW - timedelta(days=i) for i in range(1, CEILING + 1)])

    counts = await run_retention_sweep(org_id=org_a)

    assert counts["scan_runs"] == 0
    assert await _run_ids(org_a) == set(ids.values())


@pytest.mark.asyncio
async def test_scan_runs_age_and_ceiling_combine(orgs):
    org_a, _ = orgs
    fresh = [NOW - timedelta(days=i) for i in range(1, 5)]  # 4 fresh, ceiling 3
    stale = SCAN_CUTOFF - EPS
    ids = await _add_runs(org_a, [*fresh, stale])

    counts = await run_retention_sweep(org_id=org_a)

    assert counts["scan_runs"] == 2  # stale by age, oldest fresh by ceiling
    assert await _run_ids(org_a) == {ids[t] for t in fresh[:CEILING]}


@pytest.mark.asyncio
async def test_audit_log_age_boundary(orgs):
    org_a, _ = orgs
    old = AUDIT_CUTOFF - EPS
    edge = AUDIT_CUTOFF
    recent = AUDIT_CUTOFF + EPS
    ids = await _add_audit(org_a, [old, edge, recent])

    counts = await run_retention_sweep(org_id=org_a)

    assert counts["audit_log"] == 1
    assert await _audit_ids(org_a) == {ids[edge], ids[recent]}


@pytest.mark.asyncio
async def test_per_org_sweep_leaves_other_org_untouched(orgs):
    org_a, org_b = orgs
    stale_run = SCAN_CUTOFF - EPS
    stale_audit = AUDIT_CUTOFF - EPS
    # Org B has more rows than the ceiling plus stale ones: all must survive.
    b_runs = await _add_runs(org_b, [stale_run] + [NOW - timedelta(days=i) for i in range(1, 6)])
    b_audit = await _add_audit(org_b, [stale_audit, NOW])
    await _add_runs(org_a, [stale_run])
    await _add_audit(org_a, [stale_audit])

    counts = await run_retention_sweep(org_id=org_a)

    assert counts["scan_runs"] == 1
    assert counts["audit_log"] == 1
    assert await _run_ids(org_a) == set()
    assert await _audit_ids(org_a) == set()
    assert await _run_ids(org_b) == set(b_runs.values())
    assert await _audit_ids(org_b) == set(b_audit.values())


@pytest.mark.asyncio
async def test_per_org_sweep_skips_nonce_purge(orgs):
    org_a, _ = orgs
    counts = await run_retention_sweep(org_id=org_a)
    assert counts["scan_nonces"] == 0

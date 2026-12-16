"""The NVD 'Unknown' severity filter must match NULL and zero CVSS scores."""

import sqlite3

import pytest
from sqlalchemy.dialects import sqlite

from app.repositories.nvd import _build_severity_clause
from app.services.nvd_analytics import NVDAnalytics

SCORES = [None, 0.0, 0.1, 3.9, 5.0, 9.8]


def _compile(element) -> str:  # type: ignore[no-untyped-def]
    return str(
        element.compile(dialect=sqlite.dialect(), compile_kwargs={"literal_binds": True})
    )


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE cves (id INTEGER PRIMARY KEY, cve_id TEXT, cvss_score REAL, published_date TEXT)"
    )
    for i, score in enumerate(SCORES):
        conn.execute(
            "INSERT INTO cves (id, cve_id, cvss_score, published_date) VALUES (?, ?, ?, NULL)",
            (i, f"CVE-2024-{i:04d}", score),
        )
    return conn


def test_repository_unknown_clause_matches_null_and_zero_only() -> None:
    clause = _build_severity_clause("Unknown")
    assert clause is not None
    conn = _conn()
    rows = conn.execute(f"SELECT cvss_score FROM cves WHERE {_compile(clause)}").fetchall()  # noqa: S608
    assert sorted(r[0] is None for r in rows) == [False, True]
    assert sorted(r[0] for r in rows if r[0] is not None) == [0.0]


class _CapturingDb:
    def __init__(self) -> None:
        self.stmt = None

    async def execute(self, stmt):  # type: ignore[no-untyped-def]
        self.stmt = stmt
        raise RuntimeError("captured")


@pytest.mark.asyncio
async def test_analytics_unknown_filter_matches_null_and_zero_only() -> None:
    db = _CapturingDb()
    with pytest.raises(RuntimeError, match="captured"):
        await NVDAnalytics(db).get_severity_distribution(severity="Unknown")  # type: ignore[arg-type]
    conn = _conn()
    rows = conn.execute(_compile(db.stmt)).fetchall()
    # Only the Unknown bucket may survive the filter, holding the NULL and 0.0 rows.
    assert rows == [("Unknown", 2)]


@pytest.mark.asyncio
async def test_analytics_buckets_null_and_zero_scores_as_unknown() -> None:
    db = _CapturingDb()
    with pytest.raises(RuntimeError, match="captured"):
        await NVDAnalytics(db).get_severity_distribution()  # type: ignore[arg-type]
    conn = _conn()
    rows = dict(conn.execute(_compile(db.stmt)).fetchall())
    assert rows == {"Unknown": 2, "Low": 2, "Medium": 1, "Critical": 1}

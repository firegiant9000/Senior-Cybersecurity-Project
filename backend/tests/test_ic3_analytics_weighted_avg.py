"""IC3Analytics must report complaint-weighted average loss, not avg() of per-row averages."""

import re
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.dialects import postgresql

from app.services.ic3_analytics import IC3Analytics

METHODS = [
    "get_attack_types_by_loss",
    "get_industry_risk_profile",
    "get_geographic_threat_heatmap",
    "get_temporal_trends",
    "get_sector_attack_matrix",
    "get_summary_dashboard",
]

WEIGHTED = re.compile(
    r"sum\(ic3_incidents\.loss_amount\)\s*/\s*"
    r"(?:CAST\()?nullif\(sum\(ic3_incidents\.complaint_count\),\s*%\(nullif_1\)s\)"
    r"(?:\s+AS NUMERIC\))?\s+AS avg_loss",
    re.IGNORECASE,
)


def _make_db(rows):
    result = MagicMock()
    result.all.return_value = rows
    result.one.return_value = rows[0]
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    return db


def _compiled(db):
    stmt = db.execute.call_args.args[0]
    return stmt.compile(dialect=postgresql.dialect())


@pytest.mark.parametrize("method", METHODS)
async def test_avg_loss_is_complaint_weighted(method):
    db = _make_db([(2024, 2024, 2, 3, 4, 5)])
    await getattr(IC3Analytics(db), method)()

    compiled = _compiled(db)
    sql = str(compiled)
    assert WEIGHTED.search(sql), sql
    assert compiled.params["nullif_1"] == 0
    assert "avg(" not in sql.lower(), sql


# Index of the avg-loss column in each method's row.
AVG_INDEX = {
    "get_attack_types_by_loss": 2,
    "get_industry_risk_profile": 3,
    "get_geographic_threat_heatmap": 3,
    "get_temporal_trends": 3,
    "get_sector_attack_matrix": 4,
    "get_summary_dashboard": 2,
}


@pytest.mark.parametrize("method", METHODS)
async def test_none_avg_loss_maps_to_zero(method):
    idx = AVG_INDEX[method]
    row = [1] * 6
    row[idx] = None
    db = _make_db([tuple(row)])
    result = await getattr(IC3Analytics(db), method)()

    entry = result if isinstance(result, dict) else result[0]
    value = entry.get("avg_loss", entry.get("avg_loss_per_incident"))
    assert value == 0.0

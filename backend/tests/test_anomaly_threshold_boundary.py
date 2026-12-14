"""A change exactly at the threshold is flagged: the threshold means "at least"."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.anomaly_detection import AnomalyDetectionService


@pytest.mark.asyncio
@pytest.mark.parametrize("complaints, flagged", [(150, True), (149, False), (50, True)])
async def test_trend_threshold_is_inclusive(complaints, flagged):
    rows = MagicMock()
    rows.all.return_value = [("Health", 2020, 100, 0.0), ("Health", 2021, complaints, 0.0)]
    db = AsyncMock()
    db.execute.return_value = rows

    output = await AnomalyDetectionService(db).get_trend_anomalies(threshold_pct=0.5)

    assert next(r for r in output if r["year"] == 2021)["flagged"] is flagged

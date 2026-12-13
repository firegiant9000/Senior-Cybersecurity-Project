"""Mocked-session tests for AnomalyDetectionService trend and vendor anomalies.

The service reads rows by index from ``execute().all()``, so the mock returns
plain tuples. The exact-threshold boundary (>= in code, "more than" in the
docstring) is deliberately not asserted, and the IC3 z-score method needs
Postgres stddev_pop so it is not covered here.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.anomaly_detection import AnomalyDetectionService


def _service_with_rows(rows: list[tuple]) -> AnomalyDetectionService:
    result = MagicMock()
    result.all.return_value = rows
    db = AsyncMock()
    db.execute.return_value = result
    return AnomalyDetectionService(db)


def _find(output: list[dict], sector: str, year: int) -> dict:
    return next(r for r in output if r["sector"] == sector and r["year"] == year)


# ---------------------------------------------------------------- trend


@pytest.mark.asyncio
async def test_trend_first_year_has_no_prev_and_is_not_flagged():
    svc = _service_with_rows([("Health", 2020, 100, 1000.0)])

    output = await svc.get_trend_anomalies(threshold_pct=0.5)

    assert len(output) == 1
    row = output[0]
    assert row["prev_complaint_count"] is None
    assert row["prev_loss_amount"] is None
    assert row["yoy_change_complaints"] is None
    assert row["yoy_change_loss"] is None
    assert row["flagged"] is False


@pytest.mark.asyncio
async def test_trend_zero_previous_total_gives_none_yoy_and_no_flag():
    svc = _service_with_rows(
        [
            ("Health", 2020, 0, 0.0),
            ("Health", 2021, 500, 9000.0),
        ]
    )

    output = await svc.get_trend_anomalies(threshold_pct=0.5)

    row = _find(output, "Health", 2021)
    assert row["prev_complaint_count"] == 0
    assert row["prev_loss_amount"] == 0.0
    assert row["yoy_change_complaints"] is None
    assert row["yoy_change_loss"] is None
    assert row["flagged"] is False


@pytest.mark.asyncio
async def test_trend_sixty_percent_rise_flagged_forty_percent_not():
    svc = _service_with_rows(
        [
            ("Health", 2020, 100, 1000.0),
            ("Health", 2021, 160, 1000.0),  # +60%
            ("Health", 2022, 224, 1000.0),  # +40% on 160
        ]
    )

    output = await svc.get_trend_anomalies(threshold_pct=0.5)

    spike = _find(output, "Health", 2021)
    assert spike["yoy_change_complaints"] == pytest.approx(0.6)
    assert spike["yoy_change_loss"] == pytest.approx(0.0)
    assert spike["flagged"] is True

    modest = _find(output, "Health", 2022)
    assert modest["yoy_change_complaints"] == pytest.approx(0.4)
    assert modest["flagged"] is False


@pytest.mark.asyncio
async def test_trend_loss_spike_alone_flags_row():
    svc = _service_with_rows(
        [
            ("Energy", 2020, 100, 1000.0),
            ("Energy", 2021, 100, 2000.0),  # complaints flat, loss +100%
        ]
    )

    output = await svc.get_trend_anomalies(threshold_pct=0.5)

    row = _find(output, "Energy", 2021)
    assert row["yoy_change_complaints"] == pytest.approx(0.0)
    assert row["yoy_change_loss"] == pytest.approx(1.0)
    assert row["flagged"] is True


@pytest.mark.asyncio
async def test_trend_drop_beyond_threshold_is_flagged_by_absolute_change():
    svc = _service_with_rows(
        [
            ("Energy", 2020, 100, 1000.0),
            ("Energy", 2021, 20, 1000.0),  # -80%
        ]
    )

    output = await svc.get_trend_anomalies(threshold_pct=0.5)

    row = _find(output, "Energy", 2021)
    assert row["yoy_change_complaints"] == pytest.approx(-0.8)
    assert row["flagged"] is True


@pytest.mark.asyncio
async def test_trend_flagged_rows_sort_first_then_by_abs_complaint_change():
    svc = _service_with_rows(
        [
            ("Health", 2020, 100, 1000.0),
            ("Health", 2021, 160, 1000.0),  # +60%, flagged
            ("Health", 2022, 224, 1000.0),  # +40%, not flagged
            ("Retail", 2020, 100, 1000.0),
            ("Retail", 2021, 300, 1000.0),  # +200%, flagged
        ]
    )

    output = await svc.get_trend_anomalies(threshold_pct=0.5)

    order = [(r["sector"], r["year"]) for r in output]
    assert order[:2] == [("Retail", 2021), ("Health", 2021)]
    assert [r["flagged"] for r in output] == [True, True, False, False, False]
    # Among unflagged rows the 40% change outranks the first-year rows (change 0).
    assert order[2] == ("Health", 2022)


@pytest.mark.asyncio
async def test_trend_sectors_are_compared_only_with_their_own_prior_year():
    svc = _service_with_rows(
        [
            ("Health", 2020, 100, 1000.0),
            ("Retail", 2021, 900, 9000.0),
        ]
    )

    output = await svc.get_trend_anomalies(threshold_pct=0.5)

    retail = _find(output, "Retail", 2021)
    assert retail["prev_complaint_count"] is None
    assert retail["flagged"] is False


@pytest.mark.asyncio
async def test_trend_no_rows_returns_empty_list():
    svc = _service_with_rows([])

    assert await svc.get_trend_anomalies() == []


# --------------------------------------------------------------- vendor


@pytest.mark.asyncio
async def test_vendor_no_rows_gives_empty_items_and_no_vendors():
    svc = _service_with_rows([])

    result = await svc.get_vendor_anomalies(org_id=1, threshold=2.0)

    assert result["items"] == []
    assert result["has_vendors"] is False
    assert result["org_total_matches"] == 0
    assert result["global_avg_total"] == 0.0
    assert result["threshold"] == 2.0


@pytest.mark.asyncio
async def test_vendor_org_absent_from_rows_has_no_vendors_but_keeps_global_avg():
    svc = _service_with_rows(
        [
            (2, "Acme", 4),
            (3, "Globex", 2),
        ]
    )

    result = await svc.get_vendor_anomalies(org_id=1)

    assert result["items"] == []
    assert result["has_vendors"] is False
    assert result["org_total_matches"] == 0
    assert result["global_avg_total"] == pytest.approx(3.0)


@pytest.mark.asyncio
async def test_vendor_zero_spread_gives_z_zero_and_no_anomaly():
    svc = _service_with_rows(
        [
            (1, "Acme", 3),
            (1, "Globex", 3),
            (2, "Initech", 3),
        ]
    )

    result = await svc.get_vendor_anomalies(org_id=1, threshold=2.0)

    assert result["has_vendors"] is True
    assert [i["z_score"] for i in result["items"]] == [0.0, 0.0]
    assert [i["anomaly"] for i in result["items"]] == [False, False]


@pytest.mark.asyncio
async def test_vendor_items_sorted_by_abs_z_and_scoped_to_org():
    # Global counts: 0, 1, 2, 3, 20 -> mean 5.2; 20 is far above, 0 is mildly below.
    svc = _service_with_rows(
        [
            (1, "Quiet", 0),
            (1, "Noisy", 20),
            (1, "Middling", 3),
            (2, "OtherOrg", 1),
            (2, "OtherOrg2", 2),
        ]
    )

    result = await svc.get_vendor_anomalies(org_id=1, threshold=1.5)

    names = [i["vendor_name"] for i in result["items"]]
    assert names == ["Noisy", "Quiet", "Middling"]
    zs = [abs(i["z_score"]) for i in result["items"]]
    assert zs == sorted(zs, reverse=True)

    noisy = result["items"][0]
    assert noisy["kev_match_count"] == 20
    assert noisy["z_score"] > 0
    assert noisy["anomaly"] is True
    assert result["items"][2]["anomaly"] is False
    assert result["has_vendors"] is True
    assert result["org_total_matches"] == 23
    assert result["global_avg_total"] == pytest.approx(5.2 * 3)

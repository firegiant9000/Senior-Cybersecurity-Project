"""Database-free tests for executive summary scoring helpers."""

from __future__ import annotations

import pytest

from app.services.executive_summary import _compute_risk_score, _risk_label


def _score(
    kev: int = 0,
    loss: float = 0.0,
    critical: int = 0,
    total: int = 0,
    growth: float | None = None,
) -> float:
    return _compute_risk_score(kev, loss, critical, total, growth)


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"kev": 1_000}, 40.0),
        ({"kev": 5_000}, 40.0),
        ({"loss": 10_000_000_000.0}, 30.0),
        ({"loss": 50_000_000_000.0}, 30.0),
        ({"critical": 25, "total": 100}, 20.0),
        ({"critical": 100, "total": 100}, 20.0),
        ({"growth": 50.0}, 10.0),
        ({"growth": 500.0}, 10.0),
    ],
)
def test_each_part_reaches_its_cap_and_no_more(kwargs, expected):
    assert _score(**kwargs) == pytest.approx(expected)


def test_parts_scale_below_cap():
    assert _score(kev=500) == pytest.approx(20.0)
    assert _score(loss=5_000_000_000.0) == pytest.approx(15.0)
    assert _score(critical=10, total=100) == pytest.approx(8.0)
    assert _score(growth=25.0) == pytest.approx(5.0)


def test_zero_total_cves_gives_no_cve_points():
    assert _score(critical=10, total=0) == 0.0


@pytest.mark.parametrize("growth", [None, 0.0, -1.0, -50.0])
def test_non_positive_or_missing_growth_gives_no_trend_points(growth):
    assert _score(growth=growth) == 0.0


def test_total_never_exceeds_100():
    maxed = _score(
        kev=1_000,
        loss=10_000_000_000.0,
        critical=25,
        total=100,
        growth=50.0,
    )
    assert maxed == pytest.approx(100.0)
    assert maxed <= 100.0
    over = _score(
        kev=10**9,
        loss=1e15,
        critical=100,
        total=100,
        growth=1e6,
    )
    assert over <= 100.0
    assert over == pytest.approx(100.0)


@pytest.mark.parametrize(
    ("score", "label"),
    [
        (0, "Low"),
        (24.9, "Low"),
        (25, "Medium"),
        (49.9, "Medium"),
        (50, "High"),
        (74.9, "High"),
        (75, "Critical"),
        (100, "Critical"),
    ],
)
def test_risk_label_boundaries(score, label):
    assert _risk_label(score) == label

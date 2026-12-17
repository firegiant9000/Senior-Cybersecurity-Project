"""Database-free tests for NVD normalisation (_normalize_nvd_cve, _apply_normalized_cve)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from app.ingestors.nvd import _apply_normalized_cve, _normalize_nvd_cve


def _cve(**overrides) -> dict:
    data = {
        "id": "CVE-2024-0001",
        "descriptions": [{"lang": "en", "value": "A flaw."}],
        "published": "2024-03-05T10:15:30",
        "metrics": {
            "cvssMetricV31": [{"cvssData": {"baseScore": 7.5, "baseSeverity": "HIGH"}}],
        },
    }
    data.update(overrides)
    return data


def _metrics(key: str, score: float, severity: str) -> dict:
    return {key: [{"cvssData": {"baseScore": score, "baseSeverity": severity}}]}


def test_happy_path_returns_all_fields():
    assert _normalize_nvd_cve(_cve()) == (
        "CVE-2024-0001",
        "A flaw.",
        7.5,
        "High",
        date(2024, 3, 5),
    )


def test_id_is_stripped_and_uppercased():
    result = _normalize_nvd_cve(_cve(id="  cve-2024-0002 "))
    assert result is not None
    assert result[0] == "CVE-2024-0002"


@pytest.mark.parametrize("raw_id", ["", "   "])
def test_empty_id_returns_none(raw_id):
    assert _normalize_nvd_cve(_cve(id=raw_id)) is None


def test_missing_id_returns_none():
    data = _cve()
    del data["id"]
    assert _normalize_nvd_cve(data) is None


@pytest.mark.parametrize(
    "descriptions",
    [
        None,
        [],
        [{"lang": "en"}],
        [{"lang": "en", "value": ""}],
        [{"lang": "en", "value": "   "}],
    ],
)
def test_missing_or_blank_description_uses_default(descriptions):
    result = _normalize_nvd_cve(_cve(descriptions=descriptions))
    assert result is not None
    assert result[1] == "No description available"


def test_description_is_stripped():
    result = _normalize_nvd_cve(_cve(descriptions=[{"value": "  padded text \n"}]))
    assert result is not None
    assert result[1] == "padded text"


def test_metric_precedence_v40_over_v31_and_v30():
    metrics = {
        **_metrics("cvssMetricV30", 3.0, "LOW"),
        **_metrics("cvssMetricV31", 5.0, "MEDIUM"),
        **_metrics("cvssMetricV40", 9.5, "CRITICAL"),
    }
    result = _normalize_nvd_cve(_cve(metrics=metrics))
    assert result is not None
    assert result[2] == 9.5
    assert result[3] == "Critical"


def test_metric_precedence_v31_over_v30():
    metrics = {
        **_metrics("cvssMetricV30", 3.0, "LOW"),
        **_metrics("cvssMetricV31", 5.0, "MEDIUM"),
    }
    result = _normalize_nvd_cve(_cve(metrics=metrics))
    assert result is not None
    assert result[2] == 5.0
    assert result[3] == "Medium"


def test_v30_used_when_it_is_the_only_metric():
    result = _normalize_nvd_cve(_cve(metrics=_metrics("cvssMetricV30", 3.0, "LOW")))
    assert result is not None
    assert result[2] == 3.0
    assert result[3] == "Low"


def test_no_metrics_gives_none_score_and_severity():
    result = _normalize_nvd_cve(_cve(metrics={}))
    assert result is not None
    assert result[2] is None
    assert result[3] is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(11.0, 10.0), (10.0, 10.0), (0.0, 0.0), (-2.5, 0.0), ("8.2", 8.2), (6, 6.0)],
)
def test_score_is_clamped_and_coerced(raw, expected):
    result = _normalize_nvd_cve(_cve(metrics=_metrics("cvssMetricV31", raw, "HIGH")))
    assert result is not None
    assert result[2] == expected


@pytest.mark.parametrize("raw", ["not-a-number", [], {}])
def test_non_numeric_score_gives_none(raw):
    result = _normalize_nvd_cve(_cve(metrics=_metrics("cvssMetricV31", raw, "HIGH")))
    assert result is not None
    assert result[2] is None


@pytest.mark.parametrize("label", ["CRITICAL", "high", " Medium ", "LoW"])
def test_known_severity_labels_are_capitalised(label):
    result = _normalize_nvd_cve(_cve(metrics=_metrics("cvssMetricV31", 5.0, label)))
    assert result is not None
    assert result[3] == label.strip().capitalize()


@pytest.mark.parametrize("label", ["EXTREME", "NONE", "unknown"])
def test_unknown_severity_gives_none(label):
    result = _normalize_nvd_cve(_cve(metrics=_metrics("cvssMetricV31", 5.0, label)))
    assert result is not None
    assert result[3] is None


@pytest.mark.parametrize(
    ("published", "expected"),
    [
        ("2021-12-10T10:15:09", date(2021, 12, 10)),
        ("2021-12-10T10:15:09.143", date(2021, 12, 10)),
        ("2021-12-10", date(2021, 12, 10)),
    ],
)
def test_published_date_is_parsed(published, expected):
    result = _normalize_nvd_cve(_cve(published=published))
    assert result is not None
    assert result[4] == expected


@pytest.mark.parametrize("published", ["not-a-date", "2024-13-45T00:00:00", "", None])
def test_bad_or_missing_published_date_gives_none(published):
    result = _normalize_nvd_cve(_cve(published=published))
    assert result is not None
    assert result[4] is None


def _row(**overrides) -> SimpleNamespace:
    values = {
        "description": "A flaw.",
        "cvss_score": 7.5,
        "severity": "High",
        "published_date": date(2024, 3, 5),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _apply(row, **overrides) -> bool:
    kwargs = {
        "description": "A flaw.",
        "cvss_score": 7.5,
        "severity": "High",
        "published_date": date(2024, 3, 5),
    }
    kwargs.update(overrides)
    return _apply_normalized_cve(row, **kwargs)


def test_apply_returns_false_and_leaves_row_when_nothing_changed():
    row = _row()
    assert _apply(row) is False
    assert row == _row()


@pytest.mark.parametrize(
    ("field", "new_value"),
    [
        ("description", "Different text."),
        ("cvss_score", 9.8),
        ("cvss_score", None),
        ("severity", "Critical"),
        ("severity", None),
        ("published_date", date(2024, 3, 6)),
        ("published_date", None),
    ],
)
def test_apply_returns_true_and_updates_changed_field(field, new_value):
    row = _row()
    assert _apply(row, **{field: new_value}) is True
    assert getattr(row, field) == new_value


def test_apply_clamps_published_date_to_max():
    row = _row(published_date=None)
    changed = _apply(row, published_date=date(2030, 1, 1), max_published_date=date(2025, 6, 1))
    assert changed is True
    assert row.published_date == date(2025, 6, 1)


def test_apply_clamped_date_equal_to_existing_is_unchanged():
    row = _row(published_date=date(2025, 6, 1))
    changed = _apply(row, published_date=date(2030, 1, 1), max_published_date=date(2025, 6, 1))
    assert changed is False
    assert row.published_date == date(2025, 6, 1)


def test_apply_date_before_max_is_not_altered():
    row = _row(published_date=None)
    _apply(row, published_date=date(2024, 3, 5), max_published_date=date(2025, 6, 1))
    assert row.published_date == date(2024, 3, 5)

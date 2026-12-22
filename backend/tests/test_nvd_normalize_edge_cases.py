"""NVD records whose id is null, and CVSS v2 metrics, which keep severity outside cvssData."""

import pytest

from app.ingestors.nvd import _normalize_nvd_cve


def _score_and_severity(metrics):
    _, _, score, severity, _ = _normalize_nvd_cve({"id": "CVE-2008-0001", "metrics": metrics})
    return score, severity


def test_null_id_is_skipped_not_raised():
    assert _normalize_nvd_cve({"id": None}) is None


@pytest.mark.parametrize("label, expected", [("HIGH", "High"), ("MEDIUM", "Medium")])
def test_v2_only_record_keeps_its_severity(label, expected):
    metric = {"cvssData": {"baseScore": 7.5}, "baseSeverity": label}

    assert _score_and_severity({"cvssMetricV2": [metric]}) == (7.5, expected)


def test_v3_severity_still_comes_from_cvss_data():
    metric = {"cvssData": {"baseScore": 9.8, "baseSeverity": "CRITICAL"}, "baseSeverity": "LOW"}

    assert _score_and_severity({"cvssMetricV31": [metric]}) == (9.8, "Critical")

"""_normalize_cisa_kev must skip records with a missing or null cveID."""

import pytest

from app.ingestors.cisa_kev import _normalize_cisa_kev


def _record(**overrides):
    base = {
        "cveID": "cve-2024-12345",
        "vendorProject": "Acme",
        "product": "Widget",
        "dateAdded": "2024-05-01",
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize("bad", [None, "", "   ", "not-a-cve"])
def test_bad_cve_id_returns_none(bad):
    assert _normalize_cisa_kev(_record(cveID=bad)) is None


def test_absent_cve_id_returns_none():
    item = _record()
    del item["cveID"]
    assert _normalize_cisa_kev(item) is None


def test_valid_record_is_normalised():
    result = _normalize_cisa_kev(_record())
    assert result is not None
    cve_id, vendor, product, _date_added = result
    assert cve_id == "CVE-2024-12345"
    assert vendor == "Acme"
    assert product == "Widget"

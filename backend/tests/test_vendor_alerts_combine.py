"""Tests for how VendorAlertService combines, dedupes, sorts and pages matches.

Also covers the severity helpers. The session is mocked; the fuzzy pass,
other-alerts fetch, KEV ingest lookup and normalization logging are patched
so only the combine logic is under test.
"""

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.schemas.vendor_alert import VendorAlert
from app.services.vendor_alerts import (
    VendorAlertService,
    _compute_severity_breakdown,
    _normalize_severity,
)

# ---------------------------------------------------------------------------
# Session and row factories
# ---------------------------------------------------------------------------


def _mock_session():
    s = MagicMock()
    s.execute = AsyncMock()
    s.rollback = AsyncMock()
    return s


def _count_result(n: int):
    r = MagicMock()
    r.scalar_one.return_value = n
    return r


def _rows_result(rows: list):
    r = MagicMock()
    r.all.return_value = rows
    return r


def _row(
    cve_id,
    *,
    vendor_name="Microsoft",
    org_product="",
    kev_product="Windows",
    cvss=7.5,
    severity="High",
    due_date=None,
):
    row = MagicMock()
    row.vendor_name = vendor_name
    row.org_product = org_product
    row.cve_id = cve_id
    row.kev_product = kev_product
    row.due_date = due_date
    row.description = f"{cve_id} description"
    row.cvss_score = cvss
    row.severity = severity
    row.published_date = None
    return row


def _exact_session(rows: list, vendor_names: list[str]):
    """Session whose exact pass returns ``rows`` and every vendor matches exactly.

    With no unmatched vendors the alias pass issues no queries; the fuzzy
    pass, other-alerts fetch and ingest lookup are patched by ``_service``.
    """
    session = _mock_session()
    session.execute = AsyncMock(
        side_effect=[
            _count_result(len(vendor_names)),  # vendor count
            _rows_result(rows),  # exact pass
            _rows_result([(n,) for n in vendor_names]),  # all vendor names
        ]
    )
    return session


def _service(session, other_alerts=None):
    svc = VendorAlertService(session)
    patches = {
        "_run_fuzzy_pass": AsyncMock(return_value=[]),
        "_fetch_other_alerts": AsyncMock(return_value=other_alerts or []),
        "_last_kev_ingest": AsyncMock(return_value=None),
    }
    for name, mock in patches.items():
        patcher = patch.object(svc, name, new=mock)
        patcher.start()
    return svc, patches


@pytest.fixture(autouse=True)
def _no_normalization_log():
    with patch("app.services.vendor_alerts.fire_and_forget_normalization_log") as m:
        yield m


@pytest.fixture(autouse=True)
def _stop_patches():
    yield
    patch.stopall()


def _other_alert() -> VendorAlert:
    return VendorAlert(
        vendor_name="Elsewhere",
        org_product="",
        cve_id="CVE-2099-0001",
        kev_product="Thing",
        due_date=None,
        description="trending",
        cvss_score=9.0,
        severity_label="Critical",
        risk_score=90.0,
        published_date=None,
        in_org_stack=False,
    )


# ---------------------------------------------------------------------------
# _normalize_severity
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("severity", "cvss", "expected"),
    [
        ("Low", 9.9, "Low"),  # text label wins over a high CVSS score
        ("critical", 1.0, "Critical"),  # case-insensitive
        ("  MEDIUM ", 9.9, "Medium"),  # whitespace stripped
        ("High", None, "High"),
    ],
)
def test_normalize_severity_prefers_text_label_over_cvss(severity, cvss, expected):
    assert _normalize_severity(severity, cvss) == expected


@pytest.mark.parametrize(
    ("cvss", "expected"),
    [
        (10.0, "Critical"),
        (9.0, "Critical"),
        (8.99, "High"),
        (7.0, "High"),
        (6.99, "Medium"),
        (4.0, "Medium"),
        (3.99, "Low"),
        (0.0, "Low"),
    ],
)
def test_normalize_severity_falls_back_to_cvss_bands(cvss, expected):
    assert _normalize_severity(None, cvss) == expected


def test_normalize_severity_unrecognised_text_uses_cvss():
    assert _normalize_severity("Bogus", 8.0) == "High"
    assert _normalize_severity("", 4.5) == "Medium"


def test_normalize_severity_none_gives_unknown():
    assert _normalize_severity(None, None) == "Unknown"
    assert _normalize_severity("Bogus", None) == "Unknown"
    assert _normalize_severity("", None) == "Unknown"


# ---------------------------------------------------------------------------
# _compute_severity_breakdown
# ---------------------------------------------------------------------------


def test_compute_severity_breakdown_counts_each_bucket():
    combined = [
        {"severity": "Critical", "cvss_score": 9.8},
        {"severity": None, "cvss_score": 9.1},  # Critical via CVSS
        {"severity": "High", "cvss_score": None},
        {"severity": None, "cvss_score": 7.2},  # High via CVSS
        {"severity": "Medium", "cvss_score": 2.0},
        {"severity": "Low", "cvss_score": 9.9},
        {"severity": None, "cvss_score": 1.0},  # Low via CVSS
        {"severity": None, "cvss_score": None},
    ]
    b = _compute_severity_breakdown(combined)
    assert (b.critical, b.high, b.medium, b.low, b.unknown) == (2, 2, 1, 2, 1)
    assert b.critical + b.high + b.medium + b.low + b.unknown == len(combined)


def test_compute_severity_breakdown_empty_is_all_zero():
    b = _compute_severity_breakdown([])
    assert (b.critical, b.high, b.medium, b.low, b.unknown) == (0, 0, 0, 0, 0)


# ---------------------------------------------------------------------------
# Dedupe by (vendor, CVE)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_product_specific_row_replaces_bare_vendor_row():
    bare = _row("CVE-2024-0001", org_product="", kev_product="SharePoint", cvss=8.0)
    specific = _row(
        "CVE-2024-0001", org_product="SharePoint", kev_product="sharepoint", cvss=8.0
    )
    svc, _ = _service(_exact_session([bare, specific], ["Microsoft"]))

    result = await svc.get_alerts(org_id=1)

    assert result.total_matched == 1
    assert len(result.items) == 1
    assert result.items[0].product_specific is True
    assert result.items[0].org_product == "SharePoint"


@pytest.mark.asyncio
async def test_bare_row_does_not_replace_product_specific_row():
    specific = _row(
        "CVE-2024-0001", org_product="SharePoint", kev_product="SharePoint", cvss=8.0
    )
    bare = _row("CVE-2024-0001", org_product="", kev_product="SharePoint", cvss=8.0)
    svc, _ = _service(_exact_session([specific, bare], ["Microsoft"]))

    result = await svc.get_alerts(org_id=1)

    assert result.total_matched == 1
    assert result.items[0].product_specific is True
    assert result.items[0].org_product == "SharePoint"


@pytest.mark.asyncio
async def test_dedupe_is_per_vendor_and_cve():
    rows = [
        _row("CVE-2024-0001", vendor_name="Microsoft"),
        _row("CVE-2024-0001", vendor_name="Cisco"),  # same CVE, other vendor
        _row("CVE-2024-0002", vendor_name="Microsoft"),  # same vendor, other CVE
    ]
    svc, _ = _service(_exact_session(rows, ["Microsoft", "Cisco"]))

    result = await svc.get_alerts(org_id=1)

    assert result.total_matched == 3
    assert {(i.vendor_name, i.cve_id) for i in result.items} == {
        ("Microsoft", "CVE-2024-0001"),
        ("Cisco", "CVE-2024-0001"),
        ("Microsoft", "CVE-2024-0002"),
    }


# ---------------------------------------------------------------------------
# Sort order
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sort_product_specific_then_cvss_desc_then_due_date_nulls_last():
    rows = [
        _row("CVE-A-null-due", cvss=9.8, severity="Critical", due_date=None),
        _row("CVE-B-old-due", cvss=9.8, severity="Critical", due_date=date(2024, 1, 1)),
        _row("CVE-C-new-due", cvss=9.8, severity="Critical", due_date=date(2024, 6, 1)),
        _row("CVE-D-mid-cvss", cvss=5.0, severity="Medium", due_date=date(2024, 12, 1)),
        _row(
            "CVE-E-product",
            org_product="Exchange",
            kev_product="Exchange",
            cvss=3.0,
            severity="Low",
        ),
        _row("CVE-F-no-cvss", cvss=None, severity=None, due_date=date(2024, 12, 31)),
    ]
    svc, _ = _service(_exact_session(rows, ["Microsoft"]))

    result = await svc.get_alerts(org_id=1)

    assert [i.cve_id for i in result.items] == [
        "CVE-E-product",  # product-specific beats higher CVSS
        "CVE-C-new-due",  # CVSS tie: most recent due date first
        "CVE-B-old-due",
        "CVE-A-null-due",  # null due date last within the tie
        "CVE-D-mid-cvss",
        "CVE-F-no-cvss",  # missing CVSS sorts as 0
    ]


# ---------------------------------------------------------------------------
# Pagination and other_alerts
# ---------------------------------------------------------------------------


def _five_rows():
    return [
        _row(f"CVE-2024-000{n}", cvss=float(n), severity="High", due_date=None)
        for n in range(1, 6)
    ]


@pytest.mark.asyncio
async def test_page_two_slices_sorted_list_and_skips_other_alerts():
    svc, patches = _service(
        _exact_session(_five_rows(), ["Microsoft"]), other_alerts=[_other_alert()]
    )

    result = await svc.get_alerts(org_id=1, page=2, page_size=2)

    assert result.page == 2
    assert result.page_size == 2
    assert result.total_matched == 5
    # CVSS descending: 5,4 | 3,2 | 1 -> page 2 is 3 and 2
    assert [i.cve_id for i in result.items] == ["CVE-2024-0003", "CVE-2024-0002"]
    assert result.other_alerts == []
    patches["_fetch_other_alerts"].assert_not_awaited()


@pytest.mark.asyncio
async def test_page_beyond_end_returns_no_items_but_keeps_total():
    svc, patches = _service(_exact_session(_five_rows(), ["Microsoft"]))

    result = await svc.get_alerts(org_id=1, page=4, page_size=2)

    assert result.items == []
    assert result.total_matched == 5
    assert result.other_alerts == []
    patches["_fetch_other_alerts"].assert_not_awaited()


@pytest.mark.asyncio
async def test_page_one_fetches_other_alerts_excluding_all_matched_cves():
    other = _other_alert()
    svc, patches = _service(_exact_session(_five_rows(), ["Microsoft"]), other_alerts=[other])

    result = await svc.get_alerts(org_id=1, page=1, page_size=2)

    assert [i.cve_id for i in result.items] == ["CVE-2024-0005", "CVE-2024-0004"]
    assert result.other_alerts == [other]
    patches["_fetch_other_alerts"].assert_awaited_once()
    kwargs = patches["_fetch_other_alerts"].await_args.kwargs
    # Excludes every matched CVE, not just the ones on this page.
    assert kwargs["exclude_cve_ids"] == {f"CVE-2024-000{n}" for n in range(1, 6)}
    assert kwargs["limit"] == 5


@pytest.mark.asyncio
async def test_severity_breakdown_covers_all_pages_not_just_current():
    svc, _ = _service(_exact_session(_five_rows(), ["Microsoft"]))

    result = await svc.get_alerts(org_id=1, page=1, page_size=1)

    assert len(result.items) == 1
    assert result.severity_breakdown.high == 5


# ---------------------------------------------------------------------------
# Alias pass failure
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_alias_query_error_rolls_back_and_other_matches_still_return():
    cisco = _row("CVE-2024-0100", vendor_name="Cisco", cvss=9.0, severity="Critical")
    session = _mock_session()
    session.execute = AsyncMock(
        side_effect=[
            _count_result(2),  # vendor count
            _rows_result([cisco]),  # exact pass
            _rows_result([("Cisco",), ("AWS",)]),  # all vendor names
            SQLAlchemyError("alias query failed"),  # the single alias query (AWS)
        ]
    )
    svc, patches = _service(session)

    result = await svc.get_alerts(org_id=1)

    session.rollback.assert_awaited_once()
    assert session.execute.await_count == 4  # no further queries after the alias error
    # The alias vendor is still handed to the fuzzy pass as unmatched.
    patches["_run_fuzzy_pass"].assert_awaited_once_with(1, {"AWS"})
    assert result.total_matched == 1
    assert [i.cve_id for i in result.items] == ["CVE-2024-0100"]
    assert result.items[0].vendor_name == "Cisco"
    assert result.reason is None

"""A client that disconnects mid-body must not 500 the routes that re-read the body.

``create_domain``, ``create_vendor`` and ``update_vendor`` call ``await request.json()``
by hand next to a body FastAPI has already parsed, and catch only ``(ValueError,
TypeError)``. Issue #319 asks whether a mid-stream disconnect can reach that read and
surface as a 500. The documented outcome is a 4xx, not a 500.

Each route gets two requests, with the org check and repository patched the way
``test_org_domains.py`` and ``test_org_vendors.py`` do it:

* a control with a complete valid body, which must reach the handler and succeed (so the
  patched auth/org path really lets a request through);
* the same request cut off by ``http.disconnect`` mid-body, driven straight through the
  ASGI app, which must give 400 and must never reach the repository.

The disconnect is rejected while FastAPI reads the body for its own parameter, before the
handler body (and its hand-written ``request.json()``) runs. That is why the cached read is
benign today.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient

from app.main import app

_ORG_ID = 1

_fake_domain = MagicMock()
_fake_domain.id = 1
_fake_domain.org_id = _ORG_ID
_fake_domain.domain_name = "example.com"
_fake_domain.is_verified = False
_fake_domain.added_by = 1
_fake_domain.created_at = datetime(2024, 1, 1, tzinfo=UTC)
_fake_domain.updated_at = datetime(2024, 1, 1, tzinfo=UTC)

_fake_vendor = MagicMock()
_fake_vendor.id = 1
_fake_vendor.org_id = _ORG_ID
_fake_vendor.vendor_name = "Microsoft"
_fake_vendor.product_name = "Windows"
_fake_vendor.created_at = datetime(2024, 1, 1, tzinfo=UTC)
_fake_vendor.updated_at = datetime(2024, 1, 1, tzinfo=UTC)
_fake_vendor.matched_kev_count = 3

_DOMAIN_CHECK_ORG = "app.api.routes.v1.domains.check_org_access"
_VENDOR_CHECK_ORG = "app.api.routes.v1.vendors._check_org_access"
_DOMAIN_REPO = "app.repositories.org_domain.SqlOrgDomainRepository.create"
_VENDOR_CREATE = "app.repositories.org_vendor.SqlOrgVendorRepository.create"
_VENDOR_UPDATE = "app.repositories.org_vendor.SqlOrgVendorRepository.update"

# id, method, path, full valid body, truncated body, check_org patch, repo patch, repo result, ok status
CASES = [
    pytest.param(
        "POST",
        f"/api/v1/organizations/{_ORG_ID}/domains",
        {"domain_name": "example.com"},
        b'{"domain_name": "exa',
        _DOMAIN_CHECK_ORG,
        _DOMAIN_REPO,
        _fake_domain,
        201,
        id="create_domain",
    ),
    pytest.param(
        "POST",
        f"/api/v1/organizations/{_ORG_ID}/vendors",
        {"vendor_name": "Microsoft", "product_name": "Windows"},
        b'{"vendor_name": "Micro',
        _VENDOR_CHECK_ORG,
        _VENDOR_CREATE,
        _fake_vendor,
        201,
        id="create_vendor",
    ),
    pytest.param(
        "PUT",
        f"/api/v1/organizations/{_ORG_ID}/vendors/1",
        {"vendor_name": "Microsoft", "product_name": "Office"},
        b'{"vendor_name": "Micro',
        _VENDOR_CHECK_ORG,
        _VENDOR_UPDATE,
        _fake_vendor,
        200,
        id="update_vendor",
    ),
]


async def _send_with_disconnect(method: str, path: str, partial: bytes) -> list[dict]:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"testserver"),
            (b"authorization", b"Bearer fake-test-token"),
            (b"content-type", b"application/json"),
            (b"content-length", b"100"),
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }
    events = [
        {"type": "http.request", "body": partial, "more_body": True},
        {"type": "http.disconnect"},
    ]
    sent: list[dict] = []

    async def receive():
        return events.pop(0) if events else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    return sent


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path", "valid_body", "partial", "check_org", "repo", "result", "ok_status"),
    CASES,
)
async def test_handler_reached_by_control_and_disconnect_is_400(
    client: AsyncClient,
    method: str,
    path: str,
    valid_body: dict,
    partial: bytes,
    check_org: str,
    repo: str,
    result: MagicMock,
    ok_status: int,
):
    repo_mock = AsyncMock(return_value=result)
    with patch(check_org, new=AsyncMock(return_value=None)), patch(repo, new=repo_mock):
        # Control: a complete body gets past auth and the org check into the handler.
        resp = await client.request(method, path, json=valid_body)
        assert resp.status_code == ok_status
        assert repo_mock.await_count == 1

        # Disconnect mid-body: documented outcome is a 400, never a 500.
        repo_mock.reset_mock()
        sent = await _send_with_disconnect(method, path, partial)

    starts = [m for m in sent if m["type"] == "http.response.start"]
    assert starts, "no response was sent"
    assert starts[0]["status"] == 400
    assert repo_mock.await_count == 0

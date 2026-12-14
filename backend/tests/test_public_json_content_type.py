"""The three public JSON routes refuse a non-JSON Content-Type (415), after the flag check."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.core.limiter import limiter
from app.services import readiness_quiz
from tests.test_readiness_quiz import load_fixture_set

ROUTES = [
    ("/api/v1/public/readiness/score", b'{"version": "v1", "answers": {}}'),
    ("/api/v1/public/readiness/events", b'{"version": "v1", "step": "started"}'),
    ("/api/v1/public/domain-check", b'{"domain": "example.com"}'),
]
IDS = ["score", "events", "domain-check"]


@pytest.fixture
def flag_on(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "ENABLE_PUBLIC_READINESS", True)
    monkeypatch.setattr(readiness_quiz, "get_question_set", load_fixture_set)
    limiter.reset()
    yield
    limiter.reset()


@pytest.mark.asyncio
@pytest.mark.parametrize(("url", "body"), ROUTES, ids=IDS)
@pytest.mark.parametrize("content_type", ["text/plain", "application/x-www-form-urlencoded", ""])
async def test_non_json_content_type_is_415(client: AsyncClient, flag_on, url, body, content_type):
    headers = {"Content-Type": content_type} if content_type else {}
    resp = await client.post(url, content=body, headers=headers)
    assert resp.status_code == 415


@pytest.mark.asyncio
@pytest.mark.parametrize(("url", "body"), ROUTES, ids=IDS)
async def test_flag_off_404_wins_over_content_type(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, url, body
):
    monkeypatch.setattr(settings, "ENABLE_PUBLIC_READINESS", False)
    monkeypatch.setattr(readiness_quiz, "get_question_set", load_fixture_set)
    limiter.reset()
    try:
        resp = await client.post(url, content=body, headers={"Content-Type": "text/plain"})
        assert resp.status_code == 404
    finally:
        limiter.reset()


@pytest.mark.asyncio
@pytest.mark.parametrize(("url", "body"), ROUTES, ids=IDS)
@pytest.mark.parametrize(
    "content_type", ["application/json; charset=utf-8", "Application/JSON", "application/json"]
)
async def test_json_content_type_with_parameters_is_not_415(
    client: AsyncClient, flag_on, url, body, content_type
):
    # An empty object fails validation (422) without touching the DB or DNS.
    resp = await client.post(url, content=b"{}", headers={"Content-Type": content_type})
    assert resp.status_code == 422

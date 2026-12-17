"""Census ACS negative sentinels (e.g. -666666666) for missing income count as missing."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.config import get_settings
from app.ingestors import econ

_FIPS = [f"{i:02d}" for i in range(1, 57)]


def _rows(header: list[str], values: dict[str, str]) -> list[list[str]]:
    return [header] + [[values.get(f, "100"), "Name", f] for f in _FIPS]


async def _run(monkeypatch: pytest.MonkeyPatch, income_overrides: dict[str, str]) -> AsyncMock:
    monkeypatch.setattr(get_settings(), "CENSUS_API_KEY", "")
    cbp = _rows(["ESTAB", "NAME", "state"], {})
    income = _rows(["B19013_001E", "NAME", "state"], dict.fromkeys(_FIPS, "60000"))
    for fips, value in income_overrides.items():
        income[1 + _FIPS.index(fips)][0] = value
    monkeypatch.setattr(econ, "get_json_capped", AsyncMock(side_effect=[cbp, income]))
    upsert = AsyncMock()
    monkeypatch.setattr(econ, "_upsert_economic_indicator", upsert)
    db = MagicMock()
    db.commit = AsyncMock()
    await econ.ingest_region_economics_from_census(db)
    return upsert


async def test_negative_income_sentinel_raises_like_missing_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(RuntimeError, match="Census response incomplete: 1 of"):
        await _run(monkeypatch, {"06": "-666666666"})


async def test_valid_income_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    upsert = await _run(monkeypatch, {})
    assert upsert.await_count > 0

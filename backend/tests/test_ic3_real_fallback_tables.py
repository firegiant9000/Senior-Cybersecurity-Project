"""Integrity tests for the IC3 fallback weight tables and fallback seeding."""

from __future__ import annotations

from collections import defaultdict
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.ingestors.ic3_real import (
    _DEFAULT_SECTOR_WEIGHTS,
    ATTACK_SECTOR_WEIGHTS,
    IC3_FALLBACK_DATA,
    STATE_POPULATION_SHARES,
    _ingest_fallback,
    get_sector_weights,
)

ALL_FALLBACK_ATTACK_TYPES = sorted(
    {crime["attack_type"] for crimes in IC3_FALLBACK_DATA.values() for crime in crimes}
)


def _make_session() -> MagicMock:
    session = MagicMock()
    session.add = MagicMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    return session


def _added(session: MagicMock) -> list:
    return [call.args[0] for call in session.add.call_args_list]


@pytest.mark.parametrize("attack_type", sorted(ATTACK_SECTOR_WEIGHTS))
def test_attack_sector_weights_sum_to_one_without_repeats(attack_type: str) -> None:
    weights = ATTACK_SECTOR_WEIGHTS[attack_type]
    sectors = [sector for sector, _ in weights]
    assert len(sectors) == len(set(sectors)), f"repeated sector in {attack_type}"
    assert sum(weight for _, weight in weights) == pytest.approx(1.0, abs=1e-6)


def test_default_sector_weights_sum_to_one_without_repeats() -> None:
    sectors = [sector for sector, _ in _DEFAULT_SECTOR_WEIGHTS]
    assert len(sectors) == len(set(sectors))
    assert sum(weight for _, weight in _DEFAULT_SECTOR_WEIGHTS) == pytest.approx(1.0, abs=1e-6)


def test_state_population_shares_sum_and_uniqueness() -> None:
    states = [state for state, _ in STATE_POPULATION_SHARES]
    assert len(states) == len(set(states))
    assert 0.98 <= sum(share for _, share in STATE_POPULATION_SHARES) <= 1.02


@pytest.mark.parametrize("attack_type", ALL_FALLBACK_ATTACK_TYPES)
def test_every_fallback_attack_type_resolves_to_non_default(attack_type: str) -> None:
    assert get_sector_weights(attack_type) is not _DEFAULT_SECTOR_WEIGHTS


def test_data_breach_entries_resolve_to_personal_data_breach() -> None:
    expected = ATTACK_SECTOR_WEIGHTS["Personal Data Breach"]
    found = 0
    for year in (2024, 2025):
        for crime in IC3_FALLBACK_DATA[year]:
            if crime["attack_type"] == "Data Breach":
                found += 1
                assert get_sector_weights("Data Breach") is expected
    assert found >= 1


def test_unknown_attack_type_returns_default() -> None:
    assert get_sector_weights("Zzz Unknown Attack Kind 123") is _DEFAULT_SECTOR_WEIGHTS


async def test_ingest_fallback_adds_only_requested_year_within_national_total() -> None:
    session = _make_session()

    count = await _ingest_fallback(session, [2024])

    incidents = _added(session)
    assert count == len(incidents) > 0
    assert {inc.year for inc in incidents} == {2024}
    session.commit.assert_awaited_once()

    loss_by_type: dict[str, float] = defaultdict(float)
    for inc in incidents:
        loss_by_type[inc.attack_type] += inc.loss_amount
    national = defaultdict(float)
    for crime in IC3_FALLBACK_DATA[2024]:
        national[crime["attack_type"]] += crime["total_loss"]
    for attack_type, loss in loss_by_type.items():
        assert loss <= national[attack_type] * (1 + 1e-9), attack_type
    assert sum(loss_by_type.values()) <= sum(national.values()) * (1 + 1e-9)


async def test_ingest_fallback_skips_unknown_year() -> None:
    assert 9999 not in IC3_FALLBACK_DATA
    session = _make_session()

    count = await _ingest_fallback(session, [9999])

    assert count == 0
    session.add.assert_not_called()
    session.execute.assert_not_awaited()

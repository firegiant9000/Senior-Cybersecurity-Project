"""Unit tests for evaluate_readiness (legacy readiness mapping over intake)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.schemas.assessment_intake import (
    AssessmentIntakeResponse,
    AssessmentTier,
    TierDefinition,
    TierRequirement,
)
from app.services.assessment_readiness import _NEXT_STEP_MAP, evaluate_readiness

_PATCH_TARGET = "app.services.assessment_intake.evaluate_intake"


def _req(key: str, *, met: bool) -> TierRequirement:
    return TierRequirement(key=key, label=f"label-{key}", met=met, detail=f"detail-{key}")


def _tier(tier: AssessmentTier, reqs: list[TierRequirement]) -> TierDefinition:
    return TierDefinition(
        tier=tier,
        label=tier.value,
        description="",
        requirements=reqs,
        all_met=all(r.met for r in reqs),
        unlocks=[],
    )


def _intake(current: AssessmentTier, tiers: list[TierDefinition]) -> AssessmentIntakeResponse:
    return AssessmentIntakeResponse(
        current_tier=current,
        tiers=tiers,
        next_tier=None,
        next_tier_progress=0.0,
        fields_to_advance=[],
    )


async def _run(intake: AssessmentIntakeResponse):
    with patch(_PATCH_TARGET, new=AsyncMock(return_value=intake)):
        return await evaluate_readiness(MagicMock(), AsyncMock())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("current", "expected"),
    [
        (AssessmentTier.INCOMPLETE, "minimal"),
        (AssessmentTier.BASIC, "good"),
        (AssessmentTier.ENHANCED, "good"),
        (AssessmentTier.COMPREHENSIVE, "comprehensive"),
    ],
)
async def test_tier_mapping(current, expected):
    result = await _run(_intake(current, []))
    assert result.tier == expected


@pytest.mark.asyncio
async def test_duplicate_keys_across_tiers_appear_once():
    intake = _intake(
        AssessmentTier.ENHANCED,
        [
            _tier(AssessmentTier.BASIC, [_req("name", met=True), _req("vendors", met=True)]),
            _tier(AssessmentTier.ENHANCED, [_req("vendors", met=True), _req("revenue", met=False)]),
            _tier(AssessmentTier.COMPREHENSIVE, [_req("revenue", met=False)]),
        ],
    )
    result = await _run(intake)
    assert [i.key for i in result.items] == ["name", "vendors", "revenue"]


@pytest.mark.asyncio
async def test_only_basic_items_are_required_and_first_occurrence_wins():
    intake = _intake(
        AssessmentTier.ENHANCED,
        [
            _tier(AssessmentTier.BASIC, [_req("name", met=True)]),
            _tier(AssessmentTier.ENHANCED, [_req("name", met=True), _req("vendors", met=True)]),
            _tier(AssessmentTier.COMPREHENSIVE, [_req("uploads", met=False)]),
        ],
    )
    result = await _run(intake)
    required = {i.key: i.required for i in result.items}
    assert required == {"name": True, "vendors": False, "uploads": False}


@pytest.mark.asyncio
async def test_is_ready_true_when_all_basic_met_even_if_optional_unmet():
    intake = _intake(
        AssessmentTier.BASIC,
        [
            _tier(
                AssessmentTier.BASIC, [_req("name", met=True), _req("identity_signal", met=True)]
            ),
            _tier(AssessmentTier.ENHANCED, [_req("vendors", met=False)]),
        ],
    )
    result = await _run(intake)
    assert result.is_ready is True


@pytest.mark.asyncio
async def test_is_ready_false_when_any_basic_unmet():
    intake = _intake(
        AssessmentTier.INCOMPLETE,
        [
            _tier(
                AssessmentTier.BASIC, [_req("name", met=True), _req("identity_signal", met=False)]
            ),
            _tier(AssessmentTier.ENHANCED, [_req("vendors", met=True)]),
        ],
    )
    result = await _run(intake)
    assert result.is_ready is False


@pytest.mark.asyncio
async def test_readiness_pct_is_rounded_done_over_total():
    intake = _intake(
        AssessmentTier.BASIC,
        [
            _tier(AssessmentTier.BASIC, [_req("name", met=True)]),
            _tier(AssessmentTier.ENHANCED, [_req("vendors", met=True), _req("domains", met=False)]),
        ],
    )
    result = await _run(intake)
    assert result.readiness_pct == round(2 / 3 * 100, 1)
    assert result.readiness_pct == 66.7


@pytest.mark.asyncio
async def test_readiness_pct_zero_with_no_items():
    result = await _run(_intake(AssessmentTier.INCOMPLETE, []))
    assert result.readiness_pct == 0.0
    assert result.items == []
    assert result.next_steps == []


@pytest.mark.asyncio
async def test_no_basic_items_is_ready():
    intake = _intake(
        AssessmentTier.ENHANCED,
        [_tier(AssessmentTier.ENHANCED, [_req("vendors", met=False)])],
    )
    result = await _run(intake)
    assert result.is_ready is True


@pytest.mark.asyncio
async def test_next_steps_only_unmet_mapped_in_order_skipping_unmapped():
    intake = _intake(
        AssessmentTier.BASIC,
        [
            _tier(
                AssessmentTier.BASIC,
                [
                    _req("name", met=True),
                    _req("industry", met=False),
                    _req("not_mapped", met=False),
                ],
            ),
            _tier(
                AssessmentTier.ENHANCED,
                [_req("vendors", met=False), _req("domains", met=True), _req("revenue", met=False)],
            ),
        ],
    )
    result = await _run(intake)
    assert result.next_steps == [
        _NEXT_STEP_MAP["industry"],
        _NEXT_STEP_MAP["vendors"],
        _NEXT_STEP_MAP["revenue"],
    ]

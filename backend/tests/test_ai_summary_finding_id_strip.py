"""Offline tests for stripping "(Finding <12 hex>)" tags from AI summary prose."""

from __future__ import annotations

import pytest

from app.schemas.ai_summary import StructuredSummary
from app.services.ai_summary import _ground_citations, _strip_finding_ids

FID = "06b4624cf89b"


def _summary(*, context="ctx", action="act", rationale="why", ids=None):
    return StructuredSummary.model_validate(
        {
            "narrative": f"Narrative (Finding {FID}) stays",
            "posture_statement": f"Posture (Finding {FID})",
            "notable_risks": [
                {
                    "title": f"Title (Finding {FID})",
                    "severity": "high",
                    "context": context,
                    "finding_ids": ids if ids is not None else [FID],
                }
            ],
            "data_gaps": [],
            "next_steps": [{"priority": 1, "action": action, "rationale": rationale}],
        }
    )


def test_removed_from_rationale_action_and_context():
    s = _summary(
        context=f"Exposed bucket (Finding {FID}) is public.",
        action=f"Enable MFA (Finding {FID}).",
        rationale=f"(Finding {FID}) Admins lack it",
    )
    out = _strip_finding_ids(s)
    assert out.notable_risks[0].context == "Exposed bucket is public."
    assert out.next_steps[0].action == "Enable MFA."
    assert out.next_steps[0].rationale == "Admins lack it"


def test_finding_ids_and_other_fields_untouched():
    out = _strip_finding_ids(_summary(context=f"x (Finding {FID})"))
    assert out.notable_risks[0].finding_ids == [FID]
    assert out.notable_risks[0].title == f"Title (Finding {FID})"
    assert out.narrative == f"Narrative (Finding {FID}) stays"
    assert out.posture_statement == f"Posture (Finding {FID})"


def test_multiple_ids_in_one_field():
    out = _strip_finding_ids(
        _summary(rationale=f"A (Finding {FID}) and B (Finding aaaaaaaaaaaa) end")
    )
    assert out.next_steps[0].rationale == "A and B end"


@pytest.mark.parametrize(
    "text",
    [
        "Affects 123456789012 accounts",
        "Patch CVE-2024-12345 now",
        "Commit 0123456789abcdef0123456789abcdef01234567 fixed it",
        f"Bare id {FID} without the form",
        f"See (Finding {FID}0) too long",
        f"See (Finding {FID[:11]}) too short",
        "Upgrade to v1.2.3 (see section 4) by 2026-01-01",
        "Step 3 of 12: review (Finding aggregate)",
    ],
)
def test_legitimate_text_preserved_byte_for_byte(text):
    out = _strip_finding_ids(_summary(context=text, action=text, rationale=text))
    assert out.notable_risks[0].context == text
    assert out.next_steps[0].action == text
    assert out.next_steps[0].rationale == text


def test_text_without_ids_unchanged_including_whitespace():
    text = "  Two  spaces,\ttab and trailing  "
    out = _strip_finding_ids(_summary(context=text, action=text, rationale=text))
    assert out.next_steps[0].action == text
    assert out.notable_risks[0].context == text


def test_input_not_mutated():
    s = _summary(action=f"Do it (Finding {FID})")
    _strip_finding_ids(s)
    assert s.next_steps[0].action == f"Do it (Finding {FID})"


def test_citations_still_grounded_as_before():
    s = _summary(context=f"c (Finding {FID})")
    kept = _strip_finding_ids(_ground_citations(s, {FID}))
    assert len(kept.notable_risks) == 1
    assert kept.notable_risks[0].finding_ids == [FID]
    dropped = _strip_finding_ids(_ground_citations(s, {"ffffffffffff"}))
    assert dropped.notable_risks == []
    assert dropped.next_steps[0].action == "act"


def test_logs_only_a_count(caplog):
    caplog.set_level("INFO", logger="app.services.ai_summary")
    _strip_finding_ids(_summary(action=f"Do (Finding {FID})"))
    assert FID not in caplog.text

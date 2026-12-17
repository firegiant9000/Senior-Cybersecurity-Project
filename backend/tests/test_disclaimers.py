"""Tests for the centralized disclaimer registry."""

from __future__ import annotations

import pytest

from app.services.disclaimers import (
    _BASE_DISCLAIMER,
    _TRANSPARENCY_NOTE,
    DisclaimerContext,
    get_confidence_message,
    get_disclaimer,
)

BASIC_MESSAGE = (
    "Baseline confidence — core profile fields provided. "
    "Add vendors and domains to improve accuracy."
)
ENHANCED_MESSAGE = "Good confidence — vendor and domain intelligence included in analysis."
COMPREHENSIVE_MESSAGE = (
    "Highest confidence — full organizational context enables the most accurate analysis."
)
INCOMPLETE_MESSAGE = "Very limited data — complete your organization profile to enable assessment."

DEFAULT_ATTRIBUTION = "Data sources: public threat intelligence databases"


class TestPrimaryText:
    @pytest.mark.parametrize("context", list(DisclaimerContext))
    def test_every_context_has_own_primary_text(self, context):
        block = get_disclaimer(context)
        assert block.primary_text
        assert block.primary_text != _BASE_DISCLAIMER

    def test_primary_texts_are_distinct(self):
        texts = {get_disclaimer(ctx).primary_text for ctx in DisclaimerContext}
        assert len(texts) == len(list(DisclaimerContext))


class TestConfidenceMessage:
    @pytest.mark.parametrize(
        ("tier", "expected"),
        [
            ("comprehensive", COMPREHENSIVE_MESSAGE),
            ("enhanced", ENHANCED_MESSAGE),
            ("basic", BASIC_MESSAGE),
            ("incomplete", INCOMPLETE_MESSAGE),
            ("minimal", BASIC_MESSAGE),
            ("good", ENHANCED_MESSAGE),
        ],
    )
    def test_tier_mapping(self, tier, expected):
        assert get_confidence_message(tier) == expected

    @pytest.mark.parametrize("tier", ["COMPREHENSIVE", "Enhanced", "BaSiC", "INCOMPLETE"])
    def test_case_insensitive(self, tier):
        assert get_confidence_message(tier) == get_confidence_message(tier.lower())

    @pytest.mark.parametrize("tier", ["bogus", "", "premium"])
    def test_unknown_tier_returns_basic(self, tier):
        assert get_confidence_message(tier) == BASIC_MESSAGE

    def test_disclaimer_uses_tier(self):
        block = get_disclaimer(DisclaimerContext.FINDINGS, tier="comprehensive")
        assert block.confidence_text == COMPREHENSIVE_MESSAGE

    def test_disclaimer_default_tier_is_basic(self):
        block = get_disclaimer(DisclaimerContext.FINDINGS)
        assert block.confidence_text == BASIC_MESSAGE


class TestDataSourceAttribution:
    @pytest.mark.parametrize("sources", [None, []])
    def test_default_attribution(self, sources):
        block = get_disclaimer(DisclaimerContext.RISK_SCORE, data_sources=sources)
        assert block.data_source_attribution == DEFAULT_ATTRIBUTION

    def test_omitted_sources_default_attribution(self):
        block = get_disclaimer(DisclaimerContext.RISK_SCORE)
        assert block.data_source_attribution == DEFAULT_ATTRIBUTION

    def test_known_keys_map_to_labels(self):
        block = get_disclaimer(
            DisclaimerContext.SMB_ADVISOR,
            data_sources=["ic3_sector_weights", "kev_vendor_match"],
        )
        assert block.data_source_attribution == "Data sources: FBI IC3, CISA KEV"

    def test_unknown_key_is_title_cased(self):
        block = get_disclaimer(DisclaimerContext.FINDINGS, data_sources=["custom_feed_name"])
        assert block.data_source_attribution == "Data sources: Custom Feed Name"

    def test_repeated_keys_appear_once_in_first_seen_order(self):
        block = get_disclaimer(
            DisclaimerContext.FINDINGS,
            data_sources=["shodan", "hibp", "shodan", "hibp", "otx"],
        )
        assert block.data_source_attribution == (
            "Data sources: Shodan, Have I Been Pwned, AlienVault OTX"
        )

    def test_label_collisions_appear_once(self):
        # "Shodan" is both the mapped label for "shodan" and the title-cased unknown key.
        block = get_disclaimer(
            DisclaimerContext.FINDINGS,
            data_sources=["Shodan", "shodan", "zeta", "shodan"],
        )
        assert block.data_source_attribution == "Data sources: Shodan, Zeta"


class TestTransparencyNote:
    @pytest.mark.parametrize("context", list(DisclaimerContext))
    def test_constant_across_contexts(self, context):
        assert get_disclaimer(context).transparency_note == _TRANSPARENCY_NOTE

    def test_constant_across_tiers_and_sources(self):
        a = get_disclaimer(
            DisclaimerContext.FINDINGS, tier="incomplete", data_sources=["dns_checks"]
        )
        b = get_disclaimer(DisclaimerContext.AI_SUMMARY, tier="comprehensive", data_sources=None)
        assert a.transparency_note == b.transparency_note == _TRANSPARENCY_NOTE

    def test_wording(self):
        assert _TRANSPARENCY_NOTE == (
            "Generated from available company-provided information and public threat "
            "intelligence data."
        )


class TestDataSourceConfidence:
    @pytest.mark.parametrize(
        ("level", "expected"),
        [
            (
                "high",
                "High confidence — KEV, IC3 and NVD data are all available for this summary.",
            ),
            (
                "medium",
                "Moderate confidence — only two of KEV, IC3 and NVD have data for this summary.",
            ),
            (
                "low",
                "Low confidence — only one of KEV, IC3 and NVD has data for this summary.",
            ),
        ],
    )
    def test_each_level_has_its_own_text(self, level, expected):
        block = get_disclaimer(DisclaimerContext.EXECUTIVE_SUMMARY, data_source_confidence=level)
        assert block.confidence_text == expected

    def test_not_intake_tier_wording(self):
        for level in ("high", "medium", "low"):
            block = get_disclaimer(
                DisclaimerContext.EXECUTIVE_SUMMARY, data_source_confidence=level
            )
            assert "profile" not in block.confidence_text
            assert block.confidence_text != BASIC_MESSAGE

    def test_level_is_case_insensitive(self):
        a = get_disclaimer(DisclaimerContext.EXECUTIVE_SUMMARY, data_source_confidence="High")
        b = get_disclaimer(DisclaimerContext.EXECUTIVE_SUMMARY, data_source_confidence="high")
        assert a.confidence_text == b.confidence_text

    def test_intake_tier_messages_unchanged(self):
        block = get_disclaimer(DisclaimerContext.FINDINGS, tier="enhanced")
        assert block.confidence_text == ENHANCED_MESSAGE

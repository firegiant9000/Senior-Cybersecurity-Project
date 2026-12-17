"""check_dns: a non-UTF-8 TXT record must not hide a later SPF or DMARC record."""

from __future__ import annotations

import dns.asyncresolver
import dns.resolver
import pytest

from app.services.domain_checks import check_dns

HOST = "example.com"
BAD = b"\xff\xfe garbage"
SPF = "v=spf1 include:_spf.example.net ~all"
DMARC = "v=DMARC1; p=reject"


class _FakeTxt:
    def __init__(self, text: str | bytes) -> None:
        self.strings = (text if isinstance(text, bytes) else text.encode(),)


class _FakeResolver:
    answers: dict[str, list[str | bytes]] = {}
    timeout = 0
    lifetime = 0

    async def resolve(self, qname: str, rdtype: str):
        value = self.answers.get(qname)
        if value is None:
            raise dns.resolver.NXDOMAIN()
        return [_FakeTxt(t) for t in value]


@pytest.fixture
def resolver(monkeypatch: pytest.MonkeyPatch) -> type[_FakeResolver]:
    _FakeResolver.answers = {}
    monkeypatch.setattr(dns.asyncresolver, "Resolver", _FakeResolver)
    return _FakeResolver


@pytest.mark.asyncio
async def test_non_utf8_txt_before_spf_does_not_hide_spf(resolver):
    resolver.answers[HOST] = [BAD, SPF]
    result = await check_dns(HOST)
    assert result.spf_found is True
    assert result.spf_record == SPF


@pytest.mark.asyncio
async def test_non_utf8_txt_before_dmarc_does_not_hide_dmarc(resolver):
    resolver.answers[f"_dmarc.{HOST}"] = [BAD, DMARC]
    result = await check_dns(HOST)
    assert result.dmarc_found is True
    assert result.dmarc_policy == "reject"

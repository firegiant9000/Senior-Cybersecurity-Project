"""Tier-2 provider checks (crt.sh, HIBP, Shodan, OTX) against a faked HTTP client.

Pins what each check does with a missing key and with each provider status code,
and how it turns the response body into what a customer sees. No network: DNS is
a table, HTTP is an ``httpx.MockTransport``, and keys are fake.
"""

import socket

import httpx
import pytest

from app.services import domain_checks as dc

PUBLIC_V4 = "93.184.216.34"
DOMAIN = "example.com"
KEY = "test-key"

_RealAsyncClient = httpx.AsyncClient


def _addrinfo(*ips: str):
    out = []
    for ip in ips:
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        out.append((family, socket.SOCK_STREAM, 6, "", (ip, 0)))
    return out


@pytest.fixture
def resolve(monkeypatch):
    """Map hostnames to the addresses getaddrinfo returns; unknown hosts fail."""
    table: dict[str, list[str]] = {}

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host not in table:
            raise socket.gaierror("unknown host")
        return _addrinfo(*table[host])

    monkeypatch.setattr(dc.socket, "getaddrinfo", fake_getaddrinfo)
    return table


@pytest.fixture
def http(monkeypatch):
    """Route every outbound HTTP request to a handler; record the requests.

    The tier-2 checks build ``httpx.AsyncClient`` directly, so that is what is faked.
    """
    state: dict = {"requests": [], "handler": None}

    def transport_handler(request: httpx.Request) -> httpx.Response:
        state["requests"].append(request)
        return state["handler"](request)

    def factory(*args, **kwargs) -> httpx.AsyncClient:
        return _RealAsyncClient(transport=httpx.MockTransport(transport_handler))

    monkeypatch.setattr(dc.httpx, "AsyncClient", factory)
    return state


@pytest.fixture
def shodan_dns(monkeypatch):
    """Fake the resolver check_shodan uses; ``state["ip"]`` is the A record."""
    state = {"ip": PUBLIC_V4, "queries": []}

    class FakeResolver:
        timeout = None

        async def resolve(self, name, rdtype):
            state["queries"].append((name, rdtype))
            return [state["ip"]]

    import dns.asyncresolver

    monkeypatch.setattr(dns.asyncresolver, "Resolver", FakeResolver)
    return state


@pytest.fixture(autouse=True)
def _clean_shodan_cache():
    dc._shodan_cache.clear()
    yield
    dc._shodan_cache.clear()


def _respond(http, status, body=None):
    http["handler"] = lambda request: httpx.Response(status, json=body)


# --- no API key: skipped, no HTTP --------------------------------------------


@pytest.mark.parametrize("key", [None, ""])
async def test_hibp_without_a_key_is_skipped_and_makes_no_request(http, key):
    _respond(http, 200, {})

    result = await dc.check_hibp(DOMAIN, key)

    assert result.skipped is True
    assert result.error is None
    assert http["requests"] == []


@pytest.mark.parametrize("key", [None, ""])
async def test_shodan_without_a_key_is_skipped_and_makes_no_request(http, shodan_dns, key):
    _respond(http, 200, {})

    result = await dc.check_shodan(DOMAIN, key)

    assert result.skipped is True
    assert result.error is None
    assert http["requests"] == []
    assert shodan_dns["queries"] == []


@pytest.mark.parametrize("key", [None, ""])
async def test_otx_without_a_key_is_skipped_and_makes_no_request(http, key):
    _respond(http, 200, {})

    result = await dc.check_otx(DOMAIN, key)

    assert result.skipped is True
    assert result.error is None
    assert http["requests"] == []


# --- HIBP --------------------------------------------------------------------


async def test_hibp_404_means_no_breaches_and_no_error(resolve, http):
    _respond(http, 404)

    result = await dc.check_hibp(DOMAIN, KEY)

    assert result.error is None
    assert result.skipped is False
    assert result.breaches_found == 0
    assert result.breach_names == []
    assert len(http["requests"]) == 1


async def test_hibp_401_reports_an_invalid_key(resolve, http):
    _respond(http, 401)

    result = await dc.check_hibp(DOMAIN, KEY)

    assert result.error == "Invalid HIBP API key"
    assert result.breaches_found == 0


async def test_hibp_200_counts_accounts_and_lists_sorted_unique_breach_names(resolve, http):
    _respond(
        http,
        200,
        {
            "alice": ["Zeta", "Adobe"],
            "bob": ["Adobe", "LinkedIn"],
            "carol": ["Zeta"],
        },
    )

    result = await dc.check_hibp(DOMAIN, KEY)

    assert result.error is None
    assert result.breaches_found == 3
    assert result.breach_names == ["Adobe", "LinkedIn", "Zeta"]
    request = http["requests"][0]
    assert request.url.path.endswith(f"/breacheddomain/{DOMAIN}")
    assert request.headers["hibp-api-key"] == KEY


# --- OTX ---------------------------------------------------------------------


async def test_otx_400_means_domain_unknown_and_no_error(resolve, http):
    _respond(http, 400)

    result = await dc.check_otx(DOMAIN, KEY)

    assert result.error is None
    assert result.skipped is False
    assert result.pulse_count == 0
    assert result.malware_families == []


async def test_otx_filters_tags_to_short_space_free_names(resolve, http):
    ok_30 = "a" * 30
    too_long = "b" * 31
    _respond(
        http,
        200,
        {
            "reputation": 0,
            "pulse_info": {
                "count": 2,
                "pulses": [
                    {"tags": [ok_30, too_long, "has space", "Emotet", "", None]},
                    {"tags": ["Emotet", "TrickBot"]},
                ],
            },
        },
    )

    result = await dc.check_otx(DOMAIN, KEY)

    assert result.error is None
    assert result.pulse_count == 2
    assert result.reputation_score == 0
    assert result.malware_families == sorted([ok_30, "Emotet", "TrickBot"])
    assert http["requests"][0].headers["x-otx-api-key"] == KEY


async def test_otx_malware_families_are_capped_at_15_in_sorted_order(resolve, http):
    tags = [f"tag{n:02d}" for n in range(25)]
    _respond(http, 200, {"pulse_info": {"count": 1, "pulses": [{"tags": list(reversed(tags))}]}})

    result = await dc.check_otx(DOMAIN, KEY)

    assert len(result.malware_families) == 15
    assert result.malware_families == tags[:15]


# --- Shodan ------------------------------------------------------------------


async def test_shodan_sorts_ports_and_caps_services_at_20(resolve, http, shodan_dns):
    services = [
        {"port": 1000 + n, "product": f"prod{n}", "version": f"1.{n}"} for n in range(25)
    ]
    _respond(
        http,
        200,
        {
            "ports": [443, 22, 8080, 80],
            "vulns": {"CVE-2021-0002": {}, "CVE-2020-0001": {}},
            "isp": "Example ISP",
            "data": services,
        },
    )

    result = await dc.check_shodan(DOMAIN, KEY)

    assert result.error is None
    assert result.ip == PUBLIC_V4
    assert result.open_ports == [22, 80, 443, 8080]
    assert result.vulns == ["CVE-2020-0001", "CVE-2021-0002"]
    assert result.isp == "Example ISP"
    assert len(result.services) == 20
    assert result.services[0] == {"port": 1000, "product": "prod0", "version": "1.0"}
    assert result.services[-1]["port"] == 1019
    assert http["requests"][0].url.params["key"] == KEY
    assert http["requests"][0].url.path.endswith(f"/host/{PUBLIC_V4}")


async def test_shodan_services_need_a_port_and_a_product(resolve, http, shodan_dns):
    _respond(
        http,
        200,
        {
            "ports": [80],
            "data": [
                {"port": 80, "product": "nginx"},
                {"port": 81},
                {"product": "orphan"},
            ],
        },
    )

    result = await dc.check_shodan(DOMAIN, KEY)

    assert result.services == [{"port": 80, "product": "nginx"}]


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (401, "Invalid Shodan API key"),
        (402, "Shodan query credits exhausted"),
        (500, "Shodan returned 500"),
    ],
)
async def test_shodan_error_statuses_are_reported(resolve, http, shodan_dns, status, message):
    _respond(http, status)

    result = await dc.check_shodan(DOMAIN, KEY)

    assert result.error == message
    assert result.open_ports == []


async def test_shodan_404_means_ip_not_indexed_and_no_error(resolve, http, shodan_dns):
    _respond(http, 404)

    result = await dc.check_shodan(DOMAIN, KEY)

    assert result.error is None
    assert result.ip == PUBLIC_V4
    assert result.open_ports == []


async def test_shodan_second_lookup_of_the_same_ip_is_served_from_cache(resolve, http, shodan_dns):
    _respond(http, 200, {"ports": [443], "data": []})

    first = await dc.check_shodan(DOMAIN, KEY)
    second = await dc.check_shodan("other.example.org", KEY)

    assert len(http["requests"]) == 1
    assert second.open_ports == first.open_ports == [443]


# --- crt.sh ------------------------------------------------------------------


async def test_crtsh_strips_wildcards_drops_the_apex_and_dedupes(resolve, http):
    _respond(
        http,
        200,
        [
            {"name_value": "*.api.example.com\nexample.com"},
            {"name_value": "api.example.com"},
            {"name_value": "*.example.com\nwww.example.com\n  mail.example.com  "},
            {"name_value": "www.example.com"},
            {"name_value": "unrelated.org"},
            {"name_value": ""},
            {},
        ],
    )

    result = await dc.check_crtsh(DOMAIN)

    assert result.error is None
    assert result.cert_count == 7
    assert result.subdomains == ["api.example.com", "mail.example.com", "www.example.com"]
    assert "%.example.com" in str(http["requests"][0].url) or "%25.example.com" in str(
        http["requests"][0].url
    )


async def test_crtsh_non_200_is_reported_with_the_status(resolve, http):
    _respond(http, 503)

    result = await dc.check_crtsh(DOMAIN)

    assert result.error == "crt.sh returned 503"
    assert result.subdomains == []
    assert result.cert_count == 0

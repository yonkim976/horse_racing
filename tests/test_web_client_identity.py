from __future__ import annotations

import importlib
import json

import pytest
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from horse_racing.web.security import (
    BoundedRequestLimiter,
    parse_trusted_proxy_cidrs,
    resolve_client_identity,
)


def test_default_peer_identity_ignores_unverified_forwarding_headers() -> None:
    identity = resolve_client_identity(
        "198.51.100.10",
        ["203.0.113.20"],
        (),
        origin_ip_values=["2001:db8::30"],
    )

    assert identity.rate_key == "198.51.100.10"
    assert identity.diagnostics() == {
        "client_ip_source": "peer",
        "client_ip_family": 4,
        "client_ip_peer_matches": True,
        "client_ip_origin_status": "valid_untrusted",
        "client_ip_origin_matches": False,
        "client_ip_xff_status": "valid_untrusted",
        "client_ip_xff_matches": False,
    }
    for address in ("198.51.100.10", "203.0.113.20", "2001:db8::30"):
        assert address not in repr(identity)
        assert address not in json.dumps(identity.diagnostics())


def test_trusted_proxy_chain_stops_at_nearest_non_proxy() -> None:
    networks = parse_trusted_proxy_cidrs("10.0.0.0/24,2001:db8:1::/48")
    forwarded_for = ["203.0.113.10, 198.51.100.20, 2001:db8:1::2"]

    trusted = resolve_client_identity("10.0.0.9", forwarded_for, networks)
    untrusted = resolve_client_identity("10.0.1.9", forwarded_for, networks)

    assert trusted.rate_key == "198.51.100.20"
    assert trusted.source == "trusted_forwarded_for"
    assert trusted.xff_status == "valid"
    assert trusted.xff_matches is True
    assert untrusted.rate_key == "10.0.1.9"
    assert untrusted.source == "peer"
    assert untrusted.xff_status == "valid_untrusted"


@pytest.mark.parametrize(("values", "status"), [
    (["198.51.100.20", "198.51.100.20"], "duplicate"),
    (["198.51.100.20, , 10.0.0.2"], "invalid"),
    (["198.51.100.20, 2001:db8::2%eth0"], "invalid"),
    (["198.51.100.20, " + ",".join(["10.0.0.2"] * 32)], "invalid"),
    ([" " * 2048 + "198.51.100.20"], "invalid"),
    (["10.0.0.3, 10.0.0.2"], "no_client"),
])
def test_ambiguous_or_invalid_forwarded_chain_uses_peer(values, status) -> None:
    identity = resolve_client_identity("10.0.0.9", values, parse_trusted_proxy_cidrs("10.0.0.0/24"))

    assert identity.rate_key == "10.0.0.9"
    assert identity.source == "peer"
    assert identity.xff_status == status
    assert identity.xff_matches is None


@pytest.mark.parametrize(("client_ip", "proxy_address", "matches", "family"), [
    ("198.51.100.20", "::ffff:198.51.100.20", True, 4),
    ("2001:0DB8:0::20", "2001:db8::20", True, 6),
    ("2001:0DB8:0::20", "2001:db8::21", False, 6),
])
def test_authenticated_origin_precedes_proxy_and_compares_canonical_candidates(
    client_ip, proxy_address, matches, family,
) -> None:
    identity = resolve_client_identity(
        "10.0.0.9",
        [proxy_address],
        parse_trusted_proxy_cidrs("10.0.0.0/24"),
        origin_ip_values=[f"\t{client_ip} "],
        origin_authenticated=True,
    )

    assert identity.rate_key == ("198.51.100.20" if family == 4 else "2001:db8::20")
    assert identity.source == "authenticated_origin"
    assert identity.family == family
    assert identity.peer_matches is False
    assert identity.origin_status == "valid"
    assert identity.origin_matches is True
    assert identity.xff_status == "valid"
    assert identity.xff_matches is matches


@pytest.mark.parametrize(("values", "status"), [
    ([], "missing"),
    (["198.51.100.20", "198.51.100.20"], "duplicate"),
    (["198.51.100.20, 198.51.100.21"], "invalid"),
    (["198.51.100.20:443"], "invalid"),
    (["198.51.100.20\n"], "invalid"),
    (["1.001.1.1"], "invalid"),
    (["2001:db8::20%eth0"], "invalid"),
    (["[2001:db8::20]"], "invalid"),
    ([" " * 128 + "198.51.100.20"], "invalid"),
])
def test_invalid_origin_header_has_no_authenticated_identity(values, status) -> None:
    identity = resolve_client_identity(
        "10.0.0.9", ["198.51.100.20"], (),
        origin_ip_values=values, origin_authenticated=True,
    )

    assert identity.source != "authenticated_origin"
    assert identity.origin_status == status
    assert identity.origin_matches is None


def test_shared_nat_uses_one_limiter_key_across_ipv4_mapped_spelling() -> None:
    def origin_identity(address: str):
        return resolve_client_identity(
            "10.0.0.9", [], (), origin_ip_values=[address], origin_authenticated=True,
        )

    first = origin_identity("198.51.100.20")
    same_public_ip = origin_identity("::ffff:c633:6414")
    distinct_public_ip = origin_identity("198.51.100.21")
    limiter = BoundedRequestLimiter(max_clients=8, idle_ttl=120)
    limits = dict(now=1, window_seconds=60, window_limit=1, burst_seconds=10, burst_limit=1)

    assert first.rate_key == same_public_ip.rate_key
    assert limiter.allow(first.rate_key, **limits)
    assert limiter.allow(same_public_ip.rate_key, **limits) is False
    assert limiter.allow(distinct_public_ip.rate_key, **limits)


@pytest.mark.parametrize(("peer", "expected"), [(None, "unknown"), ("testclient", "testclient")])
def test_unknown_peer_preserves_legacy_rate_key(peer, expected) -> None:
    identity = resolve_client_identity(peer, ["198.51.100.20"], ())

    assert identity.rate_key == expected
    assert identity.source == "unknown"
    assert identity.family is None
    assert identity.xff_matches is None


@pytest.mark.parametrize("observe", [False, True])
def test_middleware_logs_identity_metadata_only_when_enabled(monkeypatch, capsys, observe) -> None:
    module = importlib.import_module("horse_racing.web.app")
    origin_token = "local-test-origin-token-" * 2
    monkeypatch.delenv("MAPILOG_CLIENT_IP_DIAGNOSTICS", raising=False)
    if observe:
        monkeypatch.setenv("MAPILOG_CLIENT_IP_DIAGNOSTICS", "1")
    monkeypatch.setenv("MAPILOG_ORIGIN_TOKEN", origin_token)
    monkeypatch.setenv("MAPILOG_CLIENT_IP_HEADER", "x-mapilog-client-ip")
    monkeypatch.setenv("MAPILOG_ORIGIN_HTTPS", "0")
    monkeypatch.setattr(module, "_TRUSTED_PROXY_CIDRS", ())
    monkeypatch.setattr(module, "_HUMAN_REQUESTS_PER_BURST", 1)
    monkeypatch.setattr(module.random, "random", lambda: 0.0)

    def forbidden_database():
        raise AssertionError("Identity diagnostics must run without database access")

    app = module.create_app(session_factory=forbidden_database)
    app.router.routes.clear()

    @app.get("/robots.txt")
    async def render():
        return PlainTextResponse("ok")

    headers = {
        "X-Mapilog-Origin-Token": origin_token,
        "X-Mapilog-Client-IP": "198.51.100.20",
        "X-Forwarded-For": "2001:db8::5",
    }
    with TestClient(app, client=("10.0.0.9", 50000)) as client:
        success = client.get("/robots.txt", headers=headers)
        limited = client.get("/robots.txt", headers={
            **headers, "X-Mapilog-Client-IP": "::ffff:198.51.100.20",
        })
        refused = client.get("/robots.txt", headers={
            **headers, "X-Mapilog-Client-IP": "invalid-origin-candidate",
        })

    assert (success.status_code, limited.status_code, refused.status_code) == (200, 429, 403)
    output = capsys.readouterr().out
    events = [json.loads(line) for line in output.splitlines() if line.startswith("{")]
    sample, rate_denial, origin_denial = events
    assert sample["event"] == "request_sample"
    assert rate_denial["event"] == origin_denial["event"] == "request_policy_denied"
    assert origin_denial["category"] == "origin_guard"
    assert all(not key.startswith("client_ip_") for key in origin_denial)
    for event in (sample, rate_denial):
        if observe:
            assert event["client_ip_source"] == "authenticated_origin"
            assert event["client_ip_origin_matches"] is True
            assert event["client_ip_xff_status"] == "valid_untrusted"
            assert event["client_ip_xff_matches"] is False
        else:
            assert all(not key.startswith("client_ip_") for key in event)
    for value in (
        origin_token, "198.51.100.20", "2001:db8::5", "10.0.0.9", "invalid-origin-candidate",
    ):
        assert value not in output
        assert value not in success.text + limited.text + refused.text

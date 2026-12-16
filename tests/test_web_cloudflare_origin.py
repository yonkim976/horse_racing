"""Exercise Cloudflare origin mode against the local ASGI app and real routes."""

import importlib
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from horse_racing.web.app import create_app

_TOKEN = "local-test-cloudflare-origin-token"
_PROXY_PEER = ("10.0.0.9", 50000)


@pytest.fixture(autouse=True)
def cloudflare_origin_mode(monkeypatch):
    monkeypatch.setenv("MAPILOG_REQUIRE_ORIGIN_TOKEN", "1")
    monkeypatch.setenv("MAPILOG_ORIGIN_TOKEN", _TOKEN)
    monkeypatch.setenv("MAPILOG_CLIENT_IP_HEADER", "cf-connecting-ip")
    monkeypatch.setenv("MAPILOG_ORIGIN_HTTPS", "1")


def _edge_headers(ip="198.51.100.20"):
    return {"X-Mapilog-Origin-Token": _TOKEN, "CF-Connecting-IP": ip}


def _forbidden_database():
    raise AssertionError("This route must not open a database session")


def test_rate_limit_uses_authenticated_visitor_ip_on_shared_proxy(monkeypatch):
    module = importlib.import_module("horse_racing.web.app")
    monkeypatch.setattr(module, "_HUMAN_REQUESTS_PER_BURST", 1)
    app = create_app(session_factory=_forbidden_database)

    with TestClient(app, client=_PROXY_PEER) as client:
        first = client.get("/robots.txt", headers={
            **_edge_headers(), "X-Forwarded-For": "192.0.2.1",
        })
        same_ip = client.get("/robots.txt", headers={
            **_edge_headers("::ffff:198.51.100.20"), "X-Forwarded-For": "192.0.2.2",
        })
        other_ip = client.get("/robots.txt", headers={
            **_edge_headers("2001:db8::20"), "X-Forwarded-For": "192.0.2.1",
        })
        liveness = client.get("/health", headers=_edge_headers())

    assert (first.status_code, same_ip.status_code, other_ip.status_code) == (200, 429, 200)
    assert same_ip.headers["cache-control"] == "no-store"
    assert same_ip.headers["retry-after"] == "60"
    assert liveness.status_code == 200
    assert liveness.json() == {"status": "ok"}


def test_origin_guard_still_applies_to_warm_cache_and_static_routes(monkeypatch):
    module = importlib.import_module("horse_racing.web.app")

    @contextmanager
    def fake_session():
        yield object()

    monkeypatch.setattr(module, "load_sitemap_index", lambda session: b"<sitemapindex/>")
    app = create_app(session_factory=fake_session)
    paths = ("/sitemap-index.xml", "/static/css/site-footer.css", "/health", "/health/ready")

    with TestClient(app, client=_PROXY_PEER, base_url="http://mapilog.xyz") as proxy:
        first = proxy.get(paths[0], headers=_edge_headers())
        second = proxy.get(paths[0], headers=_edge_headers("198.51.100.21"))
        assert first.status_code == second.status_code == 200
        assert first.headers["x-mapilog-cache"] == "MISS"
        assert second.headers["x-mapilog-cache"] == "HIT"
        assert first.content == second.content
        assert second.headers["cache-control"] == "public, max-age=3600"

    headers_to_reject = (
        {},
        {"CF-Connecting-IP": "198.51.100.20", "X-Forwarded-For": "198.51.100.20",
         "X-Forwarded-Proto": "https", "User-Agent": "Googlebot/2.1"},
        {**_edge_headers(), "X-Mapilog-Origin-Token": "wrong-token"},
        {"X-Mapilog-Origin-Token": _TOKEN, "X-Forwarded-For": "198.51.100.20"},
    )
    with TestClient(app, client=("192.0.2.55", 50000), base_url="http://mapilog.xyz") as direct:
        for path in paths:
            for headers in headers_to_reject:
                response = direct.get(path, headers=headers)
                assert response.status_code == 403, (path, sorted(headers))
                assert response.headers["cache-control"] == "no-store"
                assert "x-mapilog-cache" not in response.headers


def test_authenticated_search_crawlers_can_read_https_pages_and_assets():
    app = create_app(session_factory=_forbidden_database)
    with TestClient(app, client=_PROXY_PEER, base_url="http://mapilog-origin.test") as client:
        for agent in ("Googlebot/2.1", "bingbot/2.0", "Yeti/1.1"):
            headers = {**_edge_headers(), "User-Agent": agent, "X-Forwarded-Proto": "http"}
            for path in ("/robots.txt", "/sitemap.xml", "/racing-guide/3"):
                response = client.get(path, headers=headers)
                assert response.status_code == 200, (agent, path)
                assert "noindex" not in response.headers.get("x-robots-tag", "")
            assert "https://mapilog-origin.test/static/css/" in response.text
            assert response.headers["cache-control"] == "private, no-store"

        stylesheet = client.get("/static/css/site-footer.css?v=4", headers=_edge_headers())
        font_css = client.get("/static/fonts/pretendard-1.3.9/fonts.css", headers=_edge_headers())
        cached_stylesheet = client.get("/static/css/site-footer.css?v=4", headers={
            **_edge_headers(), "If-None-Match": stylesheet.headers["etag"],
        })
        redirect = client.get("http://www.mapilog.xyz/robots.txt", headers=_edge_headers(),
                              follow_redirects=False)

    assert stylesheet.status_code == font_css.status_code == 200
    assert stylesheet.headers["cache-control"] == "public, max-age=3600"
    assert font_css.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert cached_stylesheet.status_code == 304
    assert redirect.status_code == 301
    assert redirect.headers["location"] == "https://mapilog.xyz/robots.txt"


def test_authenticated_readiness_checks_database_each_time():
    statements = []

    class FakeDatabase:
        def execute(self, statement):
            statements.append(str(statement))
            if len(statements) == 2:
                raise RuntimeError("database test failure")

    @contextmanager
    def fake_session():
        yield FakeDatabase()

    app = create_app(session_factory=fake_session)
    with TestClient(app, client=_PROXY_PEER) as client:
        liveness = client.get("/health", headers=_edge_headers())
        ready = client.get("/health/ready", headers=_edge_headers())
        unavailable = client.get("/health/ready", headers=_edge_headers())

    assert statements == ["SELECT 1", "SELECT 1"]
    assert liveness.status_code == ready.status_code == 200
    assert ready.json() == {"status": "ready"}
    assert unavailable.status_code == 503
    assert unavailable.json() == {"detail": "database unavailable"}

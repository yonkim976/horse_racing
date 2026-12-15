from importlib import import_module
from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_dashboard import PHONE_HEADERS, seeded_session

from horse_racing.db.models import Horse
from horse_racing.web.app import create_app


@pytest.mark.parametrize(
    ("headers", "layout"), [({}, "desktop"), (PHONE_HEADERS, "mobile")],
)
def test_public_missing_pages_offer_section_recovery(
    tmp_path: Path, headers: dict, layout: str,
) -> None:
    with TestClient(create_app(seeded_session(tmp_path)), headers=headers) as client:
        for path, heading, recovery in (
            ("/missing/path/deeper", "페이지", "/"),
            ("/articles/BAD_SLUG", "분석글", "/articles"),
            ("/articles/unpublished-article", "분석글", "/articles"),
            ("/racing-data/unpublished-note", "마필로그 노트", "/racing-data"),
            ("/horses/9999999", "말 정보", "/horses"),
            ("/jockeys/unlisted", "기수 정보", "/jockeys"),
            ("/trainers/unlisted", "조교사 정보", "/trainers"),
            ("/owners/unlisted", "마주 정보", "/owners"),
            ("/races/99999", "경주", "/schedule"),
            ("/running-trials/99999", "주행심사", "/schedule"),
            ("/analysis?race_id=99999", "경주", "/schedule"),
            ("/racecourses/jeju/course?distance=1999", "거리 정보", "/racecourses/jeju/distances"),
        ):
            response = client.get(path)
            assert response.status_code == 404, path
            assert response.headers["cache-control"] == "no-store", path
            assert response.headers["x-robots-tag"] == "noindex", path
            soup = BeautifulSoup(response.text, "html.parser")
            assert soup.html["data-layout"] == layout, path
            assert soup.select_one('meta[name="robots"]')["content"] == "noindex,follow", path
            assert soup.select_one('link[rel="canonical"]') is None, path
            content = soup.select_one('main#mag-main section[aria-labelledby="missing-title"]')
            assert content is not None, path
            assert len(soup.find_all("h1")) == 1, path
            assert heading in content.h1.get_text(), path
            assert content.select_one("a.mapilog-missing-primary")["href"] == recovery, path


def test_out_of_range_race_ids_skip_database_queries() -> None:
    def unexpected_db():
        raise AssertionError("An out-of-range ID must not reach the database")

    with TestClient(create_app(unexpected_db)) as client:
        paths = (
            "/races/2147483648",
            "/races/2147483648?layout=mobile",
            "/running-trials/2147483648",
            "/analysis?race_id=2147483648",
        )
        for path in paths:
            response = client.get(path)
            assert response.status_code == 404, path
            assert response.headers["content-type"].startswith("text/html"), path


def test_large_entity_key_uses_only_official_id_lookup(tmp_path: Path, monkeypatch) -> None:
    def unexpected_legacy_lookup(*args, **kwargs):
        raise AssertionError("The numeric key does not fit in a legacy database ID")

    app_module = import_module("horse_racing.web.app")
    monkeypatch.setattr(app_module, "load_entity_official_id", unexpected_legacy_lookup)
    sessions = seeded_session(tmp_path)
    with sessions.begin() as session:
        session.add(Horse(kra_horse_id="9999999999", name_ko="공식마번호검증"))
    with TestClient(create_app(sessions)) as client:
        official = client.get("/horses/9999999999")
        missing = client.get("/horses/9999999998")
        malformed = client.get("/horses/invalid%00slug")

    assert official.status_code == 200
    assert "공식마번호검증" in official.text
    assert missing.status_code == 404
    assert malformed.status_code == 404


def test_non_public_and_validation_errors_keep_their_response_format(tmp_path: Path) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        for path in (
            "/api/articles/BAD_SLUG/runners", "/api/nonexistent", "/admin/nonexistent",
            "/static/nonexistent.css", "/api/analysis/export.csv?race_id=99999",
        ):
            missing = client.get(path)
            assert missing.status_code == 404, path
            assert "detail" in missing.json(), path
        for path in (
            "/races/bad-id", "/running-trials/9223372036854775808",
            "/horses/9223372036854775808", "/analysis?race_id=0",
        ):
            invalid = client.get(path)
            assert invalid.status_code == 422, path
            assert invalid.headers["content-type"].startswith("text/plain"), path


def test_real_server_failure_keeps_error_status() -> None:
    def failed_db():
        raise RuntimeError("Database unavailable")

    with TestClient(create_app(failed_db), raise_server_exceptions=False) as client:
        response = client.get("/horses/003001")

    assert response.status_code == 500

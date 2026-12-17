from shutil import copyfile

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from horse_racing.config import get_settings
from horse_racing.web import analysis_archive
from scripts import member_beta_preview as preview

SLUG = "2026-12-18-busan-8r"
ARTICLE = f"/articles/{SLUG}"


def test_default_preview_links_the_race_to_its_beta_article(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("HORSE_RACING_LOG_LEVEL=ignored\n", encoding="utf-8")
    monkeypatch.setenv("HORSE_RACING_LOG_LEVEL", "also_ignored")
    monkeypatch.setattr(analysis_archive, "DEFAULT_ARCHIVE_DB", object())
    read_json = preview.read_json

    def public_fixture_only(path):
        assert path.name != "member.json"
        return read_json(path)

    monkeypatch.setattr(preview, "read_json", public_fixture_only)
    with preview.preview_app() as app, TestClient(app, base_url=preview.ORIGIN) as client:
        assert get_settings().database_url == "sqlite:///:memory:"
        assert get_settings().log_level == "INFO"

        response = client.get("/analysis?race_id=1")
        assert response.status_code == 200
        assert response.headers["x-robots-tag"] == "noindex, nofollow"
        page = BeautifulSoup(response.content, "html.parser")
        desktop_link = page.select_one(f'a[href="{ARTICLE}"]')
        assert desktop_link is not None
        assert desktop_link.get_text(strip=True) == "분석글"
        panel = page.select_one("[data-analysis-prediction]")
        assert len(panel.select("[data-ap-entry]")) == 11
        assert panel.select_one("[data-ap-available]") is None

        response = client.get("/analysis?race_id=1&layout=mobile")
        assert response.status_code == 200
        page = BeautifulSoup(response.content, "html.parser")
        mobile_link = page.select_one(f'a[href="{ARTICLE}"]')
        assert mobile_link is not None
        assert "분석글" in mobile_link.get_text(strip=True)

        response = client.get(desktop_link["href"])
        assert response.status_code == 200
        page = BeautifulSoup(response.content, "html.parser")
        assert page.select_one(f'[data-beta-article="{SLUG}"]') is not None
        assert client.get("/analysis?race_id=2").status_code == 404
        assert client.get("/analysis?race_id=1", headers={"Host": "testserver"}).status_code == 400


def test_custom_preview_does_not_seed_the_example_race(tmp_path):
    copyfile(preview.EXAMPLE_DIR / "public.json", tmp_path / "public.json")
    with preview.preview_app(tmp_path) as app, TestClient(app, base_url=preview.ORIGIN) as client:
        assert client.get("/analysis?race_id=1").status_code == 404
        assert client.get(ARTICLE).status_code == 200

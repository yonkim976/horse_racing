from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_dashboard import PHONE_HEADERS, seeded_session

from horse_racing.web.app import create_app


@pytest.mark.parametrize("headers", [{}, PHONE_HEADERS], ids=["desktop", "mobile"])
def test_note_uses_shared_shell_and_links_to_source_records(tmp_path: Path, headers: dict) -> None:
    with TestClient(create_app(seeded_session(tmp_path)), headers=headers) as client:
        index_response = client.get("/racing-data")
        assert index_response.status_code == 200
        index = BeautifulSoup(index_response.text, "html.parser")
        story_link = index.select_one(".racing-data-card h2 a")
        assert story_link and story_link["href"] == "/racing-data/seoul-1200m-section-times"
        detail_response = client.get(story_link["href"])

    assert detail_response.status_code == 200
    detail = BeautifulSoup(detail_response.text, "html.parser")
    for page in (index, detail):
        assert page.select_one("body.mapilog-page header.mag-header")
        assert page.select_one("main#mag-main h1")

    chart = detail.select_one(".racing-data-chart")
    assert chart and chart.select_one("figcaption")
    assert [value.get_text(strip=True) for value in chart.select("li strong")] == [
        "0.30초",
        "0.94초",
        "1.69초",
        "0.87초",
    ]
    assert detail.select_one('.racing-data-next a[href="/racecourses/seoul/distances/1200"]')
    assert detail.select_one('.racing-data-next a[href="/racing-data"]')
    assert detail.select_one('.racing-data-sources a[href*="data.go.kr"]')

from pathlib import Path

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_dashboard import PHONE_HEADERS, seeded_session

from horse_racing.web.app import create_app


@pytest.mark.parametrize("headers", [{}, PHONE_HEADERS], ids=["desktop", "mobile"])
def test_weekday_schedule_preserves_venue_across_date_navigation(
    tmp_path: Path, headers: dict[str, str],
) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        response = client.get("/schedule?date=2026-08-13&meet=2", headers=headers)
        assert response.status_code == 200
        schedule = BeautifulSoup(response.text, "html.parser")

        selected = schedule.select_one('.schedule-week [aria-current="date"]')
        assert selected["aria-label"] == "8월 13일 목요일, 주행심사"
        assert schedule.select_one("[data-calendar-value]")["value"] == "2026-08-13"
        assert schedule.select_one("[data-calendar-open]")
        assert schedule.select_one("[data-calendar-modal]")
        assert schedule.select_one('.schedule-guide a[href="/racing-guide/3"]')
        assert schedule.select_one('.schedule-guide-video[target="_blank"][rel~="noopener"]')

        monday = schedule.select_one('.schedule-week [aria-label="8월 10일 월요일"]')
        assert monday["href"] == "/schedule?date=2026-08-10&meet=2"
        response = client.get(monday["href"], headers=headers)
        assert response.status_code == 200
        empty_day = BeautifulSoup(response.text, "html.parser")
        selected = empty_day.select_one('.schedule-week [aria-current="date"]')
        assert selected["aria-label"] == "8월 10일 월요일"
        next_event = empty_day.select_one(".schedule-empty-actions a")
        assert next_event["href"] == "/schedule?date=2026-08-13&meet=2"

        next_event = schedule.select_one('.schedule-date-nav a[aria-label="다음 일"]')
        assert next_event["href"] == "/schedule?date=2026-08-21&meet=2"
        response = client.get(next_event["href"], headers=headers)
        assert response.status_code == 200
        race_day = BeautifulSoup(response.text, "html.parser")
        selected = race_day.select_one('.schedule-week [aria-current="date"]')
        assert selected["aria-label"] == "8월 21일 금요일, 경주"
        assert "바람의별" in race_day.get_text()
        assert not race_day.select_one(".schedule-guide")

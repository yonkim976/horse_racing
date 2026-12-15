from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_dashboard import PHONE_HEADERS, seeded_session

from horse_racing.db.models import Race, Racecourse
from horse_racing.web.app import create_app


@pytest.mark.parametrize("headers", [{}, PHONE_HEADERS], ids=["desktop", "mobile"])
def test_schedule_drops_venue_when_the_destination_has_only_other_venues(
    tmp_path: Path,
    headers: dict[str, str],
) -> None:
    factory = seeded_session(tmp_path)
    with factory() as session:
        seoul = Racecourse(kra_meet_code=1, code="SEOUL", name_ko="서울")
        session.add(
            Race(
                racecourse=seoul,
                race_date_local=date(2026, 8, 23),
                race_number=1,
                distance_m=1200,
                status="completed",
            )
        )
        session.commit()

    with TestClient(create_app(factory)) as client:
        sunday = BeautifulSoup(
            client.get("/schedule?date=2026-08-23&meet=1", headers=headers).text, "html.parser"
        )
        friday = sunday.select_one('.schedule-week [aria-label="8월 21일 금요일, 경주"]')
        assert friday["href"] == "/schedule?date=2026-08-21"
        assert (
            sunday.select_one('.schedule-date-nav [aria-label="이전 일"]')["href"] == friday["href"]
        )

        response = client.get("/schedule?date=2026-08-21&meet=1", headers=headers)
        assert response.status_code == 200
        schedule = BeautifulSoup(response.text, "html.parser")
        assert (
            schedule.select_one('.schedule-venue-filter [aria-current="page"]').get_text(strip=True)
            == "제주"
        )
        assert schedule.select_one('a[href^="/races/1?"]')
        assert "바람의별" in schedule.get_text()


@pytest.mark.parametrize("headers", [{}, PHONE_HEADERS], ids=["desktop", "mobile"])
def test_invalid_race_keeps_date_and_lists_available_records(
    tmp_path: Path,
    headers: dict[str, str],
) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        response = client.get("/schedule?date=2026-08-21&meet=2&race_id=9999", headers=headers)
        schedule = BeautifulSoup(response.text, "html.parser")
        assert response.status_code == 200
        assert (
            "해당 경주를 찾을 수 없습니다"
            in schedule.select_one(".schedule-selection-notice").get_text()
        )
        assert schedule.select_one("[data-calendar-value]")["value"] == "2026-08-21"
        assert schedule.select_one("#round-1")
        assert not schedule.select_one(
            "[data-dashboard-detail]:not([hidden]), .mobile-round-jump [aria-current]"
        )


@pytest.mark.parametrize("headers", [{}, PHONE_HEADERS], ids=["desktop", "mobile"])
def test_trial_selection_has_a_stable_target_and_keeps_the_list_scope(
    tmp_path: Path,
    headers: dict[str, str],
) -> None:
    with TestClient(create_app(seeded_session(tmp_path))) as client:
        response = client.get("/schedule?date=2026-08-13&trial_id=1", headers=headers)
        schedule = BeautifulSoup(response.text, "html.parser")
        trial = schedule.select_one('#trial-1 a[aria-current="true"]')
        assert urlsplit(trial["href"]).path == "/running-trials/1"
        assert parse_qs(urlsplit(trial["href"]).query) == {"from_meet": ["all"]}

        venue_response = client.get("/schedule?date=2026-08-13&meet=2&trial_id=1", headers=headers)
        venue_schedule = BeautifulSoup(venue_response.text, "html.parser")
        assert (
            venue_schedule.select_one('#trial-1 a[aria-current="true"]')["href"]
            == "/running-trials/1"
        )

"""Historical numbers are visible without replacing live forecasts or their metrics."""
from datetime import date
from pathlib import Path
import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from horse_racing.db.models import ModelPrediction, PredictionRun, Race, RaceEntry
from horse_racing.web.app import create_app
from horse_racing.web.insights import latest_win_probabilities, load_forecast_page
from horse_racing.web.predictions import load_prediction_ledger
from test_dashboard import seeded_session


def append_race(session):
    original = session.get(Race, 1)
    last_number = session.scalar(select(func.max(Race.race_number)).where(
        Race.racecourse_id == original.racecourse_id,
        Race.race_date_local == original.race_date_local,
    ))
    race = Race(racecourse_id=original.racecourse_id,
                race_date_local=original.race_date_local, race_number=last_number + 1,
                distance_m=900, grade="제6등급", status="completed",
                scheduled_at_ms=original.scheduled_at_ms + 3_600_000)
    session.add(race)
    session.flush()
    entry = RaceEntry(race=race, horse_id=1, horse_number=1,
                      jockey_id=1, trainer_id=1, owner_id=1, carried_weight_kg=55)
    session.add(entry)
    session.flush()
    return race, entry


def append_historical(session, race_id, entry_id, probability=1.0):
    live = session.get(PredictionRun, 1)
    run = PredictionRun(
        public_id="historical-visibility-test",
        experiment_run_id="historical-visibility-test",
        model_type=live.model_type, dataset_version="historical-display-fixture",
        as_of_policy="historical_T2_result_free_replay",
        race_date_local=date(2026, 8, 21),
        feature_cutoff_at_ms=live.feature_cutoff_at_ms,
        published_at_ms=live.published_at_ms + 86_400_000,
        publication_mode="historical", model_artifact_sha256="d" * 64,
        feature_hash="e" * 64, predictions_sha256="f" * 64,
    )
    session.add(run)
    session.flush()
    session.add(ModelPrediction(
        prediction_run_id=run.id, race_id=race_id, race_entry_id=entry_id,
        horse_number=1, prob_win=probability, prob_top2=probability,
        prob_top3=probability,
    ))
    session.commit()


@pytest.mark.parametrize("mobile", [False, True])
def test_historical_only_numbers_are_visible_and_marked(tmp_path: Path, mobile: bool):
    factory = seeded_session(tmp_path)
    with factory() as session:
        race, entry = append_race(session)
        race_id = race.id
        append_historical(session, race.id, entry.id)
        page = load_forecast_page(session, race_id=race_id)
        assert page.model["publication_mode"] == "historical"
        assert page.runners[0].prob_win == "100.0%"
        assert page.runners[0].prob_top3 == "100.0%"
        ledger = load_prediction_ledger(session)
        assert ledger.live_publications == 1
        assert ledger.historical_publications == 1
        assert ledger.aggregate_scored_races == 1
    headers = {"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"} if mobile else {}
    with TestClient(create_app(factory)) as client:
        response = client.get(f"/analysis?race_id={race_id}&tab=forecast", headers=headers)
    assert response.status_code == 200
    soup = BeautifulSoup(response.text, "html.parser")
    notice = soup.select_one('[data-prediction-mode="historical"]')
    assert notice and "사후 예측" in notice.get_text()
    assert "사전 공개 실적에서 제외" in notice.get_text()
    if not mobile:
        assert [p.get_text(strip=True) for p in soup.select(".prob-cell")][:2] == ["100.0%", "100.0%"]


def test_live_forecast_wins_over_newer_historical_run(tmp_path: Path):
    factory = seeded_session(tmp_path)
    with factory() as session:
        append_historical(session, 1, 1, probability=0.75)
        page = load_forecast_page(session, race_id=1)
        assert page.model["publication_mode"] == "live"
        assert page.runners[0].prob_top3 == "100.0%"
        assert latest_win_probabilities(session, [1]) == {1: 1.0}
        ledger = load_prediction_ledger(session)
        assert ledger.live_publications == ledger.historical_publications == 1
    with TestClient(create_app(factory)) as client:
        response = client.get("/analysis?race_id=1&tab=forecast")
    assert response.status_code == 200
    assert 'data-prediction-mode="historical"' not in response.text


def test_race_without_any_run_keeps_empty_probability_cells(tmp_path: Path):
    factory = seeded_session(tmp_path)
    with factory() as session:
        race, entry = append_race(session)
        session.commit()
        page = load_forecast_page(session, race_id=race.id)
        assert page.model is None
        assert page.runners[0].prob_win == page.runners[0].prob_top3 == "—"

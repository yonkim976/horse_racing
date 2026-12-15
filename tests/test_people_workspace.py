
import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from test_owner_directory import add_catalog

from horse_racing.db.base import Base
from horse_racing.db.engine import create_engine_for_url
from horse_racing.db.models import Jockey, Owner, Trainer
from horse_racing.web.app import create_app


@pytest.fixture
def client(tmp_path):
    engine = create_engine_for_url(f"sqlite:///{tmp_path / 'people.sqlite3'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory.begin() as session:
        owners = [
            Owner(kra_owner_id="050001", name_ko="공동마주"),
            Owner(kra_owner_id="050002", name_ko="공동마주"),
        ]
        session.add_all([
            Jockey(kra_jockey_id="080001", name_ko="기수"),
            Trainer(kra_trainer_id="070001", name_ko="조교사"),
            Owner(kra_owner_id="text:owner:888999", name_ko="기록마주"),
            *owners,
        ])
        session.flush()
        add_catalog(session, owners, [(0, 1, 15, 2), (0, 3, 5, 1), (1, 2, 3, None)], 1)
        add_catalog(session, owners, [(0, 1, 99, 99)], 2, "partial")
    with TestClient(create_app(factory)) as browser:
        yield browser
    engine.dispose()


def _page(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert "User-Agent" in response.headers["vary"]
    return BeautifulSoup(response.text, "html.parser")


@pytest.mark.parametrize(("kind", "number", "extra"), [
    ("jockeys", "080001", "partners"),
    ("trainers", "070001", "managed"),
    ("owners", "050001", "horses"),
])
def test_directory_layout_search_and_detail_tabs(client, kind, number, extra):
    listing = _page(client, f"/{kind}?layout=mobile")
    assert listing.html["data-layout"] == "mobile"
    assert listing.select_one("form[role=search]")["action"] == "/" + kind
    assert listing.select_one("#saved")["data-directory"] == kind
    assert listing.select_one('link[href*="directory-responsive.css"]')
    assert listing.select_one(".visits [data-clear-visits]")
    url = f"/{kind}/{number}"
    profile = _page(client, url)
    assert profile.html["data-layout"] == "mobile"
    assert profile.select_one(".dossier .save")["data-id"] == number
    assert profile.select_one("#person-profile .facts")
    assert len(profile.select(".metrics dd")) == 5
    tabs = profile.select("#directory-tabs.tabs a")
    assert len(tabs) == 4
    for link, key in zip(tabs, ("profile", "records", "performance", extra), strict=True):
        assert link["href"].startswith(f"{url}?tab={key}")
        doc = _page(client, link["href"])
        assert doc.select_one(".tabs [aria-current=page]").text == link.text
        assert doc.select_one("#saved")["data-directory"] == kind
    assert _page(client, url + "?layout=desktop").html["data-layout"] == "desktop"


def test_owner_catalog_and_same_names_keep_separate_links(client):
    search = _page(client, "/owners?q=공동마주")
    assert search.select_one('.people-results[role="region"][aria-label]')
    assert {a["href"] for a in search.select(".person a")} == {"/owners/050001", "/owners/050002"}
    assert "서울 2두 · 부산 1두" in search.select_one(".regional-ownership").text
    first = _page(client, "/owners/050001")
    assert "현재 소유 3두" in first.select_one(".dossier").text
    assert "소유두수 미확인" in _page(client, "/owners/050002").select_one(".dossier").text
    assert _page(client, "/owners?q=%25").select_one(".blank")


def test_text_reference_is_not_presented_as_an_official_number(client):
    listing = _page(client, "/owners?q=기록마주")
    link = listing.select_one(".person a")
    assert link and "공식 번호 미확인" in listing.select_one(".person").text
    facts = _page(client, link["href"]).select_one("#person-profile").text
    assert "공식 번호 미확인" in facts and "text:owner:" not in facts
    assert _page(client, "/owners?q=888999").select_one(".blank")

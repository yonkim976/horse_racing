import json
from pathlib import Path

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient
from test_dashboard import seeded_session

from horse_racing import content_cli
from horse_racing.web.app import create_app
from horse_racing.web.editorial_reader import EditorialReader

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "editorial"
ORIGIN = "https://mapilog.xyz"
PHONE = {"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"}


def test_home_indexes_details_and_sitemap_follow_the_published_revision(tmp_path, monkeypatch):
    factory = seeded_session(tmp_path)
    db = tmp_path / "copy.sqlite3"
    monkeypatch.setenv("MAPILOG_EDITORIAL_SQLITE_PATH", str(db))
    documents = {}
    sections = {"guide": "racing-guide", "story": "stories", "note": "racing-data"}

    def run(*args):
        assert content_cli.main(["--sqlite", str(db), *args]) == 0

    for kind in sections:
        doc = json.loads((EXAMPLES / f"{kind}.json").read_text())
        if kind == "story":
            doc["horse"]["horse_id"] = "003001"
        if kind == "guide":
            doc["slug"] = "6"
        file = tmp_path / f"{kind}.json"
        file.write_text(json.dumps(doc))
        run("draft", str(file), "--expected-version", "0")
        documents[kind] = doc

    with TestClient(create_app(factory), base_url=ORIGIN) as c:
        for kind, doc in documents.items():
            assert c.get(f"/{sections[kind]}/{doc['slug']}").status_code == 404
            assert doc["title"] not in c.get("/" + sections[kind]).text
            location = f"{ORIGIN}/{sections[kind]}/{doc['slug']}</loc>"
            assert location not in c.get("/sitemap.xml").text
            run(
                "publish",
                kind,
                doc["slug"],
                "--revision",
                "1",
                "--expected-version",
                "1",
                "--confirm",
                kind + "/" + doc["slug"],
            )
            file = tmp_path / f"{kind}.json"
            file.write_text(json.dumps(dict(doc, title="비공개 다음 원고")))
            run("draft", str(file), "--expected-version", "2")

    with TestClient(create_app(factory), base_url=ORIGIN) as c:
        sitemap = c.get("/sitemap.xml")
        assert sitemap.status_code == 200
        for headers in ({}, PHONE):
            home = c.get("/", headers=headers)
            assert home.status_code == 200
            assert "비공개 다음 원고" not in home.text
            assert "/guide-6.jpg" not in home.text and "sample-horse-story.jpg" not in home.text
            for kind, doc in documents.items():
                index = "/" + sections[kind]
                path = index + "/" + doc["slug"]
                assert sitemap.text.count(ORIGIN + path + "</loc>") == 1
                assert doc["title"] in home.text and path in home.text
                listing = c.get(index, headers=headers)
                assert path in listing.text and doc["title"] in listing.text
                assert "비공개 다음 원고" not in listing.text
                page = c.get(path, headers=headers)
                assert page.status_code == 200
                assert "비공개 다음 원고" not in page.text
                soup = BeautifulSoup(page.text, "html.parser")
                assert soup.select_one("body.mapilog-page main#mag-main")
                assert soup.h1.get_text(strip=True) == doc["title"]
                assert soup.select_one("link[rel=canonical]")["href"] == ORIGIN + path
                assert soup.select_one("meta[property='og:type']")["content"] == "article"
                assert not soup.select("iframe, img[src^='https://example.invalid']")
                assert not soup.select('a[href*="None"]')
                if kind == "story":
                    assert soup.select_one(
                        'a[href="https://youtu.be/SAMPLE00000?t=36"][target="_blank"]'
                    )
                    assert soup.select_one('a[href="/horses/003001"]')
                if kind == "guide":
                    assert soup.select_one("table thead th")
                    assert soup.select_one('a[href="/races/2147483647"]')
        assert documents["story"]["title"] in c.get("/horses/003001").text
        assert documents["note"]["title"] in c.get("/articles").text
        assert "/racing-guide/6" in c.get("/racing-guide/5").text
        assert c.get("/stories/gangpungma").status_code == 200

    for kind, doc in documents.items():
        run(
            "unpublish",
            kind,
            doc["slug"],
            "--expected-version",
            "3",
            "--confirm",
            kind + "/" + doc["slug"],
        )
    with TestClient(create_app(factory), base_url=ORIGIN) as c:
        for kind, doc in documents.items():
            assert c.get(f"/{sections[kind]}/{doc['slug']}").status_code == 404
            assert doc["title"] not in c.get("/").text


def test_published_override_returns_to_bundled_guide_without_restart(tmp_path):
    from sqlalchemy.orm import sessionmaker

    from horse_racing import content_store as store
    from horse_racing.db.engine import create_engine_for_url

    engine = create_engine_for_url(f"sqlite:///{tmp_path / 'reader.db'}")
    store.metadata.create_all(engine)
    factory = sessionmaker(engine)
    reader = EditorialReader(factory, ttl_seconds=0)
    document = json.loads((EXAMPLES / "guide.json").read_text())
    document["slug"] = "3"
    with TestClient(create_app(factory, editorial_reader=reader), base_url=ORIGIN) as c:
        path = "/racing-guide/3"
        original = BeautifulSoup(c.get(path).text, "html.parser").h1.get_text(strip=True)
        with factory.begin() as session:
            store.save_draft(session, document, expected_version=0)
        assert original in c.get(path).text
        with factory.begin() as session:
            store.publish(session, "guide", "3", revision=1, expected_version=1)
        assert document["title"] in c.get(path).text
        assert c.get("/sitemap.xml").text.count(ORIGIN + path + "</loc>") == 1
        with factory.begin() as session:
            store.unpublish(session, "guide", "3", expected_version=2)
        assert original in c.get(path).text
    engine.dispose()

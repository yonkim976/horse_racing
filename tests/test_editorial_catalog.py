from horse_racing.web.editorial_catalog import build_editorial_catalog
from horse_racing.web.editorial_reader import PublishedItem
from horse_racing.web.home_media import RACING_GUIDES
from horse_racing.web.horse_stories import HORSE_STORIES
from horse_racing.web.racing_data import load_data_stories

NOTE_SLUG = "seoul-1200m-section-times"


def _published(
    kind: str,
    slug: str,
    *,
    revision: int = 1,
    day: str = "2026-12-16",
    video_id: str | None = None,
    horse_name: str | None = None,
    horse_id: str | None = None,
) -> PublishedItem:
    return PublishedItem(
        kind=kind,
        slug=slug,
        revision=revision,
        title=f"{slug} 개정 {revision}",
        summary=f"{slug} 공개 요약",
        published_date=day,
        video_id=video_id,
        horse_name=horse_name,
        horse_id=horse_id,
    )


def test_static_catalog_preserves_order_links_and_card_content():
    data_stories = load_data_stories()
    catalog = build_editorial_catalog((), data_stories=data_stories)

    assert [card.number for card in catalog.guides] == [guide.number for guide in RACING_GUIDES]
    assert [card.teaser for card in catalog.guides] == [guide.teaser for guide in RACING_GUIDES]
    assert catalog.guides[0].href == "/racing-guide/1"
    assert catalog.guides[2].cover_path == "/static/images/home/guide-3.jpg"
    assert [card.href for card in catalog.stories] == [story.href for story in HORSE_STORIES]
    story = catalog.stories[0]
    assert (story.horse_name, story.horse_id) == ("강풍마", "0045769")
    assert story.video_url == HORSE_STORIES[0].video_url
    assert story.cover_path == "/static/images/stories/gangpungma.jpg"

    assert catalog.featured_data_story == (NOTE_SLUG, catalog.notes[0])
    note = catalog.data_stories[NOTE_SLUG]
    assert note.href == f"/racing-data/{NOTE_SLUG}"
    assert note.description == data_stories[NOTE_SLUG]["description"]
    assert note.date == data_stories[NOTE_SLUG]["date"]
    assert note.chart == data_stories[NOTE_SLUG]["chart"]
    assert catalog.published == ()


def test_published_catalog_replaces_duplicate_routes_and_keeps_new_cards_available_on_home():
    catalog = build_editorial_catalog(
        (
            _published("guide", "10"),
            _published("guide", "3", revision=2, day="2026-12-18"),
            _published("guide", "3", revision=1),
            _published(
                "story",
                "gangpungma",
                video_id="abcdefghijk",
                day="2026-12-17",
                horse_name="공개 마필",
                horse_id="0050001",
            ),
            _published("note", "gangpungma"),
            _published("note", NOTE_SLUG, day="2026-12-19"),
        ),
        data_stories=load_data_stories(),
    )

    assert [card.number for card in catalog.guides] == [1, 2, 3, 4, 5, 10]
    guide = catalog.guides[2]
    assert guide.title == "3 개정 2"
    assert guide.summary == guide.teaser == guide.text == "3 공개 요약"
    assert guide.video_url is None
    assert len(catalog.stories) == 1
    story = catalog.stories[0]
    assert (story.horse_name, story.horse_id) == ("공개 마필", "0050001")
    assert story.video_url == "https://youtu.be/abcdefghijk"
    assert story.cover_path is None
    assert story.duration is None

    assert [card.slug for card in catalog.notes] == [NOTE_SLUG, "gangpungma"]
    note = catalog.notes[0]
    assert note.title == f"{NOTE_SLUG} 개정 1"
    assert note.stat is None
    assert note.chart is None
    assert catalog.featured_data_story == (NOTE_SLUG, note)
    assert [card.href for card in catalog.published] == [
        note.href,
        guide.href,
        story.href,
        "/racing-guide/10",
        "/racing-data/gangpungma",
    ]
    for new_item in (catalog.guides[-1], catalog.notes[-1]):
        assert new_item.cover_path is None
        assert new_item.horse_name is None
        assert new_item.horse_id is None

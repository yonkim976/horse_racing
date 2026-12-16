"""Cards shared by the home page and the public editorial indexes."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from horse_racing.web.home_media import RACING_GUIDES
from horse_racing.web.horse_stories import HORSE_STORIES

if TYPE_CHECKING:
    from horse_racing.web.editorial_reader import PublishedItem

_SECTIONS = {
    "guide": ("/racing-guide", "경마 길라잡이"),
    "story": ("/stories", "마필 이야기"),
    "note": ("/racing-data", "마필로그 노트"),
}
_GUIDE_COVERS = {number: f"/static/images/home/guide-{number}.jpg" for number in (3, 4, 5)}
_STORY_COVERS = {"gangpungma": "/static/images/stories/gangpungma.jpg"}


@dataclass(frozen=True)
class EditorialCard:
    kind: str
    slug: str
    title: str
    summary: str
    published_date: str | None = None
    video_id: str | None = None
    horse_id: str | None = None
    horse_name: str | None = None
    cover_path: str | None = None
    revision: int | None = None
    layout: str | None = None
    number: int | None = None
    chapter: str | None = None
    topic: str | None = None
    text: str | None = None
    episode: int | None = None
    duration: str | None = None
    stat: dict | None = None
    chart: dict | None = None

    @property
    def href(self) -> str:
        return f"{_SECTIONS[self.kind][0]}/{self.slug}"

    @property
    def label(self) -> str:
        return _SECTIONS[self.kind][1]

    @property
    def video_url(self) -> str | None:
        return f"https://youtu.be/{self.video_id}" if self.video_id else None

    @property
    def teaser(self) -> str:
        return self.summary

    @property
    def description(self) -> str:
        return self.summary

    @property
    def date(self) -> str | None:
        return self.published_date


@dataclass(frozen=True)
class EditorialCatalog:
    guides: tuple[EditorialCard, ...]
    stories: tuple[EditorialCard, ...]
    notes: tuple[EditorialCard, ...]
    published: tuple[EditorialCard, ...]

    @property
    def data_stories(self) -> dict[str, EditorialCard]:
        return {item.slug: item for item in self.notes}

    @property
    def featured_data_story(self) -> tuple[str, EditorialCard] | None:
        return (self.notes[0].slug, self.notes[0]) if self.notes else None


def _static_cards(data_stories: Mapping[str, dict]) -> Iterable[EditorialCard]:
    for guide in RACING_GUIDES:
        yield EditorialCard(
            kind="guide",
            slug=str(guide.number),
            title=guide.title,
            summary=guide.teaser,
            video_id=guide.video_id,
            cover_path=_GUIDE_COVERS.get(guide.number),
            number=guide.number,
            chapter=guide.chapter,
            topic=guide.topic,
            text=guide.text,
        )
    for story in HORSE_STORIES:
        yield EditorialCard(
            kind="story",
            slug=story.slug,
            title=story.title,
            summary=story.summary,
            video_id=story.video_id,
            horse_id=story.horse_id,
            horse_name=story.name,
            cover_path=_STORY_COVERS.get(story.slug),
            episode=story.episode,
            duration=story.duration,
        )
    for slug, note in data_stories.items():
        yield EditorialCard(
            kind="note",
            slug=slug,
            title=note["title"],
            summary=note["description"],
            published_date=note["date"],
            cover_path="/static/images/home/hero.webp",
            topic=note["topic"],
            stat=note.get("stat"),
            chart=note.get("chart"),
        )


def _published_card(item: PublishedItem, existing: EditorialCard | None) -> EditorialCard:
    number = int(item.slug) if item.kind == "guide" else None
    same_horse = existing is not None and bool(item.horse_id) and item.horse_id == existing.horse_id
    same_video = existing is not None and bool(item.video_id) and item.video_id == existing.video_id
    fields = item.presentation or {}
    return EditorialCard(
        layout=item.layout,
        kind=item.kind,
        slug=item.slug,
        title=item.title,
        summary=item.summary,
        published_date=item.published_date,
        video_id=item.video_id,
        horse_id=item.horse_id,
        horse_name=item.horse_name,
        cover_path=(
            existing.cover_path if existing and (item.kind == "guide" or same_horse) else None
        ),
        revision=item.revision,
        number=number,
        chapter=fields.get("chapter", existing.chapter if existing else _SECTIONS["guide"][1])
        if number else None,
        topic=fields.get("topic"),
        stat=fields.get("stat"),
        chart=fields.get("chart"),
        text=fields.get("text", item.summary) if number else None,
        episode=fields.get("episode", existing.episode if existing and same_horse else None),
        duration=fields.get("duration", existing.duration if existing and same_video else None),
    )


def _newest_first(cards: Iterable[EditorialCard]) -> tuple[EditorialCard, ...]:
    return tuple(sorted(
        cards, key=lambda card: (card.published_date or "", card.revision is not None),
        reverse=True,
    ))


def build_editorial_catalog(
    published_items: Iterable[PublishedItem],
    *,
    data_stories: Mapping[str, dict],
) -> EditorialCatalog:
    """Merge cards by kind and slug, with public revisions taking priority."""
    static = {(card.kind, card.slug): card for card in _static_cards(data_stories)}
    published: dict[tuple[str, str], PublishedItem] = {}
    for item in published_items:
        if item.kind not in _SECTIONS:
            continue
        key = (item.kind, item.slug)
        current = published.get(key)
        if current is None or item.revision > current.revision:
            published[key] = item

    revisions = {key: _published_card(item, static.get(key)) for key, item in published.items()}
    merged = {**static, **revisions}
    return EditorialCatalog(
        guides=tuple(
            sorted(
                (card for card in merged.values() if card.kind == "guide"),
                key=lambda card: int(card.slug),
            )
        ),
        stories=_newest_first(card for card in merged.values() if card.kind == "story"),
        notes=_newest_first(card for card in merged.values() if card.kind == "note"),
        published=_newest_first(revisions.values()),
    )

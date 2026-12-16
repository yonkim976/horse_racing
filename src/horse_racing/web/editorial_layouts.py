"""Adapters for the existing illustrated pages, shared by the site and local preview."""

from horse_racing.web.home_media import Guide
from horse_racing.web.horse_stories import HorseStory
from horse_racing.web.seo import PUBLIC_SITE_ORIGIN, EditorialPage

# Keep the template selection in code. Documents only supply typed content.
LAYOUT_TEMPLATES = {
    "lesson": "racing_guide/lesson.html",
    "documentary": "stories/detail.html",
    "section-chart": "racing_data/detail.html",
}


def _duration(video: dict) -> str:
    minutes, seconds = divmod(video["duration_seconds"], 60)
    return f"{minutes}분 {seconds}초"


def card_fields(doc: dict) -> dict:
    """Retain only the data needed for the home page and index cards."""
    match doc["layout"]:
        case "lesson":
            keys = ("chapter", "topic", "text")
        case "documentary":
            return {"episode": doc["episode"], "duration": _duration(doc["video"])}
        case "section-chart":
            keys = ("topic", "stat", "chart")
        case _:
            raise ValueError("Unsupported editorial layout")
    return {key: doc[key] for key in keys}


def layout_context(doc: dict) -> dict:
    title, summary = doc["title"], doc["summary"]
    if doc["layout"] == "lesson":
        guide = Guide(
            number=int(doc["slug"]),
            title=title,
            teaser=summary,
            video_id=doc.get("video", {}).get("video_id"),
            **card_fields(doc),
        )
        links = doc.get("reference", {}).get("links", [])
        record = next((link["path"] for link in links if link["path"].startswith("/races/")), None)
        return {
            "guide": guide,
            "active_nav": "racing-guide",
            "editorial": EditorialPage(
                title,
                guide.text,
                "경마 길라잡이",
                "/racing-guide",
                citation=PUBLIC_SITE_ORIGIN + record if record else None,
            ),
        }
    if doc["layout"] == "documentary":
        video, horse = doc["video"], doc["horse"]
        story = HorseStory(
            slug=doc["slug"],
            title=title,
            summary=summary,
            name=horse["name"],
            horse_id=horse["horse_id"],
            video_id=video["video_id"],
            chapters=tuple((c["seconds"], c["title"]) for c in video["chapters"]),
            **card_fields(doc),
        )
        return {
            "story": story,
            "active_nav": "stories",
            "editorial": EditorialPage(
                title,
                summary,
                "마필 이야기",
                "/stories",
                citation=story.video_url,
            ),
        }
    if doc["layout"] == "section-chart":
        note = dict(
            doc,
            description=summary,
            source=doc["sources"][0],
            sections=doc["blocks"],
        )
        return {
            "story": note,
            "active_nav": "notes",
            "editorial": EditorialPage(
                title,
                summary,
                "마필로그 노트",
                "/racing-data",
                published=doc["date"],
                citation=note["source"]["url"],
            ),
        }
    raise ValueError("Unsupported editorial layout")

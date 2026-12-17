"""Public article views. This layer has no access to the member manuscript store."""

from dataclasses import replace
from datetime import date
from typing import Protocol

from fastapi import FastAPI
from fastapi.templating import Jinja2Templates

from horse_racing.web.home_page import HomeData


class MemberBeta(Protocol):
    def public_articles(self) -> list[dict]: ...

    def install(self, app: FastAPI, templates: Jinja2Templates) -> None: ...


def _summary(document: dict) -> dict:
    race = document["race"]
    day = date.fromisoformat(race["race_date"])
    number = int(document["slug"].rsplit("-", 1)[1].removesuffix("r"))
    picks = sorted(document["recommendations"], key=lambda horse: horse["number"])
    return {
        "slug": document["slug"], "href": f"/articles/{document['slug']}",
        "date": day.isoformat(), "date_label": f"{day.month}월 {day.day}일",
        "venue": "부산", "round_label": f"{number}경주", "race": f"부산 {number}경주",
        "number": number, "start_time": race["start_time"], "member_beta": True,
        "title": document["question"], "card_title": document["question"],
        "description": document["key_point"], "watch_point": document["key_point"],
        "stage": "published",
        "status": "분석글 미리보기" if document["preview_only"] else "분석글 공개",
        "video": None, "is_review": False,
        "recommendations": {str(p["number"]): p["name"] for p in picks},
        "additional_recommendations": {},
    }


class PublicEdition:
    """An opt-in snapshot, rebuilt when the local preview is restarted."""

    def __init__(self, documents: list[dict]):
        self.documents = {doc["slug"]: doc for doc in documents}
        if len(self.documents) != len(documents):
            raise ValueError("한 경주에 공개 원고가 두 개 이상 있습니다.")
        self.cards = sorted(
            map(_summary, documents), key=lambda card: (card["date"], card["number"]),
        )
        self._busan_hrefs = {
            (card["date"], card["number"]): card["href"] for card in self.cards
        }

    def race_article_href(self, *, race_date: date, meet_code: int, race_number: int) -> str | None:
        if meet_code != 3:
            return None
        return self._busan_hrefs.get((race_date.isoformat(), race_number))

    def listing(self, archive: list[dict]) -> list[dict]:
        if not self.cards:
            return archive
        cards = self.cards + [item for item in archive if item["slug"] not in self.documents]
        cards.sort(key=lambda item: item["start_time"] or "99:99")
        return sorted(cards, key=lambda item: item["date"] or "", reverse=True)

    def detail(self, slug: str) -> tuple[dict, dict]:
        card = next(item for item in self.cards if item["slug"] == slug)
        following = next((
            item for item in self.cards
            if item["date"] == card["date"] and item["number"] > card["number"]
        ), None)
        return {**card, "beta": self.documents[slug]}, {"next_article": following}

    def home(self, data: HomeData | None) -> tuple[HomeData | None, list[dict]]:
        if not self.cards or data is None:
            return data, self.cards
        by_race = {(c["date"], c["venue"], c["number"]): c for c in self.cards}

        def with_card(item, day):
            key = (str(day), item.race.course, item.race.number)
            return replace(item, article=by_race.pop(key)) if key in by_race else item

        previews = [with_card(item, data.race_date) for item in data.previews]
        highlights = [with_card(item, data.highlight_date) for item in data.highlights]
        return replace(
            data, previews=previews, highlights=highlights,
            featured_article=previews[0].article if previews else data.featured_article,
        ), list(by_race.values())

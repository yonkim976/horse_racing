"""Load public metadata at startup and validate private copy only after authorization."""

from pathlib import Path

from horse_racing.web.member_content import (
    read_json,
    validate_member_content,
    validate_public_content,
    validate_race_state,
)


def roster(document: dict) -> tuple[tuple[int, str], ...]:
    return tuple(sorted((entry["number"], entry["horse_id"]) for entry in document["roster"]))


class FileEdition:
    def __init__(self, directory: Path, *, preview: bool, reader=read_json) -> None:
        self.preview = preview
        self._read = reader
        paths = [directory / "public.json", *sorted(directory.glob("*/public.json"))]
        self.articles = {}
        self.directories = {}
        for path in paths:
            if not path.is_file():
                continue
            article = validate_public_content(self._read(path))
            slug = article["slug"]
            if article["preview_only"] != self.preview or slug in self.articles:
                raise ValueError("발행 환경에 맞는 공개 원고가 경주당 하나 필요합니다.")
            self.articles[slug] = article
            self.directories[slug] = path.parent
        if not self.articles:
            raise ValueError("public.json을 찾을 수 없습니다.")

    def _ready_roster(self, slug: str) -> tuple[tuple[int, str], ...]:
        state = validate_race_state(self._read(self.directories[slug] / "race_state.json"))
        if (
            state.get("ready") is not True or state.get("slug") != slug
            or state.get("revision") != self.articles[slug]["revision"]
        ):
            return ()
        return roster(state)

    def is_ready(self, slug: str) -> bool:
        try:
            return (
                bool(self._ready_roster(slug))
                and (self.directories[slug] / "member.json").is_file()
            )
        except (OSError, KeyError, RecursionError, ValueError):
            return False

    def load_member_article(self, slug: str) -> dict | None:
        try:
            current_roster = self._ready_roster(slug)
            if not current_roster:
                return None
            member = validate_member_content(self._read(self.directories[slug] / "member.json"))
            if (
                member["status"] == "ready" and member["preview_only"] == self.preview
                and member["slug"] == slug
                and member["revision"] == self.articles[slug]["revision"]
                and roster(member) == current_roster == self._ready_roster(slug)
            ):
                return member
        except (OSError, KeyError, RecursionError, ValueError):
            pass
        return None

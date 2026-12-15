"""Load the published data stories bundled with the web app."""

import json
from pathlib import Path

_STORY_DIR = Path(__file__).with_name("data") / "racing_data"


def load_data_stories() -> dict[str, dict]:
    stories = [
        (path.stem, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(_STORY_DIR.glob("*.json"))
    ]
    return dict(sorted(stories, key=lambda entry: entry[1]["date"], reverse=True))

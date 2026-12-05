"""Read published analysis posts through the existing web database session."""

import re
from collections import defaultdict
from collections.abc import Iterator, Mapping
from datetime import date, timedelta
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from horse_racing.db.models import (
    ARTICLE_SLUG_PATTERN,
    Horse,
    HorseTraining,
    Jockey,
    Race,
    RaceArticle,
    Racecourse,
    RaceEntry,
)
from horse_racing.services.training_read import training_display_fields
from horse_racing.web.formatting import as_seoul_datetime

_SLUG = re.compile(ARTICLE_SLUG_PATTERN)
_VENUE_PREFIX = re.compile(r"^(서울|제주|부산경남|부경|부산|영천)(?:\s+|(?=\d))")
_MEET_CODES = {"서울": 1, "제주": 2, "부산경남": 3, "부경": 3, "부산": 3, "영천": 4}
_RACE_ROUND = re.compile(r"(\d{1,2})\s*(?:R|경주)", re.IGNORECASE)
_PROSE_NUMBER = re.compile(r"1[0-8]|[1-9]")
_PROSE_NUMBERS = re.compile(
    r"(?<![\w./:+~−-])(?:1[0-8]|[1-9])(?:\s*[·→]\s*(?:1[0-8]|[1-9]))*(?!\d)"
)
_PROSE_PARTICLE = re.compile(
    r"(?:이랑|에게|한테|보다|까지|부터|이|가|은|는|을|를|와|과|도|만|의|에)(?!\w)"
)
_PROSE_HORSE_LABEL = re.compile(
    r"(?:마번|중심마|관심마|주요 상대|복병|추천|실제|확정)(?:은|는|이|가)?\s*[:·]?\s*$"
)
_PROSE_NON_HORSE = re.compile(
    r"^(?:[.,:/~−-]\d|\s*(?:kg|km|m|초|분|위|착|등|월|일|두|회|세|마신|%)(?![a-zA-Z]))",
    re.IGNORECASE,
)
_PROSE_NUMBER_LABEL = re.compile(r"번\s*[·:]")
_RECORD_PARAGRAPH_BREAK = re.compile(r"\r?\n[ \t]*\r?\n")
_RECORD_SENTENCE_BREAK = re.compile(r"(?<=[.!?。！？])\s+|[\r\n]+")
_RECORD_TOPIC_START = re.compile(
    r"^(?:(?:올해|지난해|작년)\s+)?\d{1,2}월(?:에는?\s|\s+\d{1,2}(?:[~–-]\d{1,2})?일)"
    r"|^(?:직전|앞서|이전|그 전)(?:에는|에도|에)?\s+"
    r"(?=.{0,24}(?:\d{3,4}\s?m(?![a-zA-Z])|경주|실전|심사))"
    r"|^(?:\S+ 이어 타는 )?(?:이번|오늘)(?:에는|엔|은|에도|에|도|의)?(?=\s|[,，])"
    r"|^(?:직전\s+)?(?:\d{1,2}착|두 경주)의 기수"
)

# Match the original title so later edits through the article editor take precedence.
_ARCHIVE_CARD_TITLES = {
    ("2026-11-22-seoul-1r", "10 중심, 신마는 5"): "동거리 입상의 벨로체와 신마 리드블루",
    ("2026-11-22-seoul-9r", "6·8 재대결"): "0.6초 차였던 나이스위너와 샤이닝로드의 재대결",
    ("2026-11-22-seoul-10r", "1·6·11 재대결"): "안쪽 지구라트, 슈퍼피니시·빅스고와 재대결",
    ("2026-11-22-seoul-11r", "9 상승세, 11 버티기"): "1200m 연승 인플레이션과 바깥의 이끌림",
    ("2026-11-22-yeongcheon-5r", "2 중심, 6 도전"): "안쪽 키스더레인과 승급한 나인틴나인원",
    ("2026-11-22-yeongcheon-6r", "11 중심, 10 주목"): "동거리 2착 윈드미르와 바깥으로 옮긴 무적이",
    ("2026-11-27-busan-1r", "7의 첫발, 8의 자리"): "하이캔디의 첫발과 해담이의 첫 코너 자리",
    ("2026-11-27-busan-2r", "10의 1400m"): "페가수스여왕의 첫 1400m와 바깥 자리싸움",
    ("2026-11-27-busan-3r", "2 중심, 5 도전"): "동거리 2착 아너스페셜과 신마 그레이트영",
    ("2026-11-27-busan-4r", "6의 앞자리"): "동거리 목 차이 카우보이룩의 초반 자리",
    ("2026-11-27-busan-5r", "14 중심, 복병 9"): "라온포레스트와 1800m로 돌아온 캐치레이스",
    ("2026-11-27-busan-6r", "2·11의 첫발"): "문학보이와 본다이아, 양쪽 게이트의 첫발",
    ("2026-11-27-busan-7r", "8의 막판"): "100m 늘어난 브라보퀸의 막판 걸음",
    ("2026-11-27-busan-8r", "5의 선행"): "1400m로 줄인 애니윈의 선행과 바깥 압박",
    ("2026-11-27-busan-9r", "3의 1600m"): "안쪽으로 옮긴 파워풀케이랜의 1600m 재도전",
    ("2026-11-27-busan-10r", "5의 1800m"): "반 마신 차 2착 닥터에이트의 1800m 재도전",
    ("2026-11-28-seoul-7r", "8의 6kg"): "6kg 늘어난 타이거망치의 동거리 선행",
    ("2026-11-28-seoul-8r", "11의 바깥자리"): "이클립스보스, 다시 바깥 11번에 3.5kg 증량",
    ("2026-11-28-seoul-9r", "8·7 재대결"): "서로 앞섰던 학산다크호스와 케이드래곤의 재대결",
    ("2026-11-28-seoul-10r", "7의 51kg"): "1400m 두 번 이긴 대동용마의 51kg",
    ("2026-11-28-seoul-11r", "1의 안쪽"): "안쪽 남산벨트와 0.2초 차였던 러브인서울",
    ("2026-11-29-seoul-1r", "1400m는 5"): "캔들스스타의 1400m 경험과 신마 4두의 첫발",
    ("2026-11-29-seoul-2r", "3 뒤의 2"): "포텐로드스터의 첫발과 마이티캐니의 선입",
    ("2026-11-29-seoul-3r", "6의 재대결"): "1700m에서 다시 만나는 송당질주와 선더런",
    ("2026-11-29-seoul-4r", "7의 1.5kg"): "1.5kg 가벼워진 델타대천의 코너 승부",
    ("2026-11-29-seoul-5r", "10의 직선"): "8마신 차로 이긴 골드엑스의 승급전",
    ("2026-11-29-seoul-6r", "5의 3kg"): "글로벌카드의 안쪽 게이트와 3kg 증량",
    ("2026-11-29-seoul-7r", "1의 직선"): "안쪽에서 힘을 아낄 엠제이클래스의 직선",
    ("2026-11-29-seoul-8r", "바깥 11의 자리"): "바깥 안양빛의속도와 비에스스톰의 1800m 재대결",
    ("2026-11-29-seoul-9r", "5의 1600m"): "1600m 네 번 입상한 원더풀삭스",
    ("2026-11-29-seoul-10r", "4·10의 첫발"): "안쪽 스팔타와 바깥 나이스포스의 첫발",
    ("2026-11-29-seoul-11r", "7과 직선의 11"): "베스트시크릿의 선행과 미스윈스타의 직선",
    ("2026-11-29-yeongcheon-1r", "6·10 재대결"): "스위트맨과 코어타이거, 이번엔 부중 2kg 차",
    ("2026-11-29-yeongcheon-2r", "2의 52.5kg"): "52.5kg 골든코드와 초반 선두 경쟁",
    ("2026-11-29-yeongcheon-3r", "안쪽 1과 3"): "1200m 연승 메가플레이와 안쪽 닥터시티",
    ("2026-11-29-yeongcheon-4r", "4의 57kg"): "57kg 탄탄대로, 100m 늘어난 거리에서 재대결",
    ("2026-11-29-yeongcheon-5r", "2·9 재대결"): "0.1초 차였던 조이오브퀸과 테이크인디의 재대결",
    ("2026-11-29-yeongcheon-6r", "10의 1400m"): "바깥 새내헌터와 안쪽 로널드덕의 초반 자리",
}


def is_article_slug(slug: str) -> bool:
    return len(slug) <= 120 and _SLUG.fullmatch(slug) is not None


def _published_title(slug: str, title: str) -> str:
    return _ARCHIVE_CARD_TITLES.get((slug, title), title)


_ARTICLE_CLOCK = r"(?:[01]\d|2[0-3]):[0-5]\d"
_PLANNED_ARTICLE_UPDATE = re.compile(rf"^출발 25분 전인 ({_ARTICLE_CLOCK})에 ")
_CHECKED_ARTICLE_UPDATE = re.compile(
    rf"^({_ARTICLE_CLOCK}) 한국마사회 (?:공개 )?자료 확인( 시도)?\."
)
_ARTICLE_CHANGE_LEADS = frozenset({"출전 변경 확인", "기수·부담중량 변경"})


def article_preoff_status(article: Mapping) -> dict[str, str] | None:
    """Read the publication status from the first editorial summary item."""
    summary = article.get("summary")
    if article.get("review") or not summary:
        return None
    first = summary[0]
    label, message = first.get("lead"), first.get("text", "")
    if label == "사전 분석" and (planned := _PLANNED_ARTICLE_UPDATE.match(message)):
        return {
            "stage": "planned", "label": label, "clock": planned[1],
            "clock_label": "반영 예정", "changes": "",
        }
    if label == "출발 전 업데이트" and (checked := _CHECKED_ARTICLE_UPDATE.match(message)):
        changes = " ".join(
            item["text"] for item in (article.get("variables") or ())
            if item.get("lead") in _ARTICLE_CHANGE_LEADS
        )
        return {
            "stage": "checked" if not checked[2] else "pending",
            "label": label if not checked[2] else "사전 분석",
            "clock": checked[1],
            "clock_label": "확인" if not checked[2] else "확인 시도",
            "changes": changes,
        }
    return None


def article_record_points(record: str) -> list[str]:
    paragraphs = [block.strip() for block in _RECORD_PARAGRAPH_BREAK.split(record) if block.strip()]
    if len(paragraphs) > 1:
        return paragraphs

    # Archived records are prose. Group follow-up details with the same event.
    topics: list[list[str]] = []
    for chunk in _RECORD_SENTENCE_BREAK.split(record):
        sentence = chunk.strip()
        if not sentence:
            continue
        if not topics or _RECORD_TOPIC_START.match(sentence):
            topics.append([])
        topics[-1].append(sentence)
    return [" ".join(topic) for topic in topics]


@lru_cache(maxsize=64)
def _prose_name_pattern(names: tuple[str, ...]) -> re.Pattern[str] | None:
    if not names:
        return None
    alternatives = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
    ending = r"(?:입니다|이었습니다|이다|이라|이라는|이었던|에서|으로|로|하고|조차|마저)(?!\w)"
    return re.compile(rf"(?<![^\W\d])(?:{alternatives})(?=$|\W|{_PROSE_PARTICLE.pattern}|{ending})")


def _prose_name_parts(text: str, pattern: re.Pattern[str] | None) -> Iterator[tuple[str, str]]:
    cursor = 0
    for match in pattern.finditer(text) if pattern else ():
        yield text[cursor:match.start()], "text"
        yield match[0], "name"
        cursor = match.end()
    yield text[cursor:], "text"


def article_prose_parts(
    text: str, runners: Mapping[str, dict],
) -> Iterator[tuple[str, str]]:
    """Yield plain text, saddlecloth references, and roster names for Jinja to escape."""
    names = _prose_name_pattern(tuple(sorted({horse["name"] for horse in runners.values()
                                             if horse.get("name")})))
    cursor = 0
    for mention in _PROSE_NUMBERS.finditer(text):
        start, end = mention.span()
        before, after = text[max(0, start - 32):start], text[end:end + 120]
        value = mention[0]
        name = runners.get(value, {}).get("name", "")
        labeled = _PROSE_HORSE_LABEL.search(before)
        named = name and after.lstrip().removeprefix("번").lstrip().startswith(name)
        particle = _PROSE_PARTICLE.match(after.removeprefix("번"))
        explicit_number = (
            name and _PROSE_NUMBER_LABEL.match(after) and not before.rstrip().endswith("게이트")
        )
        if not named and (
            _PROSE_NON_HORSE.match(after) or not (labeled or particle or explicit_number)
        ):
            continue
        if "→" in value and not labeled:
            continue
        for number in _PROSE_NUMBER.finditer(value):
            offset = start + number.start()
            yield from _prose_name_parts(text[cursor:offset], names)
            yield number[0], "number"
            cursor = start + number.end()
    yield from _prose_name_parts(text[cursor:], names)


def _article_recommendations(picks: list | None, runners: dict | None) -> dict[str, str]:
    recommendations: dict[str, str] = {}
    runners = runners or {}
    for group in picks or ():
        for pick in group["horses"]:
            number = pick["number"]
            horse = runners.get(number)
            if horse and horse.get("name"):
                recommendations[number] = horse["name"]
                if len(recommendations) == 5:
                    return recommendations
    return recommendations


def load_article_summaries(
    session: Session, *, include_picks: bool = False, limit: int | None = None,
    latest_first: bool = False,
) -> list[dict]:
    fields = ("date", "date_label", "race", "start_time", "title", "description")
    statement = select(
        RaceArticle.slug, *(RaceArticle.content[key].as_string().label(key) for key in fields),
    )
    if latest_first:
        statement = statement.order_by(RaceArticle.published_at.desc())
    statement = statement.order_by(
        RaceArticle.race_date.desc(), RaceArticle.start_time.asc().nulls_last(), RaceArticle.slug,
    )
    if include_picks:
        statement = statement.add_columns(
            RaceArticle.content["picks"].label("picks"),
            RaceArticle.content["runners"].label("runners"),
        )
    if limit is not None:
        statement = statement.limit(limit)
    summaries = []
    for row in session.execute(statement).mappings():
        summary = dict(row)
        if include_picks:
            summary["recommendations"] = _article_recommendations(
                summary.pop("picks"), summary.pop("runners"),
            )
        race = (row["race"] or "").strip()
        match = _VENUE_PREFIX.match(race)
        venue = match.group(1) if match else "기타"
        round_label = race[match.end():].strip() if match else race
        summaries.append({
            **summary,
            "card_title": _published_title(row["slug"], row["title"]),
            "venue": "부산" if venue in {"부경", "부산경남"} else venue,
            "round_label": round_label or race or "경주",
        })
    return summaries


def _ordered_article_content(article: dict) -> dict:
    if article.get("runners"):
        # JSONB does not preserve object insertion order.
        runners = sorted(article["runners"].items(), key=lambda entry: int(entry[0]))
        return {**article, "runners": dict(runners)}
    return article


def load_article(session: Session, slug: str) -> dict | None:
    article = session.scalar(select(RaceArticle.content).where(RaceArticle.slug == slug))
    return _ordered_article_content(article) if article is not None else None


def _article_race_identity(label: str) -> tuple[int, int] | None:
    race = label.strip()
    venue = _VENUE_PREFIX.match(race)
    if venue and (race_round := _RACE_ROUND.fullmatch(race[venue.end():].strip())):
        return _MEET_CODES[venue[1]], int(race_round[1])
    return None


def load_race_article_href(
    session: Session, *, race_date: date, meet_code: int, race_number: int,
) -> str | None:
    articles = session.execute(
        select(RaceArticle.slug, RaceArticle.content["race"].as_string())
        .where(RaceArticle.race_date == race_date)
        .order_by(RaceArticle.published_at.desc(), RaceArticle.slug)
    )
    for slug, label in articles:
        if label and _article_race_identity(label) == (meet_code, race_number):
            return f"/articles/{slug}"
    return None


def _load_article_training(session: Session, article: dict) -> dict:
    runners = article.get("runners")
    if not runners or article.get("review"):
        return {}
    identity = _article_race_identity(article["race"])
    if identity is None:
        return {}
    meet_code, race_number = identity

    cutoff = date.fromisoformat(article["date"])
    entries = session.execute(
        select(RaceEntry.horse_number, RaceEntry.horse_id, Horse.name_ko,
               Jockey.name_ko.label("jockey"), Jockey.kra_jockey_id)
        .select_from(RaceEntry)
        .join(Race, Race.id == RaceEntry.race_id)
        .join(Racecourse, Racecourse.id == Race.racecourse_id)
        .join(Horse, Horse.id == RaceEntry.horse_id)
        .outerjoin(Jockey, Jockey.id == RaceEntry.jockey_id)
        .where(Race.race_date_local == cutoff, Racecourse.kra_meet_code == meet_code,
               Race.race_number == race_number)
    ).all()
    matched = [entry for entry in entries
               if runners.get(str(entry.horse_number), {}).get("name") == entry.name_ko]
    if not matched:
        return {}

    start = cutoff - timedelta(days=28)
    records = session.scalars(select(HorseTraining).where(
        HorseTraining.horse_id.in_([entry.horse_id for entry in matched]),
        HorseTraining.training_date_local >= start,
        HorseTraining.training_date_local < cutoff,
    )).all()
    display = training_display_fields(session, records)
    by_horse = defaultdict(list)
    for record in records:
        by_horse[record.horse_id].append(record)

    summaries = {}
    for entry in matched:
        rows = by_horse[entry.horse_id]
        direct = None
        if entry.jockey:
            direct = sum(
                display[row.id]["rider_name"] == entry.jockey
                and (display[row.id]["rider_identity_status"] == "website_same_event"
                     or row.rider_id == entry.kra_jockey_id)
                for row in rows
            )
        summaries[str(entry.horse_number)] = {
            "total": len(rows), "jockey": entry.jockey, "direct": direct,
        }
    return summaries


def load_published_article(session: Session, slug: str) -> dict | None:
    row = session.execute(
        select(RaceArticle.content, RaceArticle.published_at, RaceArticle.updated_at)
        .where(RaceArticle.slug == slug)
    ).one_or_none()
    if row is None:
        return None
    article = _ordered_article_content(row.content)
    return {
        **article,
        "title": _published_title(slug, article["title"]),
        "author": "마필로그",
        "published_at": as_seoul_datetime(row.published_at),
        "updated_at": as_seoul_datetime(row.updated_at),
        "runner_training": _load_article_training(session, article),
    }

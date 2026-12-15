"""Read published analysis posts through the existing web database session."""

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from datetime import date, timedelta
from functools import lru_cache

from sqlalchemy import and_, case, or_, select
from sqlalchemy.orm import Session

from horse_racing.db.models import (
    ARTICLE_SLUG_PATTERN,
    Horse,
    HorseTraining,
    Jockey,
    JockeyChange,
    Race,
    RaceArticle,
    Racecourse,
    RaceEntry,
    RaceResult,
)
from horse_racing.services.training_read import training_display_fields
from horse_racing.web.entry_preview import load_previous_starts
from horse_racing.web.formatting import age_years, as_seoul_datetime
from horse_racing.web.home_media import race_video_chapters

_SLUG = re.compile(ARTICLE_SLUG_PATTERN)
_VENUE_PREFIX = re.compile(r"^(서울|제주|부산경남|부경|부산|영천)(?:\s+|(?=\d))")
_MEET_CODES = {"서울": 1, "제주": 2, "부산경남": 3, "부경": 3, "부산": 3, "영천": 4}
_SHORT_ORIGINS = {
    "한국": "한", "미국": "미", "일본": "일", "호주": "호", "뉴질랜드": "뉴",
    "캐나다": "캐", "영국": "영", "아일랜드": "아일", "프랑스": "프",
}
_RACE_ROUND = re.compile(r"(\d{1,2})\s*(?:R|경주)", re.IGNORECASE)
_SADDLECLOTH = r"(?:1[0-8]|[1-9])"
_PROSE_NUMBER = re.compile(_SADDLECLOTH)
_PROSE_NUMBERS = re.compile(
    r"(?<!\w)최종\s+(?:추천(?:\s+순서)?|\d{1,2}두(?:\s*\+\s*[12])?)\s*[:·]\s*"
    rf"(?P<final>{_SADDLECLOTH}(?:\s*→\s*{_SADDLECLOTH})+"
    rf"(?:\s*\+\s*{_SADDLECLOTH}(?:\s*[·+]\s*{_SADDLECLOTH})*)?)(?!\d)"
    rf"|(?<![\w./:+~−–-])(?P<number>{_SADDLECLOTH}(?:\s*[·→–-]\s*{_SADDLECLOTH})*)(?!\d)"
)
_PROSE_PARTICLE = re.compile(
    r"(?:이랑|에게|한테|보다|까지|부터|이|가|은|는|을|를|와|과|도|만|의|에)(?!\w)"
)
_PROSE_HORSE_LABEL = re.compile(
    r"(?:마번|중심마|관심마|주요 상대|복병|추천|실제|확정)(?:은|는|이|가)?\s*[:·]?\s*$"
)
_PROSE_BET_CONTEXT = re.compile(r"(?:복승|쌍승|복연승|삼복승|삼쌍승)(?=$|[\s은는이가을를·:])")
_PROSE_NON_HORSE = re.compile(
    r"^(?:[.,:/~−–-]\d|\s*(?:kg|km|m|초|분|위|착|등|월|일|두|회|세|마신|배|%)(?![a-zA-Z]))",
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
        start, end = mention.span(mention.lastgroup)
        value = mention[mention.lastgroup]
        after = text[end:end + 120]
        if mention.lastgroup != "final" and not _is_prose_horse_reference(
            text[max(0, start - 120):start], value, after, runners,
        ):
            continue
        for number in _PROSE_NUMBER.finditer(value):
            offset = start + number.start()
            yield from _prose_name_parts(text[cursor:offset], names)
            yield number[0], "number"
            cursor = start + number.end()
    yield from _prose_name_parts(text[cursor:], names)


def _is_prose_horse_reference(
    before: str, value: str, after: str, runners: Mapping[str, dict],
) -> bool:
    if "–" in value or "-" in value:
        clause = before.rsplit("\n", 1)[-1].rsplit(". ", 1)[-1]
        return bool(_PROSE_BET_CONTEXT.search(clause)) and not _PROSE_NON_HORSE.match(after)
    before = before[-32:]
    name = runners.get(value, {}).get("name", "")
    if name and after.lstrip().removeprefix("번").lstrip().startswith(name):
        return True
    if _PROSE_NON_HORSE.match(after):
        return False
    labeled = _PROSE_HORSE_LABEL.search(before)
    if "→" in value:
        return bool(labeled)
    explicit_number = (
        name and _PROSE_NUMBER_LABEL.match(after) and not before.rstrip().endswith("게이트")
    )
    return bool(labeled or explicit_number or _PROSE_PARTICLE.match(after.removeprefix("번")))


def _pick_names(picks: Iterable[dict], runners: dict, limit: int) -> dict[str, str]:
    names: dict[str, str] = {}
    for pick in picks:
        number = pick["number"]
        horse = runners.get(number)
        if horse and horse.get("name"):
            names[number] = horse["name"]
            if len(names) == limit:
                break
    return names


def _article_recommendations(
    picks: list | None, runners: dict | None, recommendation: dict | None,
) -> dict[str, dict[str, str]]:
    runners = runners or {}
    if recommendation:
        final = recommendation["final"]
        extras = recommendation.get("extras", [])
    else:
        final = (pick for group in picks or () for pick in group["horses"])
        extras = []
    return {
        "recommendations": _pick_names(final, runners, 5),
        "additional_recommendations": _pick_names(extras, runners, 2),
    }


def load_article_summaries(session: Session, *, include_picks: bool = False) -> list[dict]:
    fields = ("date", "date_label", "race", "start_time", "title", "description")
    statement = select(
        RaceArticle.slug, *(RaceArticle.content[key].as_string().label(key) for key in fields),
    ).order_by(
        RaceArticle.race_date.desc(), RaceArticle.start_time.asc().nulls_last(), RaceArticle.slug,
    )
    if include_picks:
        statement = statement.add_columns(
            RaceArticle.content["picks"].label("picks"),
            RaceArticle.content["runners"].label("runners"),
            RaceArticle.content["recommendation"].label("recommendation"),
            RaceArticle.content["review"][0]["title"].as_string().label("review_title"),
        )
    summaries = []
    for row in session.execute(statement).mappings():
        summary = dict(row)
        race = (row["race"] or "").strip()
        if include_picks:
            summary.update(_article_recommendations(
                summary.pop("picks"), summary.pop("runners"), summary.pop("recommendation"),
            ))
            is_review = bool(summary.pop("review_title"))
            summary["is_review"] = is_review
            summary["video"] = _article_video(
                date.fromisoformat(row["date"]), _article_race_identity(race), is_review=is_review,
            )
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


def _article_video(
    race_date: date, identity: tuple[int, int] | None, *, is_review: bool,
) -> tuple[str, str] | None:
    if identity is not None and not is_review:
        return race_video_chapters(race_date).get(identity)
    return None


def _load_related_articles(
    session: Session, slug: str, race_date: date, race_label: str,
) -> list[dict[str, str]]:
    title = RaceArticle.content["title"].as_string()
    label = RaceArticle.content["race"].as_string()
    same_day = RaceArticle.race_date == race_date
    priority = [same_day.desc()]
    if venue := _VENUE_PREFIX.match(race_label.strip()):
        meet_code = _MEET_CODES[venue[1]]
        same_venue = or_(*(label.startswith(name) for name, code in _MEET_CODES.items()
                           if code == meet_code))
        priority.append(case((same_day, same_venue), else_=False).desc())
    rows = session.execute(
        select(RaceArticle.slug, RaceArticle.race_date, title, label)
        .where(RaceArticle.slug != slug)
        .order_by(*priority, RaceArticle.race_date.desc(),
                  RaceArticle.start_time.asc().nulls_last(), RaceArticle.slug)
        .limit(3)
    )
    return [
        {"slug": other_slug, "title": _published_title(other_slug, headline),
         "race": race, "date": day.isoformat()}
        for other_slug, day, headline, race in rows
    ]


def load_article_connections(session: Session, article: Mapping, slug: str) -> dict:
    """Read links, official podium results, and related posts for an analysis article."""
    race_date = date.fromisoformat(article["date"])
    race_label = article["race"]
    identity = _article_race_identity(race_label)
    context = {
        "race_id": None, "completed": False, "entries": {}, "results": [],
        "video": _article_video(race_date, identity, is_review=bool(article.get("review"))),
        "related": _load_related_articles(session, slug, race_date, race_label),
    }
    if identity is None:
        return context

    meet_code, race_number = identity
    rows = session.execute(
        select(
            Race.id.label("race_id"), Race.status, RaceEntry.id.label("entry_id"),
            RaceEntry.horse_number, Horse.name_ko, RaceResult.finish_position,
        )
        .join(Racecourse, Racecourse.id == Race.racecourse_id)
        .outerjoin(RaceEntry, RaceEntry.race_id == Race.id)
        .outerjoin(Horse, Horse.id == RaceEntry.horse_id)
        .outerjoin(RaceResult, and_(
            RaceResult.race_entry_id == RaceEntry.id,
            Race.status == "completed",
            RaceEntry.scratched.is_(False),
            RaceResult.disqualified.is_(False),
            RaceResult.finish_position.between(1, 3),
        ))
        .where(Race.race_date_local == race_date, Racecourse.kra_meet_code == meet_code,
               Race.race_number == race_number)
        .order_by(RaceResult.finish_position.asc().nulls_last(), RaceEntry.horse_number)
    ).all()
    if not rows:
        return context

    context["race_id"] = rows[0].race_id
    context["completed"] = rows[0].status == "completed"
    runners = article.get("runners") or {}
    for row in rows:
        if row.entry_id is None or row.name_ko is None:
            continue
        number = str(row.horse_number)
        if runners.get(number, {}).get("name") == row.name_ko:
            context["entries"][number] = row.entry_id
        if row.finish_position is not None:
            context["results"].append({
                "number": number, "name": row.name_ko, "finish": row.finish_position,
            })
    return context


def load_race_article_slugs(
    session: Session, race_dates: set[date],
) -> dict[tuple[date, int, int], str]:
    rows = session.execute(
        select(RaceArticle.race_date, RaceArticle.slug, RaceArticle.content["race"].as_string())
        .where(RaceArticle.race_date.in_(race_dates))
        .order_by(RaceArticle.published_at.desc(), RaceArticle.slug)
    )
    articles: dict[tuple[date, int, int], str] = {}
    for day, slug, label in rows:
        if label and (identity := _article_race_identity(label)):
            articles.setdefault((day, *identity), slug)
    return articles


def load_home_article_cards(session: Session, slugs: set[str]) -> dict[str, dict]:
    if not slugs:
        return {}
    content = RaceArticle.content
    rows = session.execute(
        select(
            RaceArticle.slug, content["title"].as_string().label("title"),
            content["description"].as_string().label("description"),
            content["pace"][0]["text"].as_string().label("opening"),
            content["summary"][0].label("summary"),
            content["picks"].label("picks"), content["runners"].label("runners"),
            content["recommendation"].label("recommendation"),
        ).where(RaceArticle.slug.in_(slugs))
    ).mappings()
    cards = {}
    for row in rows:
        preoff = article_preoff_status({"summary": [row["summary"]]} if row["summary"] else {})
        point = _RECORD_SENTENCE_BREAK.split(row["opening"] or row["description"] or "", maxsplit=1)
        cards[row["slug"]] = {
            "href": f"/articles/{row['slug']}",
            "title": _published_title(row["slug"], row["title"]),
            "watch_point": point[0].strip(),
            "status": preoff["label"] if preoff else "분석글 공개",
            "stage": preoff["stage"] if preoff else "published",
            **_article_recommendations(row["picks"], row["runners"], row["recommendation"]),
        }
    return cards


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


def _runner_profile(entry, race_date: date) -> str:
    country = (entry.origin_country or "").partition("(")[0].strip()
    sex = (entry.sex or "").strip()
    age = age_years(entry.birth_date, race_date)
    return " ".join(part for part in (
        _SHORT_ORIGINS.get(country, country), str(age) if age is not None else "",
        sex[:1] if sex.startswith(("수", "암", "거")) else sex,
    ) if part and part != "—")


def _runner_race_day_info(entry) -> list[str]:
    info = []
    if entry.jockey:
        info.append(f"기수 {entry.jockey}")
    if entry.carried_weight_kg is not None:
        info.append(f"부중 {entry.carried_weight_kg:g}kg")
    if entry.body_weight_kg is not None:
        delta = entry.body_weight_change_kg
        suffix = f" ({delta:+d})" if delta else " (0)" if delta == 0 else ""
        info.append(f"마체중 {entry.body_weight_kg}kg{suffix}")
    return info


def _runner_notice_labels(entry, notices: list[JockeyChange]) -> list[str]:
    info = []
    jockey_notices = []
    for notice in notices:
        if notice.jockey_before_id and notice.jockey_after_id:
            jockey_changed = notice.jockey_before_id != notice.jockey_after_id
        else:
            jockey_changed = notice.jockey_before_name != notice.jockey_after_name
        if jockey_changed and notice.jockey_after_name:
            jockey_notices.append(notice)
    if jockey_notices:
        notice = next((row for row in jockey_notices if entry.kra_jockey_id
                       and row.jockey_after_id == entry.kra_jockey_id), jockey_notices[0])
        before = f"{notice.jockey_before_name} → " if notice.jockey_before_name else ""
        info.append(f"기수 변경 {before}{notice.jockey_after_name}")
    for notice in notices:
        before_kg, after_kg = notice.carried_weight_before_kg, notice.carried_weight_after_kg
        if (before_kg is not None and after_kg is not None and before_kg != after_kg
                and entry.carried_weight_kg in (None, after_kg)):
            info.append(f"부중 변경 {before_kg:g}kg → {after_kg:g}kg")
            break
    return info


def _runner_previous_changes(entry, previous) -> list[str]:
    if previous is None:
        return []
    changes = []
    if previous.jockey and entry.jockey and previous.kra_jockey_id != entry.kra_jockey_id:
        changes.append(f"기수 {previous.jockey} → {entry.jockey}")
    if previous.weight is not None and entry.carried_weight_kg is not None:
        if previous.weight != entry.carried_weight_kg:
            changes.append(f"부중 {previous.weight:g}kg → {entry.carried_weight_kg:g}kg")
    return changes


def _load_article_race_card(session: Session, race_date: date, race_label: str, runners=None):
    identity = _article_race_identity(race_label)
    if identity is None:
        return [], {}
    meet_code, race_number = identity

    entries = session.execute(
        select(
            RaceEntry.horse_number, RaceEntry.horse_id, Horse.name_ko,
            Horse.origin_country, Horse.birth_date, Horse.sex,
            RaceEntry.carried_weight_kg, RaceEntry.body_weight_kg, RaceEntry.body_weight_change_kg,
            Jockey.name_ko.label("jockey"), Jockey.kra_jockey_id,
        )
        .select_from(RaceEntry)
        .join(Race, Race.id == RaceEntry.race_id)
        .join(Racecourse, Racecourse.id == Race.racecourse_id)
        .join(Horse, Horse.id == RaceEntry.horse_id)
        .outerjoin(Jockey, Jockey.id == RaceEntry.jockey_id)
        .where(Race.race_date_local == race_date, Racecourse.kra_meet_code == meet_code,
               Race.race_number == race_number)
        .order_by(RaceEntry.horse_number)
    ).all()
    if runners is not None:
        entries = [entry for entry in entries
                   if runners.get(str(entry.horse_number), {}).get("name") == entry.name_ko]
    if not entries:
        return [], {}

    entry_ids = {entry.horse_number: entry.horse_id for entry in entries}
    previous = load_previous_starts(session, list(entry_ids.values()), race_date)
    notices = defaultdict(list)
    for notice in session.scalars(select(JockeyChange).where(
        JockeyChange.meet_code == meet_code, JockeyChange.race_date_local == race_date,
        JockeyChange.race_number == race_number, JockeyChange.horse_number.in_(entry_ids),
    ).order_by(JockeyChange.observed_at_ms.desc(), JockeyChange.id.desc())):
        if notice.horse_id in (None, entry_ids[notice.horse_number]):
            notices[notice.horse_number].append(notice)

    card = {
        str(entry.horse_number): {
            "name": entry.name_ko,
            "profile": _runner_profile(entry, race_date),
            "race_day": _runner_race_day_info(entry),
            "previous_changes": _runner_previous_changes(entry, previous.get(entry.horse_id)),
            "notices": _runner_notice_labels(entry, notices[entry.horse_number]),
        }
        for entry in entries
    }
    return entries, card


def load_article_editor_race_card(session: Session, race_date: date, race_label: str) -> dict:
    return _load_article_race_card(session, race_date, race_label)[1]


def _article_runner_card(session: Session, article: dict):
    if not article.get("runners") or article.get("review"):
        return [], {}
    return _load_article_race_card(
        session, date.fromisoformat(article["date"]), article["race"], article["runners"],
    )


def load_published_article_runner_card(session: Session, slug: str) -> dict | None:
    article = load_article(session, slug)
    return _article_runner_card(session, article)[1] if article is not None else None


def load_article_runner_details(session: Session, article: dict) -> dict:
    matched, summaries = _article_runner_card(session, article)
    if not matched:
        return summaries
    cutoff = date.fromisoformat(article["date"])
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
        summaries[str(entry.horse_number)]["training"] = {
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
        "runner_details": load_article_runner_details(session, article),
    }

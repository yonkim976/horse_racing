"""Published Mapilog videos with explicit editorial links to race cards."""

from dataclasses import dataclass
from datetime import date

from horse_racing.web.horse_stories import HORSE_STORIES


@dataclass(frozen=True)
class Guide:
    number: int
    chapter: str
    topic: str
    title: str
    teaser: str
    text: str
    video_id: str | None = None


GUIDES = (
    Guide(
        5, "경주 기록 분석", "구간 기록", "막판이 가장 빨랐는데 왜 3착일까?",
        "마지막 200m를 가장 빨리 달린 판타스틱킹덤. 우승마와의 차이는 어디서 벌어졌을까요?",
        "판타스틱킹덤은 결승 200m 전까지 선두 글로벌히트보다 1초 늦었습니다. "
        "마지막 200m를 13.0초에 달려 0.4초를 좁혔지만 결승선에서도 0.6초 차이가 남았습니다.",
    ),
    Guide(
        4, "경주 기록 분석", "사진 판정", "기록이 같은데 왜 반 마신 차이일까?",
        "글로벌히트와 닥터오스카의 기록은 똑같이 1분 00.8초입니다. "
        "두 말의 순위를 가른 순간을 봅니다.",
        "글로벌히트와 닥터오스카의 기록은 모두 1분 00.8초입니다. 기록표에는 0.1초 단위로 "
        "표시되지만 결승선에 코끝이 닿은 순간은 다릅니다. "
        "2위의 도착차 ½은 앞선 말과 반 마신 차이라는 뜻입니다.",
    ),
    Guide(
        3, "출마표 읽는 법", "주행심사", "첫 경주인데 벌써 1위?",
        "글로벌히트의 데뷔전 출마표에 적힌 두 숫자, 0전과 1위의 의미를 알아봅니다.",
        "글로벌히트의 첫 출마표에 실전 전적 0전과 1위가 함께 적힌 이유는 주행심사 때문입니다. "
        "데뷔 전 심사에서 가장 먼저 들어왔지만 심사 결과는 정식 경주 전적에 포함되지 않습니다.",
        "lz45gE6cnYg",
    ),
)


INTRO_GUIDES = (
    Guide(
        1, "입문 가이드", "경주마 수", "한국에는 경주마가 몇 마리나 있을까?",
        "경마장은 네 곳인데 경주마는 왜 세 권역으로 나눠 셀까요?",
        "2026년 12월 8일 한국마사회 현황에서 서울 1,759두, 영남 1,237두, 제주 1,010두를 "
        "더하면 모두 4,006두입니다. 아직 주행심사를 통과하지 않은 말도 포함한 수치입니다.",
        "yr4-V2Wjznc",
    ),
    Guide(
        2, "입문 가이드", "경주마의 고향", "한국 경주마는 어디에서 올까?",
        "제주에서 태어나 부산에서 데뷔한 글로벌히트의 산지와 품종을 살펴봅니다.",
        "글로벌히트는 제주 연학목장에서 태어나 부산에서 데뷔한 서러브레드입니다. "
        "태어난 곳, 품종, 경주에 나선 장소는 각각 다른 정보입니다.",
        "j0ily1u3Htg",
    ),
)

# The home carousel features record explainers newest first. Lessons follow the series.
RACING_GUIDES = (*INTRO_GUIDES, *sorted(GUIDES, key=lambda guide: guide.number))


def home_features(today: date, *, include_note: bool) -> list[str | Guide]:
    """Rotate the lead across the days before the next entries are published."""
    features: list[str | Guide] = ["recap", *GUIDES]
    if include_note:
        features.insert(2, "note")
    first = {1: 1, 2: 2 if include_note else 1}.get(today.weekday(), 0)
    if HORSE_STORIES:
        features.append("documentary")
        if today.weekday() == 0:
            first = len(features) - 1
    return features[first:] + features[:first]

# Do not point another meeting's preview at the most recent video.
_CHAPTERS = {
    (date(2026, 12, 13), 1): ("CIOuNpIzCME", {1: 24, 2: 203, 3: 378, 4: 570, 5: 769}),
}


def race_video_chapters(day: date | None) -> dict[tuple[int, int], tuple[str, str]]:
    return {
        (meet, number): (f"https://youtu.be/{video}?t={seconds}",
                         f"{seconds // 60:02}:{seconds % 60:02}")
        for (race_day, meet), (video, starts) in _CHAPTERS.items() if race_day == day
        for number, seconds in starts.items()
    }

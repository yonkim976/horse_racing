"""Published horse documentaries, newest episode first."""

from dataclasses import dataclass


@dataclass(frozen=True)
class HorseStory:
    slug: str
    episode: int
    horse_id: str
    name: str
    title: str
    summary: str
    video_id: str
    duration: str
    chapters: tuple[tuple[int, str], ...]

    @property
    def href(self) -> str:
        return f"/stories/{self.slug}"

    @property
    def video_url(self) -> str:
        return f"https://youtu.be/{self.video_id}"


HORSE_STORIES = (
    HorseStory(
        slug="gangpungma",
        episode=1,
        horse_id="0045769",
        name="강풍마",
        title="강풍마, 바람은 뒤에서 불었다",
        summary="1,400m도 버겁다던 말이 서울 2,300m 그랑프리의 결승선을 가장 먼저 넘기까지.",
        video_id="fvSlb1mKl8c",
        duration="6분 47초",
        chapters=(
            (0, "비가 오던 그날"),
            (22, "어미를 기억한 조교사"),
            (58, "첫 출발선까지"),
            (88, "1,400m가 버겁다던 말"),
            (137, "첫 대통령배와 우승까지의 343일"),
            (190, "마주가 바뀐 여름과 두 번의 준우승"),
            (234, "KRA컵 클래식과 대통령배"),
            (290, "두 기수, 한 직선"),
            (362, "강풍마의 다음 출발선"),
        ),
    ),
)

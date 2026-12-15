"""Display coordinates traced from KRA's Seoul Racing Track plan (not metres).

The open rail ends matter: at 2C runners can enter the outer backstretch,
and at 4C the inside route merges smoothly into the shared finish straight.
"""

from horse_racing.web.seoul_metric import gate_label_dx, metric_route

PLAN_URL = "https://race.kra.co.kr/images/sub/seoul_racemap02.jpg"
GUIDE_URL = "https://race.kra.co.kr/chulmainfo/RacingcourseStructure.do?Act=02&Sub=11&meet=1"

SURFACE = (
    "M 234 30 L 250 53 L 131 124 C 71 160 49 234 62 300 "
    "C 70 205 129 139 211 139 H 715 V 162 H 680 "
    "C 727 198 747 260 750 322 L 756 358 L 729 362 L 727 352 "
    "C 705 392 655 434 593 434 H 54 V 408 H 122 "
    "C 45 356 19 292 34 227 C 46 152 88 112 136 84 Z"
)
FIELD = (
    "M 212 190 H 590 C 648 190 690 231 690 285 "
    "C 690 341 650 378 590 378 H 213 C 156 378 119 338 119 285 "
    "C 119 232 157 190 212 190 Z"
)
RAILS = [
    "M 595 164 H 213 C 139 164 89 218 89 285 C 89 325 109 358 141 378",
    "M 212 405 H 590 C 669 405 722 351 722 287 C 722 238 698 204 661 181",
]


def build_seoul_diagram(distance: int) -> dict:
    variants = []

    def add(d, start, label, description):
        metric = metric_route(d, *start)
        variants.append(
            dict(
                distance=d,
                start_x=start[0],
                start_y=start[1],
                gate_dx=gate_label_dx(*start, metric["markers"]),
                path=metric.pop("path"),
                merge=metric.pop("merge"),
                label=label,
                description=description,
                selected=d == distance,
                metric=metric,
            )
        )

    add(
        1000,
        (234, 43),
        "1,000m 연장주로",
        "10시 방향 연장주로에서 출발해 4코너 쪽으로 진입합니다.",
    )
    for d, x in ((1200, 516), (1300, 598), (1400, 684)):
        add(
            d,
            (x, 151),
            "뒤쪽 직선 · 외주로",
            "뒤쪽 직선에서 출발해 3·4코너를 돌아 결승으로 향합니다.",
        )
    add(
        1600,
        (741, 345),
        "1코너 쪽 보조 출발부",
        "오른쪽 곡선의 보조 출발부에서 2코너 쪽으로 진입합니다.",
    )
    for d, x in ((1700, 468), (1800, 383), (1900, 296)):
        add(
            d,
            (x, 392),
            "내주로 출발 · 내주로 진행",
            "관람대 앞에서 출발해 내주로를 돌고 결승 직선으로 합류합니다.",
        )
    add(
        2000,
        (296, 392),
        "내주로 출발 → 2코너 외주로",
        "1,900m와 같은 출발부를 사용하며 2코너에서 외주로로 나갑니다.",
    )
    add(
        2300,
        (122, 418),
        "관람대 앞 연장부 · 외주로",
        "7시 방향 연장부에서 출발해 외주로를 돌아 결승에 도착합니다.",
    )
    selected = next((v for v in variants if v["selected"]), None)
    return dict(
        surface=SURFACE,
        field=FIELD,
        rails=RAILS,
        # 2C sits right of the 1,400m chute so backstretch gate labels stay clear.
        corners=[
            dict(label="3코너 구역", x=202, y=123),
            dict(label="2코너 구역", x=757, y=128),
            dict(label="1코너 구역", x=624, y=459),
            dict(label="4코너 구역", x=202, y=459),
        ],
        variants=variants,
        selected=selected,
        plan_url=PLAN_URL,
        guide_url=GUIDE_URL,
    )

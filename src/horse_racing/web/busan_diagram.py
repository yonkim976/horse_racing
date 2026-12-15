"""Busan plan reconstruction. Coordinates are schematic, not surveyed timing lines.

KRA busan_racemap02.jpg: inner 325+405+325+405=1460m,
outer 500+504+500+504=2008m; finish 40m before right tangent.
The 1800/1900 common gate uses different left turns (99m difference).
Gate offsets absorb rounding in the published plan; do not rewrite race times.
"""

from itertools import pairwise
from math import dist

from horse_racing.web.seoul_metric import at, calibrate, gate_label_dx, merge_marker, sample, span

DISTANCES = (1000, 1200, 1300, 1400, 1500, 1600, 1800, 1900, 2000, 2200)
PLAN_URL = "https://race.kra.co.kr/images/sub/busan_racemap02.jpg"
GUIDE_URL = "https://race.kra.co.kr/chulmainfo/RacingcourseStructure.do?Act=02&Sub=10&meet=3"


def timing_points(distance):
    return {
        "S1F": 200,
        **{
            f"G{n}F": distance - n * 200
            for n in (8, 6, 4, 3, 2, 1)
            if 0 < distance - n * 200 < distance
        },
        "FIN": distance,
    }


# Image-space landmarks traced from the dimension plan. Separate gate anchors
# from metre calibration: a gate must not move when a segment length is corrected.
STARTS = {
    1000: (228, 114),
    1200: (356, 170),
    1300: (424, 170),
    1400: (492, 170),
    1500: (560, 170),
    1600: (628, 170),
    1800: (318, 372),
    1900: (318, 372),
    2000: (250, 372),
    2200: (395, 390),
}
LEFT = "M 225 170 C 151 170 108 220 108 280 C 108 342 155 390 225 390"
INNER_LEFT = "C 166 192 130 230 130 280 C 130 322 155.8 342 190 360"
# Split the existing inner bend at t=.78. At this point its tangent leads
# directly through the opening, before the inner lane turns horizontal.
RIGHT_FORK = "489.512 197.241"
RIGHT = f"M 450 372 C 515 372 555 333 555 280 C 555 241 531.272 209.301 {RIGHT_FORK}"
RIGHT_TANGENT = "C 477.733 193.839 464.52 192 450 192"
TOP_MERGE_X, TOP_MERGE_Y = 385, 170
BOTTOM_MERGE_X, BOTTOM_MERGE_Y = 260, 390
# Straight tangent runs with a short horizontal landing. The same paths
# paint the sand, carry the distance markers and define the zoom targets.
TOP_MERGE = f"M {RIGHT_FORK} L 405.37 172.94 Q 395.18 170 {TOP_MERGE_X} {TOP_MERGE_Y}"
BOTTOM_MERGE = f"M 190 360 L 235.6 384 Q 247 390 {BOTTOM_MERGE_X} {BOTTOM_MERGE_Y}"

_right_approach_length = sum(dist(a, b) for a, b in pairwise(sample(RIGHT)))
_right_tangent_length = sum(
    dist(a, b) for a, b in pairwise(sample(f"M {RIGHT_FORK} {RIGHT_TANGENT}"))
)
# Keep the metre scale on the 1C–2C approach identical for both branches.
RIGHT_APPROACH_M = 405 * _right_approach_length / (_right_approach_length + _right_tangent_length)


def route_pieces(d):
    x, y = STARTS[d]
    if d == 1000:
        return [
            (182, f"M {x} {y} L 156 197"),
            (358, "M 156 197 C 126 223 108 249 108 280 C 108 342 155 390 225 390"),
            (460, "M 225 390 H 525"),
        ]
    if d <= 1600:
        return [(d - 964, f"M {x} {y} H 225"), (504, LEFT), (460, "M 225 390 H 525")]
    if d in (1800, 1900, 2000):
        inner = d == 1800
        # Include the bypassed portion of each straight in its own transfer.
        # This preserves the scale of the shared straights and the corner arcs.
        back_transfer = (450 - TOP_MERGE_X) / (450 - 225) * 325
        home_transfer = (BOTTOM_MERGE_X - 225) / (525 - 225) * 460
        turn_m = 405 if inner else 504
        approach = [
            (d - 405 - 325 - turn_m - 460, f"M {x} {y} H 450"),
            (RIGHT_APPROACH_M, RIGHT),
        ]
        if inner:
            return [
                *approach,
                (405 - RIGHT_APPROACH_M, f"M {RIGHT_FORK} {RIGHT_TANGENT}"),
                (325, "M 450 192 H 225"),
                (turn_m, f"M 225 192 {INNER_LEFT}"),
                (home_transfer, BOTTOM_MERGE),
                (460 - home_transfer, f"M {BOTTOM_MERGE_X} {BOTTOM_MERGE_Y} H 525"),
            ]
        return [
            *approach,
            (405 - RIGHT_APPROACH_M + back_transfer, TOP_MERGE),
            (325 - back_transfer, f"M {TOP_MERGE_X} {TOP_MERGE_Y} H 225"),
            (turn_m, LEFT),
            (460, "M 225 390 H 525"),
        ]
    return [
        (232, f"M {x} {y} H 565"),
        (504, "M 565 390 C 644 390 694 342 694 280 C 694 219 644 170 565 170"),
        (500, "M 565 170 H 225"),
        (504, LEFT),
        (460, "M 225 390 H 525"),
    ]


def build_busan_diagram(distance):
    variants = []
    for d in DISTANCES:
        pieces = route_pieces(d)
        points = calibrate(pieces)
        positions = timing_points(d)
        markers = []
        for metre in sorted(set(positions.values()) - {d}):
            codes = [c for c, m in positions.items() if m == metre]
            x, y = at(points, metre)
            # Keep the upper transfer clear, and separate the first pass
            # over the line in the 2,200 m race from the finish label.
            above = (codes == ["G6F"] and d in (1900, 2000)) or (codes == ["S1F"] and d == 2200)
            centered = above or y >= 365
            markers.append(
                dict(
                    code=codes[0],
                    aliases=codes,
                    elapsed=metre,
                    remaining=d - metre,
                    x=round(x, 2),
                    y=round(y, 2),
                    label_x=0 if centered else 23,
                    label_y=-20 if above or 365 <= y < 384 else 28 if centered else 5,
                    label_anchor="middle" if centered else "start",
                    action={"S1F": "early", "G3F": "600", "G1F": "200"}.get(codes[0], codes[0]),
                )
            )
        boundaries = sorted({0, *positions.values()})
        metric = dict(
            total=round(sum(m for m, _ in pieces), 6),
            markers=markers,
            early=span(points, 0, 200),
            closing600=span(points, d - 600, d),
            closing400=span(points, d - 600, d - 200),
            closing200=span(points, d - 200, d),
            reference_points=positions,
            intervals=[
                dict(start=a, end=b, path=span(points, a, b))
                for a in boundaries
                for b in boundaries
                if a < b
            ],
        )
        x, y = at(points, 0)
        merge = None
        if d == 1000:
            label = "연장주로 출발"
            description = "3코너 쪽 연장주로에서 출발해 3·4코너를 돌아 결승직선으로 향합니다."
        elif d <= 1600:
            label = "뒤쪽 직선 출발"
            description = "뒤쪽 직선에서 출발해 바깥쪽 3·4코너를 돌아 결승직선으로 향합니다."
        elif d == 1800:
            label = "내주로 출발 · 안쪽 곡선"
            description = "내주로의 1·2코너와 3·4코너를 돈 뒤 4코너에서 결승직선에 합류합니다."
            merge = merge_marker(BOTTOM_MERGE, "4코너 결승직선 합류")
        elif d in (1900, 2000):
            label = "내주로 출발 · 2코너 외주로 합류"
            description = "내주로에서 1·2코너를 돌다가 2코너에서 외주로 뒤쪽 직선에 합류합니다."
            merge = merge_marker(TOP_MERGE, "2코너 외주로 합류")
        else:
            label = "외주로 출발"
            description = "외주로 결승직선에서 출발해 1·2코너와 3·4코너를 지나 결승으로 향합니다."
        if d in (1500, 1900):
            description += " 과거 시행 거리입니다."
        variants.append(
            dict(
                distance=d,
                start_x=x,
                start_y=y,
                gate_dx=gate_label_dx(x, y, markers),
                path=span(points, 0, d),
                label=label,
                description=description,
                selected=d == distance,
                merge=merge,
                metric=metric,
            )
        )
    return dict(
        # Outer boundary, including both chute mouths. The interior is a
        # separate green island; it must not be painted as one wide sand lane.
        surface=(
            "M 214 94 L 244 114 L 201 160 H 658 V 180 H 629 "
            "C 675 203 704 240 704 280 C 704 348 649 402 565 402 "
            "H 116 V 380 H 162 C 120 358 97 323 97 280 "
            "C 97 240 113 209 139 181 Z"
        ),
        field=(
            "M 225 181 H 565 C 638 181 683 226 683 280 "
            "C 683 336 638 379 565 379 H 225 C 161 379 119 337 119 280 "
            "C 119 225 161 181 225 181 Z"
        ),
        inner_lane=(
            f"M 225 372 H 450 {RIGHT.removeprefix('M 450 372 ')} "
            f"{RIGHT_TANGENT} H 225 {INNER_LEFT}"
        ),
        connectors=f"{TOP_MERGE} {BOTTOM_MERGE}",
        # End the upper rail to the right of the full transfer band.
        field_edge="M 477 181 H 565 C 638 181 683 226 683 280 C 683 336 638 379 565 379 H 450",
        training=(
            "M 225 222 H 450 C 491 222 520 246 520 280 "
            "C 520 317 491 341 450 341 H 225 C 182 341 155 317 155 280 "
            "C 155 246 182 222 225 222 Z"
        ),
        rails=[],
        corners=[
            dict(label="3코너 구역", x=265, y=143),
            dict(label="2코너 구역", x=700, y=143),
            dict(label="1코너 구역", x=576, y=431),
            dict(label="4코너 구역", x=155, y=431),
        ],
        variants=variants,
        selected=next((v for v in variants if v["selected"]), None),
        plan_url=PLAN_URL,
        guide_url=GUIDE_URL,
    )

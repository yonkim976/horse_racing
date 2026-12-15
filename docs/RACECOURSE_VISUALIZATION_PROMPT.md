# 마필로그 경주로 도면과 거리별 기록

2026년 12월 15일 `origin/main`의 `05b4d5e7` 기준이다. [마필로그 홈페이지 현황](MAPILOG_SITE_AUDIT.md)

## 경마장별 도면

홈페이지에서 거리 하나를 고르면 해당 경주의 출발점, 진행 경로, 결승선이 강조된다. 아래 SVG는 홈페이지와 같은 경로 데이터에서 지원 거리 전체를 뽑아 한 장에 모은 도면이다. 도면 좌표는 공식 평면도에서 재구성한 화면 표시용 개략 위치다.

| 경마장 | 홈페이지 도면 지원 거리(m) | 도면과 원천 |
|---|---|---|
| 서울 · `seoul` · `1` | 1,000 · 1,200 · 1,300 · 1,400 · 1,600 · 1,700 · 1,800 · 1,900 · 2,000 · 2,300 | [홈페이지](https://mapilog.xyz/racecourses/seoul/course) · [10개 거리 SVG](design/courses/seoul.svg) · [KRA 평면도](https://race.kra.co.kr/images/sub/seoul_racemap02.jpg) |
| 부산경남 · `busan` · `3` | 1,000 · 1,200 · 1,300 · 1,400 · 1,500 · 1,600 · 1,800 · 1,900 · 2,000 · 2,200 | [홈페이지](https://mapilog.xyz/racecourses/busan/course) · [10개 거리 SVG](design/courses/busan.svg) · [KRA 평면도](https://race.kra.co.kr/images/sub/busan_racemap02.jpg) |
| 제주 · `jeju` · `2` | 800 · 900 · 1,000 · 1,110 · 1,200 · 1,300 · 1,400 · 1,610 | [홈페이지](https://mapilog.xyz/racecourses/jeju/course) · [8개 거리 SVG](design/courses/jeju.svg) · [KRA 평면도](https://race.kra.co.kr/images/sub/jeju_racemap02.jpg) |
| 영천 · `yeongcheon` · `4` | 1,000 · 1,200 · 1,300 · 1,400 · 1,600 · 1,800 · 1,900 · 2,000 | [홈페이지](https://mapilog.xyz/racecourses/yeongcheon/course) · [8개 거리 SVG](design/courses/yeongcheon.svg) · [KRA 평면도](https://race.kra.co.kr/images/sub/yeongcheon_racemap05.jpg) |

- **서울** — 1,000m는 연장주로에서 출발한다. 1,900m와 2,000m는 출발부를 공유하고 2,000m는 2코너에서 외주로로 합류한다. 코너 이름은 구역을 표시하고, 통과 지점은 별도 표식으로 표시한다. [서울 도면](../src/horse_racing/web/seoul_diagram.py) · [거리 보정](../src/horse_racing/web/seoul_metric.py)
- **부산경남** — 1,500m와 1,900m는 과거 시행 거리로 표시한다. 1,800m·1,900m는 출발부가 같고, 1,900m·2,000m는 2코너에서 외주로에 합류한다. 경로 보정은 평면도의 내주로 1,460m와 외주로 2,008m를 사용한다. [부산경남 도면](../src/horse_racing/web/busan_diagram.py)
- **제주** — 단일 주로에서 시계 방향으로 진행한다. 1,610m는 결승선 앞 직선에서 출발해 한 바퀴를 돌며, 1,110m·1,610m의 S1F는 출발 후 210m 지점에 표시한다. [제주 도면과 공통 거리 목록](../src/horse_racing/web/racecourse.py)
- **영천** — 반시계 방향으로 진행한다. 1,000m, 1,300m·1,400m, 1,600m의 연장부를 거리별로 구분한다. 1,800m 이상은 내주로에서 출발해 2코너 개방부를 거쳐 외주로로 합류한다. [영천 도면](../src/horse_racing/web/yeongcheon_diagram.py)

## 화면과 기록을 연결하는 방식

- `/racecourses/{course}/course?distance={m}`은 경주로 구조를 보는 주소다. 거리 선택 없이 열면 서울 1,400m, 부산경남 1,600m, 제주 1,200m, 영천 1,400m가 표시된다. 지원 거리 밖의 값은 오류 응답을 반환한다. [라우트](../src/horse_racing/web/app.py)
- `/racecourses/{course}/distances`와 `/racecourses/{course}/distances/{distance}`는 기록과 조건별 비교를 보는 주소다. 연도·거리·등급, 정규 경주·주행심사를 선택한다. 서울·부산경남 1,200m 정규 경주에는 함수율 기준을 고르는 비교 화면이 있다. 도면 지원 목록과 실제 기록이 있는 거리 목록은 각 화면에서 확인한다. [거리별 분석 화면](../src/horse_racing/web/templates/distance_page.html)
- `/races/{race_id}?tab=course`는 개별 경주의 경주로, `?tab=sections`는 저장된 구간기록이 있는 경주의 구간 화면이다. 개략도의 위치, 통과착순, 출발부터의 누적시간, 구간 주파시간은 서로 다른 정보다. 서울은 3C → G3F → 4C를 구분하며, 부산경남 1,300m는 G6F가 S1F보다 앞선다. 제공 자료에 따라 구간 탭과 시간표가 구성된다. [경주 상세](../src/horse_racing/web/templates/race_detail.html) · [서울·제주 구간 표](../src/horse_racing/web/templates/_section_time_tables.html)

## 검증

2026년 12월 15일 로컬에서 지원 거리 36개의 경주로 페이지가 모두 HTTP 200을 반환했다. SVG 4장의 지원 거리 목록, 주행 경로와 구간, 출발선·결승선 좌표를 페이지 데이터와 대조했고, Chrome에서 각 SVG의 글자가 도면 범위 안에 표시되는 것을 확인했다.

- 각 경마장에서 기본 거리와 전체 도면의 지원 거리를 열어 출발점·방향·결승선·공식 평면도 링크를 대조한다. 공통 출발부를 쓰는 거리의 분기와 주로 합류를 확인한다.
- 거리별 분석 링크에서 선택한 경마장과 거리가 이어지는지, 기록에서 해당 경주를 열었을 때 개략도와 당시 기록이 맞게 연결되는지 확인한다. 구간 탭의 표시 여부를 해당 경주의 자료 유무와 대조한다.
- 좁은 화면과 키보드에서 거리 선택, 도면, 공식 평면도, 거리별 기록 링크가 읽히고 조작되는지 확인한다. 실제 경주에서 말의 위치와 기록 시간은 공식 영상과 성적표에서 확인한다.

```bash
.venv/bin/python -m pytest -q tests/test_racecourse.py tests/test_seoul_diagram.py tests/test_busan_diagram.py tests/test_yeongcheon_diagram.py tests/test_distance_page.py
```

# 원고 JSON

기준은 저장소의 `src/horse_racing/content_document.py`와 `src/horse_racing/web/templates/editorial/detail.html`이다. 예제 파일의 값은 검토용이다. JSON은 UTF-8로 작성하며 문서 전체는 256 KiB 이하다. 임의의 필드, 중복 키, HTML, 빈 문자열은 허용되지 않는다. Markdown 문법은 화면에 문자 그대로 표시된다.

| 필드 | 입력 방법 |
| --- | --- |
| `kind`, `slug` | `guide`는 1~9자리의 양의 정수 문자열로 앞에 0을 붙이지 않는다. `story`, `note`는 소문자 영숫자 단어를 단일 하이픈으로 연결한다. 최대 120자 |
| `title`, `summary` | 각각 120자, 400자 이내의 일반 텍스트 |
| `blocks` | 화면 순서대로 1~60개 |
| `sources` | `{"label":"자료명","url":"HTTPS 주소"}` 배열. 최대 20개, 노트는 1개 이상 |
| `horse` | 마필 이야기에서만 필수. `{"horse_id":"숫자 문자열","name":"공식 마명"}`. ID는 1~30자리로 선행 0 유지 |
| `video` | 마필 이야기는 필수, 길라잡이는 선택, 노트는 사용 불가 |

영상은 `video_id`에 실제 YouTube ID 11자를 넣는다. 선택 필드 `duration_seconds`는 1~86400 범위의 정수다. `chapters`는 `{"seconds":378,"title":"결승 직선"}` 형태로 최대 30개, 0~86399초 안에서 중복 없이 오름차순으로 작성한다. 마지막 시각은 영상 길이보다 짧아야 한다. 6분 18초는 378초다.

## 블록의 type과 나머지 필드

| type | 필수 | 선택 |
| --- | --- | --- |
| `heading` | `text` 120자 이내 | |
| `paragraph` | `text` 6000자 이내 | |
| `quote` | `text` 6000자 이내 | `attribution` |
| `image` | `url`, `alt` | `caption` |
| `table` | `headers` 문자열 배열, `rows` 문자열 배열의 배열. 1~10열, 1~50행, 각 행은 헤더와 같은 열 수 | `caption` |
| `race` | `race_id` 마필로그 경주 상세 URL의 양의 정수, `label` | |
| `horse` | `horse_id` 숫자 문자열, `label` | |

표의 숫자도 단위와 함께 문자열로 넣는다. 라벨·표 머리글·인용 출처·챕터 제목은 120자, 표 셀·대체 텍스트·설명은 400자 이내다. 외부 주소는 인증정보가 없는 HTTPS URL로 최대 2048자다. 출처는 공개 가능한 원문 주소를 사용한다. 작성일·검색 메타데이터·대표 이미지·레이아웃은 웹에서 결정하므로 JSON에 넣지 않는다.

## 이관된 글

길라잡이 1~5편, 강풍마 이야기, 서울 1,200m 노트는 기존 전용 화면을 쓴다. DB의 `read --published` 또는 지정한 `read --revision R`을 바탕으로 변경한다. `src/horse_racing/web/data/editorial/{kind}/{slug}.json`은 최초 이관 시점의 대조용 원본이다. 이후 수정의 기준은 DB에 있다.

- `lesson`은 기존 회차, `chapter`, `topic`, `text`, 자료 링크 `reference`를 유지한다. `summary`는 표제 아래 설명이고 `lesson_text` 블록은 `text`를 불러온다. `quiz`의 `question`과 `answer`, `rich_paragraph`의 `segments`와 강조 표시를 보존한다. 표와 다음 편 연결도 확인한다.
- `documentary`는 강풍마의 기존 표지와 회차, 영상 길이·장면 링크, 순위 변화 `finish`, 주요 경주 `milestones`, 관련 링크 `related`, 출처와 재현 고지 `credits`를 확인한다.
- `section-chart`는 기존 `date`, `stat`, `chart`, `section` 본문, 단일 출처와 관련 링크를 사용한다. 구간별 차이는 숫자이며 0 이상 축 최댓값 이하다. 바뀐 수치는 요약·표시값·막대·설명까지 대조한다.

위 원고는 변경 요청에 포함되지 않은 필드와 블록을 보존한다. 일반 글 양식으로 다시 작성하면 전용 디자인과 기능이 사라진다. 새 주소에는 이관 전용 `layout`을 복사하지 않는다.

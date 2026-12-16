# 마필로그 AI 콘텐츠 원고 관리

이 도구는 원고 검증, 미리보기, 버전별 초안과 발행 상태를 관리합니다. 홈페이지는 DB 공개본을 읽으며 지원하는 형식의 글은 웹 서버를 재배포하지 않고 발행할 수 있습니다. 새 디자인이나 새 블록 유형에는 웹 코드 변경이 필요합니다.

4단계 콘텐츠 제작·발행에는 [마필로그 콘텐츠 제작·발행 스킬](../.agents/skills/mapilog-editorial-publisher/SKILL.md)을 사용합니다. 원고 작성과 출처 검토, 실제 본문 모양 미리보기, DB 저장·공개·복원과 화면 확인 절차가 담겨 있습니다. 5단계에서 기존 글 7개를 전용 화면을 유지한 채 DB로 이관했습니다.

## 기존 글 이관 현황과 수정 기준

2026-12-16 기준 운영 DB에 길라잡이 1~5편, 강풍마 이야기, 서울 1,200m 노트가 모두 공개 리비전 1로 이관되었습니다. 최초 이관 직후 각 상태의 `version`은 2였습니다. PC·모바일의 목록과 상세 20개 화면을 비교해 이관 전후 동일함을 확인했습니다. 이 숫자는 당시 기록이므로 이후 작업에서는 현재 상태를 다시 조회합니다.

이관 글은 각각 `lesson`, `documentary`, `section-chart` 전용 `layout`과 원래 템플릿을 사용합니다. 퀴즈, 표, 영상 장면, 차트 등 기존 구성과 수정하지 않는 필드를 보존하세요. [이관된 글의 원고 규칙](../.agents/skills/mapilog-editorial-publisher/references/document.md#이관된-글)과 [발행 절차](../.agents/skills/mapilog-editorial-publisher/references/publishing.md)를 따릅니다. 기존 공개본은 대상 DB에서 `read KIND SLUG --published`로 읽고, `status`의 실제 `version`을 확인해 수정합니다. 공개 리비전 번호와 상태 `version`은 서로 다릅니다.

`src/horse_racing/web/data/editorial/{guide,story,note}/*.json`은 최초 이관 당시의 대조 자료입니다. 이 파일을 수정하거나 배포해도 이미 DB에 저장된 운영 원고는 바뀌지 않습니다. 운영 원고를 변경하려면 현재 공개본을 기준으로 검토한 새 초안을 저장하고 지정한 리비전을 발행해야 합니다.

## 원고 확인

저장소 루트에서 실행합니다. 검증과 미리보기에는 데이터베이스가 필요하지 않습니다.

```sh
mkdir -p tmp
PYTHONPATH=src .venv/bin/python -m horse_racing.content_cli validate examples/editorial/guide.json
PYTHONPATH=src .venv/bin/python -m horse_racing.content_cli preview examples/editorial/guide.json --output tmp/guide-preview.html
```

미리보기 파일은 새 경로를 지정하세요. 브라우저에서 열어 원고, 블록, 링크 주소와 영상 챕터를 확인합니다. 링크와 이미지 주소는 안전하게 텍스트로 표시됩니다. 예제는 형식 확인용이며 실제 발행용 콘텐츠가 아닙니다. 작성한 원고의 사실관계, 영상 정보와 출처를 직접 확인하세요. 특히 예제의 주소와 영상 ID는 실제 자료가 아닙니다.

## 로컬 초안 및 상태 관리

데이터베이스를 사용하는 명령은 대상 지정이 필수입니다. 다음은 새 로컬 SQLite 데이터베이스와 예제 원고를 사용하는 예시입니다. 실제 원고에서는 `kind`와 `slug` 값을 사용하세요.

```sh
PYTHONPATH=src .venv/bin/python -m horse_racing.content_cli --sqlite tmp/editorial.sqlite3 draft examples/editorial/guide.json --expected-version 0
PYTHONPATH=src .venv/bin/python -m horse_racing.content_cli --sqlite tmp/editorial.sqlite3 status guide 999999999
PYTHONPATH=src .venv/bin/python -m horse_racing.content_cli --sqlite tmp/editorial.sqlite3 read guide 999999999 --revision 1
```

새 원고는 기대 버전 `0`으로 시작합니다. 기존 원고를 변경할 때는 `status`에서 현재 버전을 확인해 `--expected-version`에 지정하세요. 다른 변경으로 버전이 달라지면 상태를 다시 확인하고 내용을 검토한 뒤 재시도합니다. `--revision`은 확인할 초안의 리비전 번호입니다.

원고와 출처 검증을 마치고 사용자가 명시적으로 발행을 지시한 경우에만 해당 리비전을 발행합니다. 아래는 로컬 테스트 형식이며, `M`은 상태에서 확인한 현재 버전입니다.

```sh
PYTHONPATH=src .venv/bin/python -m horse_racing.content_cli --sqlite tmp/editorial.sqlite3 publish KIND SLUG --revision 1 --expected-version M --confirm KIND/SLUG
PYTHONPATH=src .venv/bin/python -m horse_racing.content_cli --sqlite tmp/editorial.sqlite3 read KIND SLUG --published
PYTHONPATH=src .venv/bin/python -m horse_racing.content_cli --sqlite tmp/editorial.sqlite3 unpublish KIND SLUG --expected-version M --confirm KIND/SLUG
```

발행이나 발행 취소 전에는 매번 `status`로 현재 버전을 확인하고 `M`을 바꾸세요. `--confirm`에는 대상의 종류와 슬러그를 슬래시로 연결해 정확히 입력합니다. 발행 취소도 대상과 현재 상태를 확인한 뒤 명시적인 지시에 따라 실행합니다.

## 운영 대상

운영 데이터베이스는 `--production`으로 선택하며, 전용 `mapilog_content_writer` 계정의 연결 정보를 `HORSE_RACING_CONTENT_WRITER_DATABASE_URL` 환경변수 또는 `.env.content`에 설정합니다. 운영 연결 정보는 저장소에 커밋하거나 문서와 명령 예시에 넣지 마세요. 운영 발행은 검토와 출처 확인을 마치고 명시적인 발행 지시를 받은 뒤에만 진행합니다.

## 발행과 복구 절차

현재 개발 가상환경에서는 `.venv/bin/mapilog-content`로도 실행할 수 있습니다. 예를 들어 아래 명령은 앞에서 만든 로컬 초안의 첫 버전을 공개 대상으로 지정한 뒤 공개를 해제합니다. 상태가 바뀔 때마다 `version`이 올라갑니다. 초안 내용이 동일한 재시도는 새 리비전을 만들지 않습니다.

```sh
.venv/bin/mapilog-content --sqlite tmp/editorial.sqlite3 publish guide 999999999 --revision 1 --expected-version 1 --confirm guide/999999999
.venv/bin/mapilog-content --sqlite tmp/editorial.sqlite3 read guide 999999999 --published
.venv/bin/mapilog-content --sqlite tmp/editorial.sqlite3 unpublish guide 999999999 --expected-version 2 --confirm guide/999999999
```

- 새 초안을 만든 뒤에도 기존 공개 버전은 유지됩니다. 수정된 글은 `read --revision`으로 검토한 뒤 해당 리비전 번호를 지정합니다. 이전 버전을 복원할 때도 같은 방법으로 해당 번호를 다시 발행합니다. 발행 취소 후에도 원고 이력은 남습니다.
- `guide`는 회차를 나타내는 양의 정수 문자열을 사용합니다. `story`는 마필 정보와 YouTube 영상 ID, `note`는 최소 하나의 HTTPS 출처를 포함합니다. 이 도구는 원고 형식을 검증합니다. 실제 마필·경주 일치 여부와 출처의 신뢰성, 저작권은 발행 전 별도 검토합니다.
- 운영 연결은 PostgreSQL 서버의 인증서와 호스트명을 확인하는 `verify-full`을 강제합니다. 이 Mac의 `.env.content`에는 전용 접속 정보와 운영 웹 서버에서 사용하는 Supabase 루트 인증서의 로컬 경로가 들어 있습니다. 인증서를 교체하거나 개발 환경을 옮기면 `sslrootcert` 경로와 파일 권한을 확인합니다. 일반 수집용 계정으로 대체하지 않습니다.
- 운영 테이블은 Supabase 마이그레이션 `20261216104625`, `20261216104959`로 생성했습니다. 원고 이력 테이블은 발행 계정도 기존 행을 수정하거나 삭제할 수 없습니다.

## 홈페이지 연결과 확인

| 종류 | 상세 주소 | 추가 노출 위치 |
| --- | --- | --- |
| 길라잡이 `guide` | `/racing-guide/{회차}` | 길라잡이 목록, 홈 최근 회차 |
| 마필 이야기 `story` | `/stories/{slug}` | 마필 이야기 목록, 홈, 연결된 마필 상세 |
| 마필로그 노트 `note` | `/racing-data/{slug}` | 노트 목록, 홈, 분석글 목록 |

로컬에서는 예제 초안을 SQLite에 발행한 상태에서 다음 명령을 실행합니다. 경주 데이터에는 평소 쓰는 로컬 웹 설정이 적용됩니다. 예제를 발행 해제했다면 현재 버전을 확인하고 로컬 DB에 다시 발행합니다.

```sh
PYTHONPATH=src MAPILOG_EDITORIAL_SQLITE_PATH=tmp/editorial.sqlite3 .venv/bin/uvicorn horse_racing.web.app:app --host 127.0.0.1 --port 8000
```

운영에서는 `MAPILOG_EDITORIAL_ENABLED=1`을 사용합니다. 웹 DB 연결의 읽기 전용 트랜잭션에서만 `SET LOCAL ROLE mapilog_content_reader`를 적용합니다. 이 역할을 사용할 수 있는 기존 연결이 필요합니다. 웹에 발행 계정이나 로컬 SQLite 경로를 설정하지 않습니다. 프로세스가 첫 공개 조회를 완료하면 `editorial_reader_ready`를 한 번 기록합니다. `Editorial catalog query failed`가 나오면 역할과 연결 상태를 확인합니다.

- 원고 작성일은 공개 리비전이 생성된 한국 날짜입니다. 새 초안을 저장해도 공개본은 유지됩니다. 외부 영상과 이미지 원본은 링크를 눌러 엽니다.
- 발행 후 상세 주소, 목록, 홈과 `/sitemap.xml`을 확인합니다. 목록과 본문 캐시는 20초이며, 홈 등 응답 캐시와 겹치면 반영까지 약 40초가 걸릴 수 있습니다. 목록과 사이트맵에는 DB의 최신 500건을 포함합니다. 오래된 공개본은 직접 주소로 조회할 수 있습니다.
- 종류와 주소가 같은 DB 공개본이 있으면 기존 글보다 우선합니다. 이관 글을 공개 해제하거나 DB 조회에 장애가 생기면 저장소의 정적 기본 글이 노출됩니다. 신규 글에는 기본 글이 없으므로 공개 해제 시 404가 됩니다.
- 이전 DB 원고를 복구하려면 `status`와 `read --revision R`으로 현재 상태와 복구할 내용을 확인하고, 현재 `version`으로 해당 리비전을 다시 발행합니다. 정적 기본 글로 복구하려면 대상 공개본을 `unpublish`합니다. 전체 DB 표시를 긴급 중단하려면 웹 설정을 `MAPILOG_EDITORIAL_ENABLED=0`으로 변경합니다. 운영 공개·공개 해제·복원은 대상과 명시적 지시를 확인하고 실행합니다.
- 이관 지원 코드보다 오래된 버전을 배포하면 전용 `layout` 원고를 읽거나 표시하지 못할 수 있습니다. 롤백 전 배포 버전의 이관 지원 여부와 공개 상태를 확인하고, 정적 기본 글로 복구할 필요가 있으면 위 절차를 사용하세요.

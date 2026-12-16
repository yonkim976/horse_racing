# 마필로그 저장·발행 절차

저장소 루트에서 실행한다. 운영 설정과 인증서는 [프로젝트 운영 문서](../../../../docs/MAPILOG_AI_CONTENT_PUBLISHING.md)에 있다. 발행에는 기존 `horse_racing.content_cli`만 사용한다. 스킬의 `review.py`는 파일만 검토하며 발행 권한이 없다.

## 대상과 버전

예시의 `KIND SLUG`, `V`, `R`, `SHA`, 파일명은 실제 값으로 바꾼다. 아래 명령의 `--sqlite FILE`은 로컬 전용이다. 운영 DB 작업으로 지정된 경우에만 그 부분을 `--production`으로 바꾼다. 두 대상의 버전이나 리비전을 공유하지 않는다. CLI 실행 파일이 없으면 `PYTHONPATH=src .venv/bin/python -m horse_racing.content_cli`를 사용한다.

```sh
.venv/bin/mapilog-content --sqlite FILE status KIND SLUG
.venv/bin/mapilog-content --sqlite FILE read KIND SLUG --published
.venv/bin/mapilog-content --sqlite FILE read KIND SLUG --revision R
```

- `version`은 상태 변경에 필요한 현재 값 V다. `latest_revision`은 가장 최근에 쓴 원고 번호, `published_revision`은 공개 중인 번호로 비공개이면 null이다. 저장한 새 초안이 자동으로 공개되지는 않는다.
- 신규 원고의 V는 0이다. `status`가 “저장된 원고가 없습니다.”라고 응답한 경우에만 신규로 판단한다. 연결·권한 오류는 별도로 해결한다. SQLite는 경로가 틀리면 빈 DB를 생성할 수 있어 기존 파일 여부부터 확인한다.
- 다음 회차는 홈페이지 목록과 저장소의 기본 회차를 대조한다. 운영 DB 작업이라면 후보 키의 `status`도 확인한다. 공개 목록에는 초안이 없다. 운영에 접속하지 않은 단계에서는 후보 주소라고 표시한다. 원고를 옮길 때 이미 같은 키가 있다면 기존 공개본과 최신 초안 차이를 먼저 확인한다.
- `bundled_title_at_path`가 있으면 해당 주소에 기본 글이 있다. 같은 키로 공개하면 기존 화면 대신 DB 글이 나온다. 단순 교정이라도 기존 차트·퀴즈·표지 등 전용 화면 요소가 사라지는지 설명하고 의도한 전환인지 확인한다. 새 글이라면 기존 주소를 피한다.

## 검토한 원고 저장

검토 폴더의 `document.json`과 검토 당시의 SHA-256을 사용한다. 확인된 승인 대상이 이미 DB에 있으면 새 초안을 만들지 않는다. 운영에 저장하기 전 예제 값과 근거를 점검한다. 자료를 보완해 원고가 바뀌면 새 검토본을 만든다.

```sh
PYTHONPATH=src .venv/bin/python .agents/skills/mapilog-editorial-publisher/scripts/review.py DIR/document.json --expect-sha256 SHA --release-check
.venv/bin/mapilog-content --sqlite FILE draft DIR/document.json --expected-version V
```

첫 명령의 실패 시 다음 명령을 실행하지 않는다. `--release-check`는 저장소의 예제 값 등을 찾는 보조 검사다. 사실·권리·링크 확인은 별도다. 저장 후 상태를 다시 조회한다. 최신 초안과 같은 문서를 재저장하면 이전 V로도 변경 없이 성공할 수 있다.

## 선택한 버전 공개·복원

1. 저장된 리비전 R을 읽어 검토 당시의 SHA-256과 대조한다. 이미 저장된 리비전에서 검토를 시작하는 경우 그 원고부터 검증·미리보기한다. 검토 후 다른 리비전으로 자동 교체하지 않는다.

```sh
set -o pipefail
.venv/bin/mapilog-content --sqlite FILE read KIND SLUG --revision R | PYTHONPATH=src .venv/bin/python .agents/skills/mapilog-editorial-publisher/scripts/review.py - --expect-sha256 SHA --release-check
```

2. 운영 공개·복원은 해당 대상에 대한 명시적 지시와 내용 검토가 모두 완료된 경우에만 실행한다. 직전 `status`의 V와 기존 공개 번호를 기록한다. 같은 R이 이미 공개되어 있으면 재실행할 필요가 없다. 복원은 이전 R을 골라 같은 방식으로 발행한다.

```sh
.venv/bin/mapilog-content --sqlite FILE publish KIND SLUG --revision R --expected-version V --confirm KIND/SLUG
```

3. 공개 해제 요청에만 다음을 사용한다. 직전 공개 번호를 확인하고 현재 V를 넣는다. 원고 이력은 유지된다.

```sh
.venv/bin/mapilog-content --sqlite FILE unpublish KIND SLUG --expected-version V --confirm KIND/SLUG
```

상태 충돌, 검토본 불일치, 불확실한 응답에서는 자동 재시도하지 않는다. `status`와 대상 리비전을 다시 읽어 반영 여부와 변경 주체를 확인한다. 다른 변경이 있으면 덮어쓰지 않는다. 운영 접속 시 전용 계정과 TLS 검증을 유지한다. 비밀 파일을 출력하거나 일반 DB 계정·직접 SQL로 우회하지 않는다.

## 화면 확인

- 실제 레이아웃 검토는 별도 임시 SQLite 파일에만 발행한다. 저장소의 운영 접속 설정을 불러오지 않도록 검토 폴더로 이동해 최소 환경으로 구동한다. `DIR`은 본인이 만든 로컬 검토 폴더다. 이 빈 경주 DB로는 글 상세·목록 위주로 확인한다. 서버는 검토 후 종료한다.

```sh
(
  project="$PWD"
  cd DIR || exit 1
  env -i PATH="$PATH" PYTHONPATH="$project/src" HORSE_RACING_DATABASE_URL=sqlite:///:memory: \
    MAPILOG_EDITORIAL_SQLITE_PATH="$PWD/review.sqlite3" \
    "$project/.venv/bin/python" -m uvicorn horse_racing.web.app:app --host 127.0.0.1 --port 8000 --no-proxy-headers
)
```

- 공개 후 `status`와 `read … --published`로 번호와 원고를 다시 대조한다. 해제 후에는 공개 번호가 null이어야 한다. 운영은 `https://mapilog.xyz`의 해당 상세·목록·사이트맵과 노출 대상인 홈/연관 페이지를 확인한다. 모바일·데스크톱의 제목, 목차, 표, 영상 시점, 마필·경주·출처 링크 및 대표 URL을 확인한다.
- 상세와 목록 캐시는 20초, 일부 응답은 약 40초까지 걸릴 수 있다. 지연 시 캐시가 만료된 뒤 재조회한다. 목록·사이트맵에는 최신 DB 글 500개까지 포함된다. 해제한 신규 글은 404, 기본 글과 겹친 경우는 원래 화면이 정상이다. 홈페이지 결과가 DB와 다르면 발행을 반복하지 말고 확인된 상태와 차이를 보고한다.

# 마필로그 AI 콘텐츠 원고 관리

이 도구는 원고를 검증하고 로컬에서 미리 확인한 뒤 버전별 초안과 발행 상태를 관리합니다. 미리보기는 원고 확인용이며 운영 페이지 디자인은 별도 3단계에서 진행합니다. 웹 연결과 기존 콘텐츠 이관도 다음 단계입니다.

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
- 운영 테이블은 Supabase 마이그레이션 `20261216104625`, `20261216104959`로 생성했습니다. 원고 이력 테이블은 발행 계정도 기존 행을 수정하거나 삭제할 수 없습니다. `mapilog_content_reader`는 현재 발행된 원고만 읽는 역할입니다. 웹 서비스에 이 역할을 부여하는 작업과 페이지 연결은 별도입니다.

# 마필로그 Google 회원 로그인 연결 안내

**2026년 12월 18일 운영 상태**　[운영자 전용 사전 가입 배포](MAPILOG_WEB_RELEASE_2026-12-18.md)에서 실제 Google 가입·로그아웃·재로그인과 03:18 KST 테스트 계정 탈퇴를 확인했다. 탈퇴 후 `accounts`, `sessions`, `policy_consents`, `login_flows`는 각각 0건이었다. 일반 가입과 심층 원고는 비공개다. 회원 앱에는 [동의 기록 테이블](../supabase/migrations/20261217160206_record_mapilog_member_consents.sql)의 INSERT만 허용한다. 일반 공개 전 [국외 처리 관련 검토](MAPILOG_TRANSFER_QUESTIONS_KO.md)를 마친다.

2026년 12월 17일 기준으로 로컬 구현과 격리 검증, 운영 서울 Supabase 회원 DB 구성을 마쳤다. 운영용 Google OAuth 클라이언트와 비밀을 등록했다. 웹 보안 개선을 [운영에 배포](MAPILOG_WEB_RELEASE_2026-12-17.md)했다. 12월 17일 배포 당시 회원 로그인은 꺼져 있었다. 회원 가입은 기본적으로 꺼져 있다. 운영자 Google·Supabase Auth의 신규 가입 설정, 허용 목록과 쿠키는 변경하지 않는다. 일반 회원은 Google OpenID Connect로 직접 인증한다.

## 운영자 전용 사전 가입

운영에서는 일반 가입을 끄고 운영자 전용 모드를 켰다. 사전 테스트는 가입과 탈퇴만 확인하며 심층 원고를 불러오거나 발행하지 않는다.

| 모드 | `MAPILOG_MEMBER_ENABLED` | `MAPILOG_MEMBER_OPERATOR_TEST` |
|---|---|---|
| 가입 닫힘 | 0 | 0 또는 미설정 |
| 운영자 전용 | 0 | 1 |
| 일반 공개 | 1 | 0 또는 미설정 |

- 두 설정을 동시에 켜면 시작을 거부한다. 사전 테스트에는 `MAPILOG_MEMBER_CONTENT_DIR`을 지정하지 않는다. 기존 운영자 HTTPS 설정과 허용 UUID 목록, 전용 웹 조회 역할이 필요하다. 실제 운영은 허용 목록에 한 명이 있다. 테스트는 해당 목록에 따라 동작하므로 추가 전에 범위를 검토한다.
- [동의 기록 테이블](../supabase/migrations/20261217160206_record_mapilog_member_consents.sql)을 먼저 적용하고 회원 앱 INSERT, 공개 역할 차단, RLS와 연쇄 삭제를 검증한다. 운영 웹 전용 서비스 계정에 회원 DB URL, Google ID·비밀, 인증 키·식별 키 5개 Secret의 개별 읽기 권한을 추가하고 각각 버전 1에 고정했다. 기존 CA·원본 보호와 로그 제외를 유지한다. 관리자 DB 접근은 필요하지 않다.
- 테스트 리비전을 준비한 후 가입 시작과 콜백이 함께 도착하도록 한다. 공식 도메인에서 OFF와 테스트 리비전을 섞어 임의 분배하면 인증이 끊길 수 있다. 준비 상태만으로 운영 콜백 성공을 판단하지 않는다. 비로그인 창에서 회원 주소 404와 일반 메뉴 비노출을 확인한다.
- 운영자가 `/admin/articles` 로그인 → 회원가입 테스트 열기 → 처음 가입하거나 동의 갱신하기 → 필수 사항 3개 확인 → 같은 Google 계정 선택 → 회원 설정 → 로그아웃·재로그인 → 테스트 계정 탈퇴 순으로 확인한다. 운영자 인증이 만료되면 관리자 로그인을 다시 한다. 회원 인증 후 10분이 지났으면 탈퇴 전 동일 계정을 재인증한다. 사전 테스트도 실제 Google, Supabase와 통신하고 회원 DB에 기록을 남긴다.
- 서버는 회원 요청마다 Supabase Auth로 운영자 세션과 허용 목록을 확인한다. Google 신원 하나가 명확하게 확인되고 회원 로그인에 사용한 Google 식별자와 일치해야 한다. 일반 계정과 테스트 계정의 식별값·쿠키·세션을 분리한다. 테스트 탈퇴로 기존 분석글, 운영자 계정 또는 같은 Google 계정의 일반 회원 데이터가 삭제되지 않는다.
- 각 사전 테스트 종료 전 테스트 계정·동의·세션 삭제와 기존 운영자 접근을 확인한다. 운영자 전용 모드를 종료할 때는 두 플래그를 끄고 기존 회원 비활성 리비전으로 복귀한다. 테스트 전용으로 연결했던 비밀과 권한을 검토하고 DB 삭제 결과를 확인한다.

## 지금 볼 수 있는 화면

- [부산 8경주 가입 화면](http://127.0.0.1:8765/member/google-preview?slug=2026-12-18-busan-8r)은 Google 버튼이 비활성화된 화면 검토용이다. 실제 계정을 만들 수 없다.
- [부산 8경주 분석글](http://127.0.0.1:8765/articles/2026-12-18-busan-8r#member-analysis)에서는 테스트 계정으로 심층 해설 열람과 로그아웃을 확인할 수 있다.
- 서버를 다시 띄울 때는 저장소 루트에서 `PYTHONPATH=src .venv/bin/python scripts/member_beta_preview.py`를 실행한다.

## 개발용 Google 계정 연결

1. [Google Auth Platform 클라이언트](https://console.cloud.google.com/auth/clients)에서 생성된 개발 전용 프로젝트 `mapilog-auth-dev-509017`을 선택한다. 앱 이름, 지원 이메일, 대상 사용자와 필요한 테스트 사용자를 확인한다. 기존 운영자 클라이언트와 구분되는 **웹 애플리케이션** 유형의 OAuth 클라이언트를 만든다.
2. 개발용 승인된 리디렉션 URI는 `http://127.0.0.1:8766/member/auth/callback` 한 개만 등록한다. 서버가 코드를 교환하므로 별도 JavaScript 인증 SDK를 사용하지 않는다. 요청 범위는 `openid email`이다. [웹 서버 OAuth 안내](https://developers.google.com/identity/protocols/oauth2/web-server) · [Google OIDC](https://developers.google.com/identity/openid-connect/openid-connect)
3. 클라이언트 JSON을 저장소와 동기화·공유 폴더 밖의 본인 전용 위치에 저장한다. 아래 예시는 파일 이름을 `google-member-dev.json`으로 정했다. 클라이언트 보안 비밀이나 파일 내용을 채팅, 문서, 로그, Git에 붙이지 않는다.
4. 개발용 의존성을 설치하고 다음 명령으로 8766 서버를 시작한다. 이미 개발 환경이 최신 상태라면 첫 줄을 생략한다.

```sh
uv sync --locked --group web
PYTHONPATH=src .venv/bin/python scripts/member_beta_preview.py --google-client-file "$HOME/.config/mapilog/google-member-dev.json"
```

[개발용 부산 8경주](http://127.0.0.1:8766/articles/2026-12-18-busan-8r#member-analysis)를 일반 브라우저로 연다. 공개 본문에서 회원 해설을 선택하고 필수 동의, Google 계정 선택, 같은 문단 복귀를 확인한다. 취소와 재시도, 로그아웃, 같은 계정 재로그인, 회원 설정에서 탈퇴도 확인한다. 2026-12-17 실제 Google 계정으로 개발용 로그인과 원래 글 복귀를 확인했다. 상세 결과와 다른 탭 로그아웃 검증 결과는 [출시 체크리스트](MAPILOG_MEMBER_LOGIN_CHECKLIST_KO.md#개발-환경-직접-확인-2026-12-17)를 따른다. 8766 서버는 개발용 Google과 실제로 통신한다. 서버 종료 시 임시 SQLite DB와 임시 키가 사라진다. 공용 PC와 다른 로컬 웹 서비스가 실행 중인 브라우저에서는 테스트를 피한다. 쿠키 범위는 포트로 나뉘지 않는다.

## 가입 항목과 정책

마필로그에 직접 입력하는 이름, 전화번호, 이메일 주소, 생년월일, 비밀번호는 없다. 신규 가입과 최신 문안 확인은 기존 `POST /member/auth/google`에서 만 19세 이상 자기확인 `age_confirmed=yes`, 이용약관 동의 `terms=yes`, 회원 개인정보 처리 동의 `accept=yes`를 각각 확인한다. 탈퇴를 위한 동일 계정 재확인에는 새 동의가 필요하지 않다. 연령은 이용자가 자기확인하며 생년월일은 저장하지 않는다. 회원 앱은 확인·동의 버전과 시각을 기록한다. 방문 통계 및 광고 수신과 분리한다. Google에서 받은 이메일 주소로 계정을 연결하지 않으며 이메일 및 토큰을 회원 테이블에 남기지 않는다. Google 계정의 고유 식별자에 서버 전용 키를 적용한 HMAC과 내부 회원번호로 관리한다. 이 값도 보호 대상이다.

12월 18일 첫 운영 리비전은 재로그인에도 세 항목을 다시 확인했다. 두 번째 리비전은 기존 회원용 `POST /member/auth/google/login`을 별도로 제공한다. Google 인증 후 활성 계정에 약관 `2026-12-18-v2`, 개인정보 `2026-12-18-v3`, 연령 확인 `2026-12-18-v1` 조합의 동의가 있을 때 세션을 발급한다. PostgreSQL에서는 회원 앱 역할의 `mapilog_members.has_policy_consent` 호출로 불리언 결과만 확인한다. 최신 조합이 없거나 계정이 새로 가입해야 하면 기존 필수 항목 폼으로 안내한다. [로그인 구현](../src/horse_racing/web/member_login.py) · [문안 버전](../src/horse_racing/web/member_policy.py)

[연령 검토](MAPILOG_MEMBER_AGE_REVIEW_KO.md)와 [개인정보 방침 검토](MAPILOG_MEMBER_PRIVACY_REVIEW_KO.md)를 참고한다. 초기 분석은 승식·마번 조합 없이 경주 전개, 기록과 변수를 설명한다. 공개 전 실제 처리 근거와 국외 처리 고지를 검토한다.

## 운영 준비 기록

- 개발 전용 프로젝트에서 [Google API 서비스 사용자 데이터 정책](https://developers.google.com/terms/api-services-user-data-policy)에 승인 후 동의했다. 앱은 테스트 모드다. 로컬 미리보기는 개발 프로젝트 전용 JSON과 루프백 콜백 한 개만 허용한다.
- 전용 웹 조회 계정으로 39개 테이블의 접근 범위와 편집 공개본 전환을 검증했다. 회원 계정, 인증 사용자, 편집 원본의 직접 읽기는 거부됐다. 로컬 앱에서 이 연결로 홈, 분석글, 이용 안내, 일정, 12월 13일 경주 상세와 분석, 마필 목록, 처리방침, 준비 상태 응답을 확인했다. 12월 18일 배포에서도 같은 조회 전용 역할을 유지한다.
- 회원 데이터 만료 정리 예약의 최근 실행 성공을 확인했다. 가입 화면에서는 선택 통계 안내가 버튼 위에 자동으로 열리지 않으며, 푸터에서 통계 선택을 변경할 수 있다.

- Secret Manager의 `mapilog-member-database-url`, `mapilog-member-secret-hex`, `mapilog-member-subject-key-hex` 버전 1을 생성하고 값을 대조했다. 연결 URL은 기존 읽기 전용 CA 마운트 `/var/run/mapilog-article-ca/supabase-root.crt`가 필요하다. 회원 역할로 호스트 검증을 거쳐 가상 계정과 세션을 생성하고 탈퇴 시 연쇄 삭제를 검증한 후 롤백했다. 회원·세션·진행 기록 잔여 행은 모두 0건이었다. 기존 경주 테이블 SELECT, auth 스키마 사용, 세션 만료 시각 수정 권한이 없음을 확인했다.
- Google Auth Platform에서 기존 외부·프로덕션 상태, 앱 이름 마필로그, 홈페이지와 `https://mapilog.xyz/privacy`, 승인 도메인을 확인했다. 기존 운영자와 개발 클라이언트 설정을 유지하고 `마필로그 회원 로그인 운영용`을 생성했다. 운영 콜백은 `https://mapilog.xyz/member/auth/callback` 하나이며 JavaScript 원본은 비어 있다. `mapilog-member-google-client-id`와 `mapilog-member-google-client-secret` 버전 1을 등록하고 대조했다. 운영 Secret 다섯 개로 앱을 초기화해 PKCE S256, 콜백과 범위를 확인했다. 비로그인 인증 시작 요청이 Google 계정 화면으로 302 응답을 반환했다. 운영 배포 이후 실제 Google 계정으로 가입과 회원 세션 생성을 확인했다.
- **공개 전 환경 분리 확인 (2026-12-17)**. 개발 프로젝트 `mapilog-auth-dev-509017`의 `마필로그 회원 로그인 로컬`로 실제 Google 계정 로그인과 원문 복귀를 검증했고 이 클라이언트를 유지한다. 운영 프로젝트 `mapilog-509017`의 옛 `마필로그 회원 로그인 개발용`은 삭제됐으며 `마필로그 회원 로그인 운영용`과 `Mapilog Article Admin`은 유지된다. 12월 18일 운영자 사전 테스트에서 실제 회원 가입 콜백을 확인했다. 상세 결과는 [출시 체크리스트](MAPILOG_MEMBER_LOGIN_CHECKLIST_KO.md#개발-환경-직접-확인-2026-12-17)를 따른다.
- 최초 등록 절차를 재현해야 하는 경우 `python3 scripts/register_mapilog_member_google_oauth.py <파일>`로 검증하고 `--apply`로 최초 등록한다. 프로젝트, 유일한 운영 콜백, 비어 있는 JavaScript 원본을 확인한다. 이전에 만든 Secret이 있으면 중단한다. 중간 실패 시 두 Secret 및 버전을 확인한 뒤 누락된 항목만 복구한다.
- 배포 전 일반 조회용 역할과 런타임 서비스 계정을 점검한다. 기존 관리자 DB Secret 접근 경로를 차단하고 새 리비전에 필요한 개별 Secret에만 읽기 권한을 적용한다. 수집 작업의 기존 Secret은 변경하지 않는다. 공개 경주 데이터 및 기존 편집·운영자 기능을 무트래픽 리비전에서 비교한다.

## 운영 연결 전 준비

운영자 검토와 배포 승인을 받은 뒤 다음 순서로 진행한다.

- 등록된 회원 운영용 Google 웹 클라이언트를 사용한다. 콜백은 `https://mapilog.xyz/member/auth/callback`만 사용한다. Google 동의 화면과 도메인, 개인정보처리방침, 공개 범위, 검증 상태를 확인한다.
- [회원 DB 마이그레이션](../supabase/migrations/20261217140104_provision_mapilog_members.sql)을 운영 서울 Supabase에 적용했다. 회원 테이블 3개와 전용 `mapilog_member_app` 역할, RLS 3개를 구성했고 Realtime 발행 대상은 0개다. 만료 기록 정리는 pg_cron으로 매시 17분에 예약되어 있으므로 중복 예약하지 않는다. 일반 조회 역할 `mapilog_web_reader`와 Secret `mapilog-web-reader-database-url:1`을 생성했다. 공개 웹 실행 계정을 `mapilog-web-runtime`으로 분리하고 일반 조회와 폴백 모두 `mapilog_web_reader`로 교체했다. [조회 역할 SQL](../supabase/migrations/20261217141549_isolate_public_web_reader.sql) · [검증 SQL](sql/verify_mapilog_web_reader.sql) 회원 스키마는 Data API, Realtime, 공개 reader 및 운영자 writer에서 제외한다. [Supabase RLS 안내](https://supabase.com/docs/guides/database/postgres/row-level-security)
- 기존 회원 전용 로그인 배포 전 운영 DB에 [동의 확인 함수 마이그레이션](../supabase/migrations/20261217192208_check_mapilog_member_policy_consents.sql)을 적용했다. 함수 `EXECUTE`는 `mapilog_member_app`에만 부여하고 동의 테이블은 기존 `INSERT` 권한을 유지한다.
- 아래 설정은 배포 환경과 비밀 저장소로 주입한다. 개발용 JSON은 배포하지 않는다. 인증 서버는 모든 인스턴스에서 동일한 키를 사용한다.

| 환경 변수 | 설정 방법 |
|---|---|
| `HORSE_RACING_WEB_DATABASE_URL` | 운영 회원 기능 활성화 시 `mapilog_web_reader` 연결을 명시적으로 지정. `mapilog-web-reader-database-url:1` 사용 |
| `MAPILOG_MEMBER_ENABLED` | 기본값 0. 운영 검증 및 승인 전까지 유지하고 승인한 리비전에서만 1로 변경 |
| `MAPILOG_MEMBER_GOOGLE_CLIENT_ID` | 회원용 Google 웹 클라이언트 ID |
| `MAPILOG_MEMBER_GOOGLE_CLIENT_SECRET` | 회원용 클라이언트 비밀값 |
| `MAPILOG_MEMBER_SECRET_HEX` | 서버 요청 및 로그인 흐름 검증용 난수 32바이트를 64자리 16진수로 인코딩 |
| `MAPILOG_MEMBER_SUBJECT_KEY_HEX` | 사용자 식별 전용 독립 난수 32바이트. 유실·임의 변경 시 기존 계정과 연결할 수 없으므로 별도 보관과 이전 계획 필요 |
| `MAPILOG_MEMBER_DATABASE_URL` | 전용 `mapilog_member_app` 역할의 `postgresql+psycopg` URL. `sslmode=verify-full` 필수. 신뢰할 CA를 `sslrootcert`로 지정 가능 |
| `MAPILOG_MEMBER_CONTENT_DIR` | 정적 경로 밖의 읽기 전용 절대 경로. 생략하면 계정 기능만 제공. 경주별 디렉터리에 public.json, race_state.json, member.json을 두고 예시 원고는 제외 |

원고는 [입력 형식](../examples/member_beta_demo/README.md)에 따른다. 운영 원고는 `preview_only=false`여야 한다. 공개 원고 목록은 서버 시작 시 읽으며 갱신하려면 새 인스턴스가 필요하다. 회원 본문은 권한 검사 후에만 읽고 출전 상태 및 발행 개정과 대조한다. 공개 주소가 기존 글과 충돌하지 않게 확인한다.

## 운영 점검과 비활성화

- 만료는 요청마다 확인한다. 운영은 매시 17분 pg_cron 예약 작업의 실행 결과와 실패 알림을 확인한다. 로컬에서 전용 DB 연결로 정리 작업을 실행할 때에는 `python -m horse_racing.web.member_runtime`을 사용할 수 있다.
- Cloudflare에서 `/member`와 하위 경로의 캐시를 우회한다. 기존 원본 보호를 유지하며 인증 응답의 `private, no-store`와 콜백의 `no-referrer`를 실제 주소에서 확인한다.
- Docker 기본 실행 명령은 회원 활성화 여부와 관계없이 Uvicorn 접근 로그를 끈다. 운영 Cloud Logging 기본 싱크에 인증 콜백 제외를 적용했고 실제 Google 인증 후 Cloud Run `_Default` 버킷에서 OAuth 제외 기준과 일치하는 보관 로그 0건을 확인했다. 실행 명령을 재정의하면 앱 접근 로그를 다시 확인한다. Cloudflare, 오류 추적 및 로그 내보내기의 처리 범위는 별도로 확인한다. [운영 검증 기록](MAPILOG_WEB_RELEASE_2026-12-18.md)
- 가입이 불가능하거나 캐시·권한 문제가 생기면 회원 기능을 끈 리비전으로 복귀하고 회원 관련 공개 캐시를 제거한다. 기능을 꺼도 DB의 미만료 세션은 남는다. 필요 시 전용 DB에서 별도 승인 후 세션을 폐기한다. 기존 공개 원고·경주 예측과 관리자 접근을 함께 재검증한다.
- [인증 설계](MAPILOG_MEMBER_AUTH_DESIGN_KO.md)와 [출시 체크리스트](MAPILOG_MEMBER_LOGIN_CHECKLIST_KO.md)를 함께 확인한다.

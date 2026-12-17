# 마필로그 무료 회원 베타 인증과 접근 제어 설계

2026년 12월 17일 로컬 기준이다. 부산 8경주 예시와 12월 18일 부산 1~10경주 공통 구조에 적용한다. 서울 Supabase 운영 회원 DB를 구성하고 운영 Google 클라이언트를 등록했다. [웹 보안 배포](MAPILOG_WEB_RELEASE_2026-12-17.md)를 마쳤으며 회원 기능과 심층 원고는 비공개다. 개발 전용 프로젝트 `mapilog-auth-dev-509017`은 생성했고 클라이언트를 등록했다. 새 로컬 클라이언트로 실제 Google 계정 로그인과 원문 복귀를 검증했다. 운영 프로젝트의 옛 개발 클라이언트는 삭제했고 운영 회원 및 관리자 클라이언트는 유지한다. [베타 인수인계](MAPILOG_MEMBER_BETA_HANDOFF_KO.md) · [출시 체크리스트](MAPILOG_MEMBER_LOGIN_CHECKLIST_KO.md) · [Google 회원 설정](MAPILOG_MEMBER_GOOGLE_KO.md) · [연령 검토](MAPILOG_MEMBER_AGE_REVIEW_KO.md) · [개인정보 방침 검토](MAPILOG_MEMBER_PRIVACY_REVIEW_KO.md)

## 운영자·회원·공개 글의 경계

- 운영자는 기존 `/admin`에서 Google과 Supabase Auth를 거쳐 Supabase 사용자 UUID 허용 목록으로 인증한다. 동일한 Google 계정을 쓰더라도 일반 회원 세션은 운영자 권한을 부여하지 않는다. 편집·미리보기·발행의 운영자 쿠키, 인증 설정 및 DB 역할은 독립적으로 관리한다. [운영자 인증](../src/horse_racing/web/article_admin_auth.py) · [운영자 배포 문서](DEPLOYMENT_CLOUD_RUN.md#article-administration)
- 일반 회원 로그인은 별도 Google OAuth 웹 클라이언트로 OpenID Connect를 직접 사용한다. 자체 회원 계정과 세션은 독립 PostgreSQL 연결의 비공개 `mapilog_members` 스키마에 저장한다. 데이터베이스 호스팅에 Supabase를 쓰는 경우에도 회원 인증은 Google에 직접 연결한다. 서버 전용 역할 `mapilog_member_app`에 테이블별 권한을 부여하고 Data API 노출 스키마와 Realtime 발행 대상에서 회원 스키마를 제외한다. [Google OIDC 구현](../src/horse_racing/web/member_google.py) · [회원 DB 구성 SQL](../supabase/migrations/20261217140104_provision_mapilog_members.sql) · [Supabase Data API 보안](https://supabase.com/docs/guides/api/securing-your-api)
- 기존 공개 글 주소, 목록과 출전마 API는 공개 자료를 제공한다. 회원 적용 글의 공개 원고와 준비 상태는 지정한 원고 디렉터리에서 읽고, 심층 원고 파일은 회원 요청을 인가한 뒤 읽는다. 운영 원고 디렉터리는 정적 파일 경로 밖의 비공개 경로에 둔다. [회원 원고 저장소](../src/horse_racing/web/member_files.py) · [회원 접근 코드](../src/horse_racing/web/member_access.py)

## 가입과 열람 흐름

1. 회원 기능을 켜고 발행 조건을 충족한 글에는 ‘무료로 심층 해설 보기’를 표시한다. 미발행·회수·확인 중인 경주는 공개 본문과 ‘상세 해설 준비 중’을 표시한다. 기존 글은 기존 화면을 유지한다.
2. 일반 가입·로그인 폼에는 이름·이메일·전화번호 같은 직접 입력란 없이 만 19세 생일 기준 자기확인과 개인정보 수집 및 이용 동의를 별도로 필수 확인한다. `POST /member/auth/google`은 `age_confirmed=yes`, `accept=yes`, 정확한 Origin, CSRF와 허용된 경주 식별자를 서버에서 확인한다. 동의를 거부해도 공개 글을 읽을 수 있다. 방문 통계는 기존의 별도 선택으로 처리한다. [가입 화면](../src/horse_racing/web/templates/member/login.html) · [로그인 구현](../src/horse_racing/web/member_login.py)
3. 서버는 Google에 `openid email` 범위의 인증 코드 요청을 시작한다. DB에는 `state` 해시, 브라우저 묶음 해시, 복귀 경주 식별자와 10분 만료 시각을 저장한다. HttpOnly 진행 쿠키를 브라우저에 발급하고 PKCE S256 verifier와 nonce는 서버가 시도별로 파생한다. Google에는 배포 호스트의 정확한 마필로그 콜백을 직접 등록한다. [Google OIDC 문서](https://developers.google.com/identity/openid-connect/openid-connect)
4. `GET /member/auth/callback`은 브라우저와 묶인 진행 기록을 원자적으로 한 번만 소비한 뒤 코드를 교환한다. 서버는 Google 공개키로 ID 토큰의 서명과 발급자, 대상, 만료, 발급 시각, nonce를 확인한다. 확인된 Google `sub`의 HMAC으로 활성 회원을 찾거나 생성한다. 성공하면 읽던 글의 `#member-analysis`로 돌아가며, 일반 회원 메뉴에서 시작한 로그인은 회원 설정으로 이동한다. 취소·실패 시 확인할 수 있는 원래 공개 글과 위치를 사용하고, 확인된 복귀 경주가 없으면 분석글 목록으로 보낸다. [Google OIDC 구현](../src/horse_racing/web/member_google.py) · [로그인 구현](../src/horse_racing/web/member_login.py)
5. 운영 브라우저에는 무작위 식별자만 담긴 `__Host-mapilog-member-session`을 발급한다. 쿠키는 `Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`로 설정하고 `Domain`을 생략한다. 서버는 세션 식별자 해시, 내부 회원 UUID, 로그인·만료 시각을 저장한다. 세션은 최대 7일이며 같은 브라우저의 직전 세션은 로그인 완료 시 교체한다. Google 인증 코드는 교환에 한 번 사용하고 Google 토큰은 회원 세션에 보관하지 않는다. [회원 저장소](../src/horse_racing/web/member_store.py)
6. 심층 요청은 활성·미만료 세션과 `free_member` 권한을 확인한 뒤 최신 공개 개정, 출전 상태, 원고 연결과 일치하는 심층 원고만 반환한다. 출전취소·교체로 분석의 전제가 달라지거나 데이터가 불분명하면 준비 상태를 표시한다. 없는 글, 인증 실패, 저장소 장애의 응답에는 심층 본문을 제공하지 않는다. 같은 세션으로 다음 경주를 읽을 수 있다. [회원 접근 코드](../src/horse_racing/web/member_access.py) · [원고 개정 확인](../src/horse_racing/web/member_files.py)
7. 로그아웃은 Origin·CSRF 확인 후 현재 세션을 폐기한다. 탈퇴는 별도 확인과 최근 10분 이내의 로그인을 요구한다. 오래된 세션은 동일 Google 계정을 다시 선택해 확인한다. 재인증은 기존 활성 계정과 세션이 일치할 때만 세션을 교체한다. 최종 탈퇴 시 DB에서 자격을 다시 검사하고, 회원과 모든 세션을 한 트랜잭션으로 삭제한다. 탈퇴와 경합해 삭제된 회원을 이미 확인한 로그인은 거부한다. 탈퇴가 끝난 뒤 유효한 Google 인증이 새로 저장 단계에 도달하면 새 회원으로 가입할 수 있다. [회원 저장소](../src/horse_racing/web/member_store.py) · [회원 접근 코드](../src/horse_racing/web/member_access.py)

## 공개 노출과 캐시

- `/member`와 하위 경로는 앱의 공용 캐시에서 제외하고 `Cache-Control: private, no-store`와 `X-Robots-Tag: noindex, nofollow`를 적용한다. 콜백에는 `Referrer-Policy: no-referrer`를 적용한다. 출시 전 Cloudflare 규칙을 적용하고 원본과 CDN에서 오류·리디렉션을 포함해 응답의 본문과 헤더를 확인한다. [앱 라우팅과 캐시](../src/horse_racing/web/app.py) · [Cloudflare Cache Rules](https://developers.cloudflare.com/cache/how-to/cache-rules/settings/)
- 공개 상세 페이지는 `#member-analysis` 자리에서 같은 출처의 경주별 회원 응답을 별도로 요청한다. 심층 원고는 회원 요청의 서버 렌더링에만 쓴다. 공개 HTML·JSON·출전마 API·검색 색인·공유 메타데이터·정적 번들의 원고 분리를 검증하고, 로그아웃·뒤로 가기·다른 탭 복귀 후 회원 자격을 재확인한다. [회원 응답](../src/horse_racing/web/member_access.py) · [브라우저 처리](../src/horse_racing/web/static/js/member-beta.js)
- 콜백 쿼리, 쿠키·토큰, 회원 ID와 심층 원고를 로그·알림·통계에서 제외한다. 통계에는 동의한 범위에서 허용한 이벤트명, 공개 경주 식별자, 유입 범주만 보낸다. 가입 완료 표시는 신규 회원 세션으로 심층 해설을 성공적으로 표시하는 경로에서 한 번만 소비한다. 운영 로그와 실제 통계 요청은 배포 후 별도로 검증한다. [회원 접근 코드](../src/horse_racing/web/member_access.py) · [기존 통계 동의](../src/horse_racing/web/static/js/analytics-consent.js)

## 로컬 검증과 운영 전 작업

- 화면 프리뷰는 `http://127.0.0.1:8765`에서 가짜 계정, 메모리 SQLite, 8시간 테스트 세션과 부산 8경주 예시 원고를 사용한다. 이 경로는 테스트 전용 진입점에서 실행한다. 회원용 Google 연동의 등록 콜백은 별도 루프백 앱인 `http://127.0.0.1:8766/member/auth/callback`을 쓸 수 있다. 등록 및 실행 절차는 별도 설정 문서를 따른다. [화면 프리뷰](../scripts/member_beta_preview.py) · [Google 회원 설정](MAPILOG_MEMBER_GOOGLE_KO.md)
- 로컬 자동 테스트에서는 Google 응답을 모의로 제공하고 회원 DB를 격리했다. 임시 PostgreSQL에 구성 SQL을 적용해 회원 역할 권한, 일반 API 역할 접근 거부, 동시 가입·탈퇴 경합 및 세션 삭제를 확인했다. 실제 Google 계정의 개발용 루프백 로그인은 확인했으며 상세 결과와 다른 탭 로그아웃 검증 결과는 출시 체크리스트에 기록했다. 운영 Google 콘솔, 운영 구성 로그인, 운영 DB 연결·Cloudflare, 운영 배포 및 실제 원고 공개는 출시 체크리스트에 따라 확인한다. [Google 검증 테스트](../tests/test_member_google.py) · [회원 저장소 테스트](../tests/test_member_store.py) · [출시 체크리스트](MAPILOG_MEMBER_LOGIN_CHECKLIST_KO.md)
- 운영 회원 기능은 명시적으로 켜야 한다. 배포 인스턴스는 공유 DB와 일관된 인증 비밀값을 사용한다. 만료된 진행 기록과 세션은 운영 pg_cron에서 매시 17분 정리하도록 예약했으므로 중복 예약하지 않는다. 일반 조회 역할 `mapilog_web_reader`와 Secret `mapilog-web-reader-database-url:1`을 생성했다. 운영 회원 기능 활성화 시 `HORSE_RACING_WEB_DATABASE_URL`을 명시해야 한다. 공개 웹 실행 계정을 `mapilog-web-runtime`으로 분리하고 일반 조회와 폴백 모두 `mapilog_web_reader`로 교체했다. [조회 역할 SQL](../supabase/migrations/20261217141549_isolate_public_web_reader.sql) · [검증 SQL](sql/verify_mapilog_web_reader.sql) DB 역할·TLS·비밀 저장소·캐시·콜백 확인을 마친 뒤 가입 안내를 열고, 중단할 때는 회원 기능을 끈다. [운영 진입점](../src/horse_racing/web/member_runtime.py) · [Google 회원 설정](MAPILOG_MEMBER_GOOGLE_KO.md)

## 개인정보와 연령

- 앱은 회원 식별, 로그인 유지, 심층 해설 제공과 탈퇴를 위해 Google `sub`의 HMAC, 내부 회원 UUID, 가입 시각과 상태, 세션 해시 및 인증·만료 시각, 단기 로그인 진행 정보를 저장한다. 현재 Google 응답에 이메일 주소가 포함될 수 있으며 앱은 이메일을 계정 연결이나 저장에 사용하지 않는다. 가입·로그인 시 별도 자기확인과 동의를 요청에서 확인하며 생년월일이나 확인·동의의 장기 증적은 저장하지 않는다. 탈퇴를 위한 기존 계정 재확인은 예외다. 보유·파기 기간, 백업과 외부 로그, 권리 요청과 처리 결과를 운영 정책과 공개 안내에 반영한다. [가입 화면](../src/horse_racing/web/templates/member/login.html) · [현 개인정보 안내](../src/horse_racing/web/templates/_public_privacy.html)
- 출시 전 실제 인프라를 기준으로 Google·Cloud Run·Cloudflare 및 PostgreSQL 호스팅에서 처리하는 항목과 주체, 처리·국외 이전 근거, 국가·시점·방법, 보유 기간, 거부 방법과 영향을 검토한다. 회원용 Google 인증과 운영자용 Supabase Auth의 처리 경로를 각각 확인한다. 실제 처리 경로와 필요한 고지·동의 방식에 대한 판단이 확정된 뒤 공개한다. [개인정보 보호법 제28조의8](https://www.law.go.kr/법령/개인정보보호법/제28조의8)
- 만 19세 생일 기준 자기확인은 법정 연령 인증이 아니다. 초기 분석은 승식·마번 조합 없이 경주 전개, 기록과 변수를 설명한다. 공개 전 안내와 실제 처리 경로를 검토한다.

# 마필로그 Google 회원 개인정보처리방침 검토

**2026년 12월 18일 운영 상태**　[운영자 전용 사전 가입 배포](MAPILOG_WEB_RELEASE_2026-12-18.md)에서 실제 Google 가입·로그아웃·재로그인과 03:18 KST 테스트 계정 탈퇴를 확인했다. 탈퇴 후 `accounts`, `sessions`, `policy_consents`, `login_flows`는 각각 0건이었다. 일반 가입과 심층 원고는 비공개다. 회원 앱에는 [동의 기록 테이블](../supabase/migrations/20261217160206_record_mapilog_member_consents.sql)의 INSERT만 허용한다. 일반 공개 전 [국외 처리 관련 검토](MAPILOG_TRANSFER_QUESTIONS_KO.md)를 마친다.

> 운영 DB 확인 결과, 서울 Supabase의 회원 계정·세션·인증 진행 기록에 RLS를 적용했다. 만료 기록은 매시 17분에 삭제하도록 예약하고 최근 실행 성공을 확인했다. 아래의 정리 주기 검토 항목은 실제 작업 성공과 지연 모니터링을 포함한다. 백업, 로그 및 국외 지원 접근은 별도 확인이 필요하다.

2026년 12월 18일 로컬 기준. 작업 트리의 일반 회원용 Google OpenID Connect(OIDC) 구현과 공개 방침 템플릿, 배포 문서 및 공식 자료를 검토했다. 위에서 확인한 DB 및 인증 설정 외에 계약, 백업 사본과 로그 등의 구체적인 처리 범위는 별도 검토 대상이다. 아래 공개 문안의 대괄호는 확인 후 교체할 편집 표시다.

## 공개 전에 확정할 사항

1. **Google에 요청할 최소 권한을 검증한다.** 현재 `openid email` 응답에는 인증에 쓰는 Google 계정 식별자(`sub`) 외에 이메일과 이메일 확인 여부도 들어온다. 현재 앱은 두 이메일 항목을 회원 식별·연결·연락에 사용하지 않으며 회원 DB에 기록하지 않는다. Google에 요청해 서버가 받는 단계도 개인정보 처리다. 최소 수집 의무와 Google OAuth 정책에 따라 이메일 없는 지원 흐름을 우선 검증한다. Google OIDC 문서의 인증 요청 설명은 `openid`에 `email` 또는 `profile`을 덧붙이도록 안내한다. `openid` 단독 지원을 전제하거나 `profile`로 바꿔 더 많은 필드를 요청할 이유는 없다. 지원되는 대안과 실제 수신 항목을 검증해 운영 클라이언트·가입 화면·방침에 같은 내용을 적용한다. 현 범위를 쓰려면 이메일 수신 필요성과 더 적은 처리의 대안을 문서화하고 운영 판단을 확정한다. [개인정보 보호법 제15조·제16조](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1029334879) · [Google OIDC 인증 요청과 토큰](https://developers.google.com/identity/openid-connect/openid-connect) · [Google OAuth 최소 권한 정책](https://developers.google.com/identity/protocols/oauth2/policies)
2. **회원 수집·이용과 경로별 국외 처리를 각각 판단한다.** 회원 가입·로그인 화면에 회원 처리 목적·항목·기간·거부권과 영향을 명시한다. Cloudflare, Cloud Run·Logging, Google 계정 인증, Supabase의 실제 처리를 나눠 수령 주체·역할, 나라·시점·방법, 이용 목적·보유 기간 및 거부 방법과 영향을 각각 확정한다. 서비스 제공에 필요한 국외 위탁·보관에 제28조의8 제1항 제3호를 적용하려면 계약과 필요성 및 사전 공개·고지 요건이 충족되는지 검토한다. 별도 국외 이전 동의가 필요한 경로는 실제 전송 전에 따로 동의받는다. 초기 페이지 로드부터 발생하는 전송에 후속 회원 동의나 방문 통계 동의를 소급 적용할 수 없다. [개인정보 보호법 제28조의8·제28조의11](https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1029334869) · [개인정보위 국외이전 제도](https://www.privacy.go.kr/front/contents/cntntsView.do?contsNo=367)
3. **탈퇴 시 즉시 지우는 것과 정해진 기간에 파기하는 것을 구체화한다.** 운영 DB의 회원·세션 삭제와 임시 인증 기록 정리 주기, 백업·복구 사본, 서비스별 로그, Google 계정 연결을 각각 안내한다. Cloud Run 자동 요청 로그의 URL에는 콜백 쿼리가 들어갈 수 있다. 실제 운영 로그와 전송 경로를 확인하기 전에는 인증 코드·토큰·쿠키가 어디에도 남지 않는다는 문구를 게시할 근거가 없다. [개인정보 보호법 제21조·제30조](https://www.law.go.kr/lsInfoP.do?lsId=011357) · [Cloud Run 로깅](https://docs.cloud.google.com/run/docs/logging) · [Cloud Logging 요청 URL 필드](https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/LogEntry#HttpRequest)

## 코드에서 확인한 처리

| 처리 시점 | 받거나 생성하는 정보와 목적 | 저장과 종료 |
| --- | --- | --- |
| 가입·로그인 화면 | 마필로그가 브라우저를 확인하는 무작위 쿠키·폼 확인값을 생성한다. 신규 가입·최신 문안 확인 요청에서 세 체크값을 검증한다. 기존 회원 로그인은 Google 인증 후 활성 회원과 최신 세 문안 동의를 확인한다. | 화면을 열면 진행 쿠키가 먼저 발급된다. 필수 항목을 확인한 인증이 성공하면 회원번호, 약관·개인정보·연령 확인 버전과 동의 조합의 최초 완료 시각을 기록한다. 기존 회원 전용 로그인은 저장된 동의의 존재만 확인한다. |
| Google 로그인 진행 | 브라우저가 Google 계정 선택 화면으로 이동한다. 콜백에 일회용 인증 코드와 요청 확인값이 오면 마필로그 서버가 Google과 HTTPS로 코드를 교환한다. 서버는 ID 토큰과 기술적 인증값을 검증하고 `sub`를 사용한다. 현재 `email` 권한에는 이메일 주소와 이메일 확인 여부가 포함된다. | 인증 코드·Google 토큰·원본 식별자·이메일은 해당 구현의 회원 테이블에 기록하지 않는다. DB의 진행 기록에는 요청 확인값과 브라우저 연결값의 해시, 복귀할 경주 글 식별자, 만료 시각을 저장한다. 유효한 콜백에서 한 번 소비해 삭제하며, 미사용 기록은 10분 후 무효화한 뒤 정리 작업에서 삭제한다. |
| 무료 회원 계정 | 같은 Google 계정을 확인하고 심층 해설 이용 자격을 제공한다. Google 계정 식별자에 서버 전용 키를 적용한 변환값(HMAC), 내부 회원번호(UUID), 가입 시각, 회원 상태를 관리한다. | 회원 DB에 탈퇴까지 저장한다. HMAC과 회원번호는 계정을 계속 구분하는 값이므로 개인정보 보호 대상으로 관리한다. |
| 회원 로그인 유지 | 내부 회원번호, 로그인 세션 식별자의 해시, 인증·만료 시각, 첫 가입 표시를 관리한다. | 세션은 최대 7일 유효하다. 로그아웃 시 현재 세션을 삭제한다. 탈퇴 성공 시 회원 행과 연결된 모든 세션 및 동의 기록이 삭제된다. 만료 기록의 실제 삭제 시점은 운영 정리 주기에 달려 있다. |
| 브라우저·접속 과정 | 진행 쿠키는 안전한 로그인 요청 확인, 오류 안내 쿠키는 재시도 안내, 세션 쿠키는 로그인 유지에 쓴다. 세션 쿠키 경로는 사이트 전체(`/`)이며, 같은 호스트의 다른 요청에도 함께 전송될 수 있다. | 진행 쿠키 최대 10분, 오류 안내 쿠키 최대 1분, 세션 쿠키 최대 7일. 로그아웃·탈퇴 응답이 현재 브라우저의 세션 쿠키를 지운다. 다른 기기에서는 서버 세션이 삭제돼 기존 쿠키로 접근할 수 없다. |

코드는 첫 가입 시 세션에 표시값을 생성하고, 해당 세션에서 심층 해설을 처음 정상 반환할 때 그 값을 소비한다. 동의된 브라우저의 통계 이벤트에는 가입 완료, 심층 해설 표시 등과 공개 경주 글 식별자가 결합될 수 있다. 이 이벤트는 수집·이용과 국외 이전에 모두 동의했을 때만 앱의 통계 전송 경로로 들어간다. 서버의 첫 가입 표시 생성 자체는 브라우저의 통계 동의와 연동되지 않는다. 출시 범위에서 방문 통계 목적에만 쓰이는 값이라면 그 생성 근거와 필요성을 확인하고, 선택 기능에 맞게 조정하거나 해당 측정을 비활성화한 상태로 출시하는 안을 검토한다. [인증 요청과 콜백](../src/horse_racing/web/member_login.py#L150) · [Google 토큰 검증](../src/horse_racing/web/member_google.py#L51) · [회원 DB와 삭제](../src/horse_racing/web/member_store.py#L38) · [가입 완료 표시](../src/horse_racing/web/member_access.py#L160) · [방문 통계 동의와 이벤트](../src/horse_racing/web/static/js/analytics-consent.js)

## 위탁과 국외 이전을 판단할 경로

| 경로 | 확인 가능한 내용 | 운영 확정 사항 |
| --- | --- | --- |
| 기기 → Google 계정 선택 화면 | 로그인 선택 시 Google에 직접 연결한다. Google이 계정과 기기·접속 정보를 자기 서비스에서 직접 처리하는 부분은 Google의 방침에 따른다. 개인정보위는 국외 사업자가 이용자에게서 직접 수집하는 경우와 국내 처리자가 이미 받은 정보를 국외로 이전하는 경우를 구분한다. | 적용되는 Google 법인·연락처와 OAuth 계약을 확인한다. 브라우저가 직접 연결하더라도 마필로그가 생성해 공유하는 요청값과 Google로 가는 기타 데이터의 항목·목적을 별도로 확인한다. [Google 개인정보처리방침](https://policies.google.com/privacy?hl=ko) · [개인정보위 국외이전 제도](https://www.privacy.go.kr/front/contents/cntntsView.do?contsNo=367) |
| Google → 마필로그, 마필로그 → Google | Google이 콜백으로 코드를 보내고 마필로그 서버가 코드와 검증에 필요한 값을 Google로 전송해 인증 응답을 받는다. 원본 Google ID·이메일은 코드 교환 요청에 실리지 않는다. 앱은 받는 항목의 수집 출처를 Google로 고지할 수 있다. | 양방향 데이터에 대해 법 제17조의 제3자 제공, 제20조의 수집 출처 등 통지, 제26조의 위탁, 제28조의8의 국외 이전이 각각 적용되는지 항목·역할별로 검토한다. Google Cloud의 위탁 계약이나 GA4 동의가 Google 계정 인증에도 적용된다고 전제할 수 없다. [개인정보 보호법](https://www.law.go.kr/lsInfoP.do?lsId=011357) · [Google OAuth 코드 교환](https://developers.google.com/identity/openid-connect/openid-connect) |
| 기기 ↔ Cloudflare 프록시 ↔ 원본 | 프록시가 켜진 호스트는 HTTP/S 요청을 Cloudflare 경유로 전달한다. 회원 요청에서는 IP·브라우저 정보·요청 시각과 경로뿐 아니라 인증 콜백 쿼리·회원 쿠키와 응답이 요청·응답에 포함되면 경유할 수 있다. 경유와 로그 또는 캐시 저장의 실제 범위는 별개다. Cloudflare는 고객 요청·로그 처리와 자체 운영 데이터에서 역할이 다를 수 있다고 안내한다. | 실사용 플랜·계약 법인·연락처, 프록시·TLS·캐시·보안 설정, 로그·내보내기 필드와 기간, 실제 처리 및 접근 국가와 재위탁처를 확인한다. 국내에서 프록시 처리된다고만 쓰거나 단일 국가로 가정할 수 없다. [프록시 동작](https://developers.cloudflare.com/dns/proxy-status/) · [Cloudflare 개인정보처리방침](https://www.cloudflare.com/privacypolicy/) · [Cloudflare DPA](https://www.cloudflare.com/cloudflare-customer-dpa/) · [Cloudflare 재위탁처](https://www.cloudflare.com/gdpr/subprocessors/cloudflare-services/) |
| Cloud Run 및 Cloud Logging | 배포 문서의 웹 서버는 일본 도쿄다. 해당 구성에서 Google 응답을 받아 인증을 확인하고, 회원 DB에 연결하고, 로그인·열람·탈퇴 요청을 처리한다. Cloud Logging의 표준 버킷 보관 설명은 일반 `_Default` 기본 30일, `_Required` 해당 감사 로그 400일이다. 로그 라우팅과 저장 위치는 서버 리전과 별개다. | 청구지·계약 경로에 따른 실제 법인, 도쿄 실행 리전, 버킷별 실제 위치·필드·기간과 싱크·복제·오류 추적, 지원 접근과 재위탁처를 확인한다. 전송 항목 표에 회원 기능을 추가하고, 일반 접속 로그와 필수 감사 로그의 범위를 정확히 구분한다. [현 배포 문서](DEPLOYMENT_CLOUD_RUN.md) · [Cloud Run 리전](https://docs.cloud.google.com/run/docs/setup#cloud-run-regions) · [로그 위치](https://docs.cloud.google.com/logging/docs/region-support) · [로그 보유 기간](https://docs.cloud.google.com/logging/docs/store-log-entries) · [Google Cloud 계약 법인](https://cloud.google.com/terms/google-entity) · [Google Cloud DPA](https://cloud.google.com/terms/data-processing-addendum) · [Google Cloud 재위탁처](https://cloud.google.com/terms/subprocessors) |
| Cloud Run ↔ 회원 PostgreSQL/Supabase | 대한민국 서울 리전의 전용 스키마를 구성했다. 앱은 전용 PostgreSQL 역할과 서버 인증서 검증을 사용한다. 일반 회원 로그인에 Supabase Auth는 사용되지 않는다. Supabase는 선택 리전에 기본 DB와 그 백업을 둔다고 안내한다. 별도 플랫폼 데이터와 기술 지원·운영에 국외 처리나 조회가 있을 수 있다. 표준 계약상 Supabase Pte. Ltd.(싱가포르)가 주 처리자이며 지원·운영에 Supabase, Inc.(미국)가 관여할 수 있고 계약 경로에 따라 역할이 달라진다. | 회원 DB 프로젝트의 구체 리전·연결 경로, 법인·연락처, 적용 DPA·재위탁처, 백업·PITR·덤프·복제 및 데이터별 보유 기간, 국외 플랫폼 로그와 원격 접근 항목·국가·기간을 확인한다. 계약 법인의 소재지와 정보가 실제 보관·조회되는 국가를 구분한다. 서울에 기본 DB가 있다는 사실만으로 국외 처리가 없다고 판정할 수 없다. [회원 DB 구성 계획](MAPILOG_MEMBER_GOOGLE_KO.md) · [Supabase 리전](https://supabase.com/docs/guides/platform/regions) · [Supabase 데이터 위치와 이전](https://supabase.com/legal/privacy-resources/data-residency-and-transfers-faq) · [Supabase DPA](https://supabase.com/legal/customer-resources/data-processing-addendum) · [Supabase 백업](https://supabase.com/docs/guides/platform/backups) · [Supabase 재위탁처](https://supabase.com/legal/customer-resources/subprocessor-list) |

위탁하는 목적·범위 및 수탁자·재수탁자, 목적 외 이용 제한, 접근 통제 및 권리 요청 대응을 실제 계약과 운영 절차로 확인한다. 국외 이전 표는 **이전 근거와 유형 / 이전 항목 / 국가·시점·방법 / 받는 법인·연락처 / 받는 이의 이용 목적·보유 기간 / 거부 방법·절차·효과**로 작성한다. 이전 목적이 별도인 경로는 행을 분리한다. 서비스 전체 프록시·호스팅을 거부했을 때 제한되는 범위와 회원 인증을 거부했을 때 제한되는 범위를 각각 안내한다. 제3자 제공에 해당하는 경로는 제공 목적과 법적 근거도 별도로 검토한다. 서비스 약관, 해외 인증과 DPA의 존재만으로 국내법상 이전 근거를 확정할 수 없다. [개인정보 보호법 제17조·제26조·제28조의8·제28조의11·제30조](https://www.law.go.kr/lsInfoP.do?lsId=011357) · [개인정보 보호법 시행령 제29조의10·제31조](https://www.law.go.kr/법령/개인정보보호법시행령) · [개인정보위 2026 처리방침 작성지침](https://www.privacy.go.kr/front/bbs/bbsView.do?bbsNo=BBSMSTR_000000000049&bbscttNo=20885)

### Google Cloud·Google 계정 인증·Supabase 공식 문서 확인

2026년 12월 18일 기준이다. 도쿄 Cloud Run, `global` Cloud Logging, 서울 Supabase Pro 직접 결제는 운영 설명을 바탕으로 검토했다. 아래 보존 기간은 서비스 문서와 공개 표준 계약의 내용이다.

- **Cloud Run 실행과 기술 지원.** 한국 청구지의 표준 Google Cloud Platform 계약 상대는 Google Cloud Korea LLC다. 운영 리전 `asia-northeast1`은 일본 도쿄다. Google의 지역 약정은 해당 제품에서 선택한 지역의 저장 데이터에 적용되고, 같은 나라의 다른 리전으로 복제할 수 있다. DPA 제10조는 지역 및 이전 약정의 범위 안에서 Google이나 재수탁자의 시설이 있는 국가에서 처리할 수 있다고 정한다. 공개 재수탁자 목록은 일본의 데이터센터 운영·기술 지원 법인과 여러 국가의 운영·지원 법인을 안내한다. Cloud 고객의 개인정보 계약 문의 창구는 Cloud Data Protection Team이다. 게시 전에 청구서·계약서상 법인과 일본에서 회원 요청을 처리하는 주체, 실제 지원·원격 조회 법인과 국가, 접근 가능한 항목·조건을 확인한다. [계약 법인과 주소](https://cloud.google.com/terms/google-entity) · [Cloud Run 리전](https://docs.cloud.google.com/run/docs/locations) · [지역 약정 적용 제품](https://cloud.google.com/terms/data-residency) · [지역 약정](https://cloud.google.com/terms/service-terms) · [Cloud DPA](https://cloud.google.com/terms/data-processing-addendum) · [재수탁자](https://cloud.google.com/terms/subprocessors) · [Cloud 개인정보 문의](https://support.google.com/cloud/contact/dpo)
- **Cloud Logging 저장과 보존.** `global` 버킷은 Logs Explorer의 범위 선택에서 현재 저장 리전을 표시할 수 있다. 라우터는 수신 리전에서 로그를 처리하고, 로그 싱크나 다른 서비스 공유 설정에 따라 다른 위치로 보낼 수 있다. `_Default`의 앱·서비스 로그는 기본 30일이며 설정으로 조정할 수 있다. `_Required`의 플랫폼 관리·시스템 등 필수 감사 로그는 400일 고정이다. 계약 종료 등에 따른 고객 데이터 삭제 기한은 DPA 제6조에 따르며 로그 버킷의 통상 보존 기간과 별도로 적용된다. 게시 전에 버킷별 현재 저장 국가, 적용 기간, 싱크·내보내기 목적지와 보유 기간, 지원 접근 국가를 확인한다. [저장 및 조회 위치](https://docs.cloud.google.com/logging/docs/region-support) · [로그 라우팅](https://docs.cloud.google.com/logging/docs/regionalized-logs) · [버킷별 기간과 대상](https://docs.cloud.google.com/logging/docs/store-log-entries) · [Cloud DPA 제6조](https://cloud.google.com/terms/data-processing-addendum)
- **Cloud Logging에 들어가는 항목.** Cloud Run 요청 로그는 자동으로 생성된다. 표준 `httpRequest`의 URL 필드에는 쿼리 문자열이 포함될 수 있고 IP·사용자 에이전트·리퍼러 필드도 있다. 회원 인증 콜백의 `code`·`state`, 쿠키·헤더, 이메일·식별자가 실제 요청 로그나 컨테이너·오류 로그·외부 전송에 포함되는지 확인한다. 콜백 요청값을 보관에서 제외하는 등 기록 항목을 줄인 뒤 실제 남는 항목을 고지한다. [Cloud Run 로그 유형](https://docs.cloud.google.com/run/docs/logging) · [HTTP 요청 로그 필드](https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/LogEntry#HttpRequest)
- **Google 계정 직접 인증.** 대한민국용 사용자 약관과 표준 Google API 약관의 법인은 Google LLC(미국)이고, 한국어 개인정보처리방침 문의 이메일은 `googlekrsupport@google.com`이다. OAuth 정책은 Google API 약관 및 API Services User Data Policy를 적용한다. `openid email` 인증 응답에서 `sub`, `email`, `email_verified` 등 인증에 필요한 값을 받을 수 있다. Google 공개 방침은 정보를 전 세계 서버에서 처리할 수 있고 데이터 유형과 목적에 따라 보관 기간이 달라진다고 안내한다. 마필로그 OIDC 요청값의 실제 수령·처리 국가와 보유 기간은 이 문서들에서 특정되지 않는다. 로그인 화면에서 Google 계정에 적용되는 방침을 안내하고, 마필로그가 Google에 보내는 항목에는 적용되는 OAuth 조건과 수령자의 역할·처리 범위를 확인한 후 국외 이전 여부를 판단한다. [대한민국용 Google 약관](https://policies.google.com/terms?hl=ko) · [한국어 개인정보처리방침](https://policies.google.com/privacy?hl=ko) · [데이터 보관 정책](https://policies.google.com/technologies/retention?hl=ko) · [Google API 약관](https://developers.google.com/terms) · [OAuth 정책](https://developers.google.com/identity/protocols/oauth2/policies) · [OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect)
- **Supabase 서울 저장과 국외 지원.** 별도 주문 조건이 없는 직접 결제의 표준 계약 상대이자 주 처리자는 Supabase Pte. Ltd.(싱가포르)다. AWS 서울 `ap-northeast-2`에는 기본 DB와 그 백업을 저장한다. Supabase, Inc.(미국)는 필요한 기술 지원·운영에 관여하고, 글로벌 지원팀은 지원 요청이나 보안 사고 대응에 필요한 로그·설정과 경우에 따라 데이터 표본을 조회할 수 있다. Supabase는 이러한 접근을 기록하고, 플랫폼 로그를 EU 데이터센터에 수집·저장한다고 안내한다. 재수탁자 목록에 기재된 법인 소재지와 실제 DB 저장 위치, 프로젝트별 국외 조회 위치는 각각 확인한다. 지원 요청에 회원 화면·데이터를 첨부하는 경우도 포함해 개인정보가 실제 들어가는 로그 유형, 접근 국가와 수령 법인, 지원 기록의 기간을 확정한다. 공개 문의처는 FAQ의 `privacy@supabase.io`, 개인정보처리방침의 `privacy@supabase.com`이며 계약상 통지 창구는 주문·계약에서 확인한다. [표준 서비스 약관](https://supabase.com/terms) · [지역 목록](https://supabase.com/docs/guides/platform/regions) · [데이터 위치와 해외 지원 FAQ](https://supabase.com/legal/privacy-resources/data-residency-and-transfers-faq) · [개인정보처리방침](https://supabase.com/privacy) · [Supabase 서비스 재수탁자](https://supabase.com/legal/subprocessor-list/October-12-2026.pdf)
- **Supabase 백업·로그별 기간.** Pro의 기본 일일 DB 백업과 Studio API·DB 로그의 공시 기간은 각각 7일이다. 일일 DB 백업에는 Storage 객체 본문이 포함되지 않는다. 별도 PITR, 내보낸 덤프, 복제본 및 Log Drain은 실제 구성과 목적지의 기간을 확인한다. Supabase DPA 제11.2조는 프로젝트 또는 고객 계정 삭제를 기준으로 백업을 포함한 대상 데이터의 삭제를 30일 이내로 정한다. 시스템 로그에는 해당 사건 이후 최대 365일의 예외가 있고 법정 보존이 필요한 경우는 별도다. 일반 회원 탈퇴는 프로젝트·고객 계정 삭제와 다른 사건이다. 운영자용 Supabase Auth 감사 로그는 외부 로그와 선택적인 `auth.audit_log_entries` DB 저장에 대해 각각 실제 보존을 확인한다. Pro의 프로젝트 로그 7일을 감사 테이블이나 지원 기록의 기간으로 적용하지 않는다. [Pro 요금제](https://supabase.com/pricing) · [일일 백업과 PITR](https://supabase.com/docs/guides/platform/backups) · [Studio 로그](https://supabase.com/docs/guides/observability/logs) · [Auth 감사 로그](https://supabase.com/docs/guides/auth/audit-logs) · [Supabase DPA](https://supabase.com/legal/customer-resources/data-processing-addendum)

회원 고지에서는 일본 도쿄 서버의 요청 처리, Cloud Logging의 저장·조회, Google 계정 인증, 서울 DB의 국외 지원·플랫폼 로그를 각 처리의 상대방·국가·항목·기간에 맞춰 표시한다. 서울 DB·기본 백업의 국내 보관과 국외에서 일어나는 처리는 함께 설명한다. 공개 문서에서 확인할 수 없는 운영별 국가·보존 기간과 수령 법인 연락처는 계정·계약 증빙으로 확정한 뒤 문안에 반영한다.

### 12월 18일 운영 설정 확인

- 운영 웹 리전은 일본 도쿄다. Google Cloud 콘솔의 로그 탐색기 → 프로젝트 로그 → 범위 상세검색 → 로그 뷰에서 두 버킷 모두 `global (us-central1)`로 표시됐다. 조회 시점 저장 위치는 [미국 아이오와](https://docs.cloud.google.com/compute/docs/regions-zones)다. [글로벌 버킷은 저장 위치가 변동될 수 있다](https://docs.cloud.google.com/logging/docs/region-support). 배포 및 방침 검토 때 다시 확인한다. CLI에서 일반 30일·필수 감사 400일을 확인했고 이 프로젝트에는 기본 싱크 2개만 보였다. 상위 조직, 별도 서비스의 자체 로그까지 검사한 결과로 확대하지 않는다.
- 일반 가입이 닫힌 상태에서 먼저 최근 12시간의 OAuth 관련 로그를 조회해 보관 일치 항목 0건을 확인했다. 이후 운영자 전용 모드의 실제 Google 인증이 끝난 뒤 Cloud Run의 `_Default` 버킷을 다시 조회해, 인증 콜백 주소와 `code`, `state` 등의 OAuth 제외 기준과 일치하는 보관 로그가 0건임을 확인했다. 확인 범위는 해당 기본 버킷이다. [운영 검증 기록](MAPILOG_WEB_RELEASE_2026-12-18.md)
- 공개 주소에서 Cloudflare 응답 헤더와 비공개 캐시 방침을 확인했다. 회원 DB의 세 테이블은 RLS가 켜져 있고 실시간 발행 대상이 아니다. 최근 만료 정리 작업도 성공했다. 동의 테이블은 이 점검 이후 운영에 추가했다.
- [개인정보위 국외 이전 안내](https://www.privacy.go.kr/front/contents/cntntsView.do?contsNo=367)에 따라 Google이 이용자에게서 직접 수집하는 계정 화면과 마필로그 서버가 Google에 보내는 코드 교환 요청을 구분한다. [제28조의8](https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1029334869) 제1항 제3호는 이용자와의 계약 체결·이행에 필요한 국외 위탁·보관에 한정하고 제2항의 항목을 미리 공개하거나 법정 방법으로 알려야 한다. 공개 경주 조회, 사업자 자체 목적의 이용이나 독립된 제3자 제공까지 일괄 적용하지 않는다. 제1항 제1호가 필요한 흐름은 전송 전 별도 선택을 구현한다. 첫 접속 때 처리되는 트래픽을 사후 쿠키·가입 동의로 해결할 수 없다.
- 회원 인증은 Google이 [기본 요청](https://developers.google.com/identity/openid-connect/openid-connect)에 안내하는 `openid email`을 유지한다. 이메일을 회원 DB에 저장하거나 회원 대조에 쓰지 않는다. `profile`은 요청하지 않는다. 연동에 사용하지 않는 부수 항목 수신의 필요성 및 더 적게 받는 대안과 국외 처리 근거를 공개 전 검토한다.
- 12월 18일 운영자 테스트 당시 개인정보 안내는 `2026-12-18-v2`였다. 현재 배포 문안은 약관 `2026-12-18-v2`, 개인정보 `2026-12-18-v3`, 연령 확인 `2026-12-18-v1`이다. 실제 계약·처리 범위 미확정 사항은 [업체별 확인 요청서](MAPILOG_TRANSFER_QUESTIONS_KO.md)를 사용한다. [문안 버전](../src/horse_racing/web/member_policy.py)

## 가입·탈퇴와 다른 처리

- **수집·이용의 근거.** 현 필수 체크를 근거로 운영하려면 제15조 제2항의 네 가지 고지사항을 체크 근처에서 읽을 수 있게 한다. 회원 기능 제공에 꼭 필요한 계정과 세션에 법 제15조 제1항 제4호의 계약 체결·이행 등 다른 처리 근거를 적용하기로 결정하면, 실제 필요성을 입증할 수 있는 항목과 해당 근거를 공개하고 동의 대상과 구분한다. 가입 화면을 열자마자 발급하는 진행 쿠키, 필수 접속 처리, 탈퇴 재인증처럼 체크 바깥에서 일어나는 처리도 실제 근거를 정한다. 확인되지 않은 근거를 방침에 병렬로 나열하면 사용자가 자신의 선택 범위를 알기 어렵다. [개인정보 보호법 제15조·제16조](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1029334879) · [제22조 동의 방법](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1034292637) · [시행령 제17조](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1013462603)
- **동의 확인.** 기존 회원 전용 `POST /member/auth/google/login`은 활성 회원과 최신 세 문안의 동의가 확인될 때 세션을 발급한다. PostgreSQL에서 회원 앱은 `mapilog_members.has_policy_consent`의 불리언 결과만 받는다. 운영 DB에 동의 확인 함수를 적용했다. 신규 가입과 문안 갱신은 세 항목을 확인한 뒤 기존 `POST /member/auth/google`에서 진행하고, 회원번호와 버전 조합별 최초 동의 완료 시각을 기록한다. 이전 기록이 없으면 실제 확인 시점에 기록한다. IP·원본 소셜 ID·토큰까지 동의 기록에 추가할 필요는 확인되지 않았다. 탈퇴를 위한 재인증에는 새 동의가 필요하지 않다. 재인증 화면에는 같은 Google 계정이 필요한 목적을 고지하고, 해외 처리 동의가 필요한 경로의 철회 처리와 Google 접근 불가 시 대체 권리 행사 경로를 검토한다. [동의 확인 함수](../supabase/migrations/20261217192208_check_mapilog_member_policy_consents.sql) · [개인정보 보호법 제16조·제22조·제28조의8·제37조](https://www.law.go.kr/lsInfoP.do?lsId=011357) · [개인정보위 개인정보 처리 통합 안내서](https://www.privacy.go.kr/front/bbs/bbsView.do?bbsNo=BBSMSTR_000000000049&bbscttNo=20829)
- **탈퇴와 파기.** 최근 10분 이내의 인증이 필요하며, 시간이 지났으면 같은 Google 계정으로 확인한 뒤 탈퇴를 최종 제출한다. 운영 DB에서 회원을 삭제하면 세션과 동의 기록이 연쇄 삭제된다. 인증 진행 기록에는 회원번호가 없고, 사용한 콜백 기록은 소비 시 삭제하며 남은 만료 기록은 매시 17분 pg_cron 작업에서 정리한다. 실제 작업 성공과 최대 삭제 지연을 확인하고, 백업은 만료 시점과 삭제된 계정이 복구로 다시 활성화되지 않는 절차를 검증한다. 별도 법정 보존분이 실제 있다면 법령·항목·기간·분리 보관 방식을 명시한다. 로그인 서버에서 본인 확인을 할 수 없는 경우에도 권리 요청을 접수하며, 이메일만으로 로그인 계정을 연결하지 않는 현재 구조에 맞춰 최소한의 본인·대리권 확인 방법을 마련한다. Google 계정 및 연결 관리는 Google 계정 설정에서 이뤄지고, 마필로그 계정 삭제는 회원 설정이나 권리 요청을 통해 처리된다. [탈퇴 처리](../src/horse_racing/web/member_store.py) · [회원 설정](../src/horse_racing/web/templates/member/account.html) · [개인정보 보호법 제21조·제35~37조](https://www.law.go.kr/lsInfoP.do?lsId=011357) · [Google 계정 연결 관리](https://support.google.com/accounts/answer/13533235?hl=ko)
- **다른 처리.** 운영자는 별도 Google·Supabase Auth 경로를 사용한다. 일반 회원 DB 위탁 설명과 운영자 프로필·계정·기간 설명을 각각 둔다. 의견 양식과 Gmail 권리 요청도 목적·입력 항목과 보유 기간이 다르다. 사이트 접속 처리와 회원 인증 쿠키는 각각 자체 근거·목적·거부 영향을 쓴다. GTM/GA4는 선택 설정으로 유지하고, 가입·회원 이용을 두 통계 동의에 연동하지 않는다. 실제 수집을 켠 회원 이용 지표는 그 이벤트 종류와 공개 경주 식별자 등 전송 항목을 통계 방침에 알리고, 회원 식별자·이메일·인증 URL이나 쿼리·세션 쿠키·해설 본문이 통계에 섞이지 않는 것을 전송 요청에서 확인한다. [현재 공개 방침](../src/horse_racing/web/templates/_public_privacy.html) · [일반 회원·운영자 인증 설계](MAPILOG_MEMBER_AUTH_DESIGN_KO.md) · [Google Analytics 개인정보 전송 안내](https://support.google.com/analytics/answer/6366371?hl=ko)

## 방침과 가입 화면에 넣을 문안

### 공개 방침의 수집 항목과 이용 목적

> 마필로그는 무료 회원 가입과 로그인, 회원 전용 심층 해설 제공, 회원 탈퇴를 위해 Google에서 전달한 계정 식별자와 인증 확인에 필요한 정보를 처리합니다. Google 계정 식별자는 서버에서 전용 키로 변환해 회원을 구분하는 데 사용합니다. 마필로그는 변환값, 내부 회원번호, 가입 시각과 회원 상태를 저장합니다.
>
> 로그인 요청을 확인하고 읽던 글로 돌아갈 수 있도록 요청과 브라우저 확인값의 해시, 돌아갈 경주 글 식별자와 만료 시각을 저장합니다. 로그인 상태를 유지하기 위해 세션 식별자의 해시, 내부 회원번호 및 인증·만료 시각을 저장합니다. [첫 가입 표시를 운영에서 유지하는 경우 그 목적과 이용 범위를 여기에 적습니다.]
>
> [현 권한을 사용하기로 확정한 경우] Google 인증 응답에는 이메일 주소와 이메일 확인 여부가 포함됩니다. 이 두 항목은 회원 식별이나 연락에 쓰이지 않습니다. 마필로그는 이메일 주소, 이메일 확인 여부, 원본 Google 계정 식별자와 Google 인증 토큰을 회원 데이터베이스에 저장하지 않습니다.
>
> 회원 가입·로그인에 필요한 정보 처리에 동의하지 않으면 회원 기능과 심층 해설 이용이 제한됩니다. 공개 경주 정보와 공개 분석글은 계속 볼 수 있습니다. 방문 통계는 쿠키 및 개인정보 설정에서 별도로 선택할 수 있습니다.

동의 외 근거를 선택한 항목은 해당 근거와 항목을 따로 공개한다. 검증 후 이메일을 받지 않는 흐름을 선택하면 해당 문단은 실제 인증 응답과 일치하게 바꾼다.

### 신규 가입과 문안 갱신 화면의 수집·이용 동의

가입은 만 19세 생일부터 허용한다. 신규 가입과 변경 문안의 확인이 필요한 때 연령 자기확인, 이용약관 동의와 개인정보 수집·이용 동의를 별도로 받는다. 생년월일이나 신분증은 받지 않는다. 회원 앱은 회원별 확인 버전과 시각을 기록한다. 최신 동의가 확인된 기존 회원의 로그인과 탈퇴 목적의 재확인에는 새 동의가 필요하지 않다.

> **회원 가입·로그인을 위한 개인정보 수집 및 이용 동의 (필수)**
>
> Google 계정으로 처음 인증하면 무료 회원으로 가입됩니다. 회원 확인, 로그인 유지, 심층 해설 제공과 탈퇴 처리에 Google 계정 식별자와 인증 확인 정보를 사용합니다. [현 범위 사용 시 추가 문장. Google은 이메일 주소와 이메일 확인 여부도 함께 전달하며, 마필로그의 회원 데이터베이스에는 두 항목을 저장하지 않습니다.]
>
> Google 계정 식별자의 변환값, 내부 회원번호, 가입 시각과 회원 상태, 필수 항목별 문안 버전과 각 조합의 최초 동의 완료 시각은 탈퇴할 때까지 보관합니다. 로그인 진행 기록에는 요청과 브라우저 확인값의 해시, 돌아갈 경주 글과 만료 시각이 포함됩니다. 회원 세션에는 내부 회원번호, 세션 식별자의 해시와 인증·만료 시각이 포함됩니다. 최초 가입 완료를 한 번만 표시하기 위한 값도 세션에 기록합니다. 진행 기록은 최대 10분, 세션은 최대 7일 동안 유효하며, 사용한 진행 기록과 로그아웃한 세션은 그때 삭제합니다. 만료된 기록은 매시 17분 정리 작업으로 삭제합니다. [공개 방침의 회원 정보와 국외 이전 상세 안내]
>
> 동의를 거부할 수 있습니다. 거부하면 가입·로그인과 심층 해설 이용이 제한됩니다. 공개 경주 정보와 분석글은 볼 수 있습니다.

체크박스는 처음에 비워 두고, 이용자가 Google로 이동하기 전에 위 내용을 읽고 선택할 수 있게 한다. 해당 절차에 별도 국외 이전 동의가 필요한 경우 위 체크와 별개로 **개인정보 국외 이전 동의**를 둔다. 바로 앞에 대상 항목, 수령자와 연락처, 국가, 이전 시점·방법, 목적·기간, 거부 방법·절차·효과를 실제 경로별로 보여준다. 서비스 공통 처리의 거부 영향과 회원 기능만의 거부 영향이 다른 경우 두 안내를 각각 적용한다. [개인정보 보호법 제15조·제22조·제28조의8](https://www.law.go.kr/lsInfoP.do?lsId=011357) · [Google OAuth 개인정보 고지 요구사항](https://developers.google.com/terms/api-services-user-data-policy)

### 공개 방침의 회원 보관·파기와 권리 행사

> 회원 정보는 탈퇴할 때까지 보관합니다. 로그인 진행 기록은 10분간, 로그인 세션은 최대 7일간 유효합니다. 사용한 로그인 진행 기록은 처리 시 삭제하며, 만료된 진행 기록과 세션은 매시 17분에 실행하는 정리 작업에서 삭제합니다. 로그아웃하면 현재 로그인 세션과 이 브라우저의 세션 쿠키를 삭제합니다.
>
> [회원 설정]에서 최근 10분 이내의 로그인을 확인한 뒤 탈퇴를 완료하면 운영 회원 데이터베이스의 회원 정보, 동의 기록과 모든 기기의 로그인 세션을 삭제합니다. 마지막 인증부터 10분이 지났다면 같은 Google 계정으로 다시 확인할 수 있습니다. [백업에 남을 수 있는 회원 정보, 백업 보유 기간 및 파기 방법을 적습니다.] 사이트 접속 기록은 아래에 표시된 목적별 기간에 따라 파기합니다. Google 계정 연결은 [Google 계정 설정]에서 확인할 수 있습니다.
>
> 회원 정보의 열람·정정·삭제·처리정지, 회원 개인정보 처리 동의의 철회와 국외 이전에 관한 문의는 [보호책임자 또는 담당 부서·실제 연락처]에 요청할 수 있습니다. Google 계정에 다시 접속하기 어려운 경우에도 같은 문의처를 이용해 주세요. 본인과 대리 권한을 확인할 때 요청 처리에 필요한 최소 정보만 확인합니다.

### 공개 방침의 위탁 및 국외 이전

> Google 계정으로 가입하거나 로그인하면 브라우저가 Google의 계정 선택 화면에 연결되고, 마필로그 서버가 Google의 인증 결과를 확인합니다. Google 계정 화면에서 Google이 처리하는 정보는 [Google 개인정보처리방침]에서 확인할 수 있습니다. 회원 요청은 [확정된 Cloudflare 경유 조건]에 따라 전달되고 [확정된 웹 서버 위치]에서 처리됩니다. 회원 데이터베이스와 기본 백업의 보관 위치는 [확정 리전]입니다. 각 처리 업무를 맡는 회사와 국외에서 처리되거나 조회되는 정보는 아래 표에 안내합니다.

위탁에는 **수탁자 법인명 / 위탁 업무 / 해당 재수탁자·업무**를 표시한다. 아래 국외 이전 표는 확인된 경로에 적용한다. 항목이나 국가, 기간이 다른 하위 경로는 행을 추가한다.

| 처리 업무·이전 근거 | 정보 항목 | 국가·이전 시기 및 방법 | 이전받는 자·연락처 | 받는 자의 이용 목적·보유 기간 | 거부 방법·영향 |
| --- | --- | --- | --- | --- | --- |
| 접속 전달·보안 [유형·조문] | 접속 정보, [회원 요청에서 전달하는 확정 항목] | [국가]. 프록시를 경유하는 요청 시 HTTPS | [Cloudflare 계약 법인·연락처] | 요청 전달과 보안, [데이터별 기간] | [경유 거부 절차와 접속·이용 영향] |
| 웹 서버 제공 및 로그 [유형·조문] | 요청 경로와 시각, 접속 정보, [회원 인증·기능별 확정 항목], [실제 로그 항목] | [서버 국가와 로그의 실제 저장·접근 국가]. 서버에 도달하는 요청 시 HTTPS, 로그 작성 및 전송 시 [방법] | [Google Cloud 계약·수령 법인과 연락처] | 페이지와 회원 기능 제공 및 보안·장애 대응, [서버의 일시 처리 기간과 로그별 기간] | [서버·로그 처리 거부 절차 및 영향] |
| Google 계정 인증 [마필로그의 국외 이전에 해당하는 것으로 확인된 경우에만 유형·조문 표시] | [마필로그가 Google에 전송하는 확인된 개인정보 항목] | [국가]. Google로 계속하기 선택 시 또는 인증 코드 교환 시 HTTPS | [Google 인증 수령 법인·연락처] | 계정 인증과 안전한 연결, [수령 주체의 확인된 기간] | Google 로그인 취소 또는 미선택, [확정한 철회 절차]. 회원 기능 이용 제한 |
| 회원 DB 기술 지원·운영 [국외 조회가 해당하는 경우 유형·조문] | [지원·운영 중 조회할 수 있는 확정 회원 정보와 로그 항목] | [국외 지원 접근 국가]. 지원 요청·보안 조사 발생 시 [접근 방법] | [Supabase 관련 법인·연락처] | 장애 및 보안 대응, [지원 정보·기록별 보유 기간] | [문의처와 거부·철회 절차, 실제 회원 기능 영향] |

기존 방침의 Cloudflare·Cloud Run·Supabase·외부 인증 항목에 회원 로그인·열람·탈퇴에서 처리되는 데이터를 반영한다. GA4 회원 이벤트가 운영에서 켜져 있다면 통계 문단에 가입 완료, 심층 해설 열람, 다음 경주 이동 등 확인한 이벤트와 전송 항목을 추가한다. 쿠키 문단에는 진행·오류 안내·세션 쿠키의 기능과 수명 및 차단 시 로그인 영향, 안전성 확보 조치 문단에는 검증된 연결 암호화, 회원 DB 접근권한 관리, 인증 토큰과 세션 보호 조치를 적는다.

### 게시 확인

- 운영 계약과 실제 배포에서 앱 요청·오류, Cloud Run 자동 요청 URL과 로그 싱크, Cloudflare 캐시·로그, 회원 DB의 로그·백업, GTM 실제 전송을 확인한다. 특히 콜백 코드와 요청 확인값, 토큰·쿠키·회원 식별자·이메일이 의도치 않게 기록·전송되는 경로를 검증한다. 현재 Docker의 앱 접근 로그 설정은 Cloud Run의 플랫폼 요청 로그와 별개다. [Docker 실행 명령](../Dockerfile) · [Cloud Run 로깅](https://docs.cloud.google.com/run/docs/logging)
- 가입 화면과 `/privacy`에서 목적·항목·기간·거부 효과, 회원 권리 행사 경로, 보호책임자와 실제 연결되는 문의처를 확인한다. 공개 방침의 시행일과 변경 내역을 표시하고 운영 OAuth 클라이언트의 공개 방침 URL을 실제 페이지와 맞춘다. 국외 이전 국가·기간·수령자 같은 필수 정보는 별도 업체 방침 링크에만 맡기거나 편집 표시를 남긴 채 공개하지 않는다. [공개 방침 바깥 템플릿](../src/horse_racing/web/templates/public_info.html) · [개인정보위 2026 처리방침 작성지침](https://www.privacy.go.kr/front/bbs/bbsView.do?bbsNo=BBSMSTR_000000000049&bbscttNo=20885) · [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy)

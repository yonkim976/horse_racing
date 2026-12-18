# 마필로그 국외 처리 확인 기록과 업체별 문의

2026년 12월 18일 한국 시간 기준. 마필로그 공개 이메일로 아래 네 곳에 서비스 구성과 확인할 사항을 전달했다. 회원 정보, 콜백 쿼리와 인증 자료는 보내지 않았다. 아래는 근거와 질의 요지다. 계약서와 업체 답변 원문은 공개 저장소 밖에서 보관하고 확인한 사실과 기준일만 처리방침에 반영한다.

| 문의 대상 | 확인한 상태 | 회신에서 대조할 항목 |
| --- | --- | --- |
| Cloudflare DPO | 이메일 발송, 공개 문서 안내 자동회신 | 한국 방문자에 대한 약관 적용, 프록시 검사·보관 구분, 국가와 기간 |
| Supabase Privacy | 개별 회신 수신, 표준 DPA 적용 방식 확인 | EU 로그의 구체적인 국가, 지원 접근 조건, 회원 단건 탈퇴 후 백업 복구 절차 |
| Google Cloud | 공식 양식 제출, 지원 건 개설 메일 확인 | 실제 계약과 처리 위치, 로그 제외 전 처리와 지원 접근 |
| Google 계정 | 한국 거주자용 국가 간 데이터 전송 양식 제출, 자동 접수 안내 수신 | Google 직접 수집과 서버 인증 교환의 구분, 수령자·기간·최소 인증 범위 |

자동회신과 접수 안내는 계약 적용이나 이전 근거의 확인으로 처리하지 않는다. 이메일 제목과 접수번호, 계정별 프로젝트 번호는 공개 문서에 보관하지 않는다.

## 공통 요청

한국의 경주 정보 사이트 마필로그를 운영하고 있습니다. 대한민국 개인정보 보호법상 공개 사항을 정리하기 위해 아래 서비스의 처리 범위를 확인하고 싶습니다. 각 데이터 종류별로 실제 수령·재위탁 법인과 연락처, 처리 목적 및 항목, 전송 시점·방법, 처리·보관·지원 접근 국가, 보유 기간과 삭제 방식, 고객이 전송이나 저장 범위를 줄일 수 있는 설정을 알려 주실 수 있을까요? 특정 국가가 고정되지 않으면 적용 가능한 국가 목록과 변경 통지 방법을 부탁드립니다.

## Cloudflare

[개인정보 문의처](https://www.cloudflare.com/privacypolicy/) · dpo@cloudflare.com

### 공개 자료에서 확인한 내용

- **수령 법인과 전송.** 셀프서비스 제공 법인은 Cloudflare, Inc.(미국)입니다. Free 프록시가 적용된 두 호스트에서는 첫 접속부터 각 HTTPS 요청이 Cloudflare 엣지를 경유합니다. IP 주소·요청 URL·시각·브라우저 정보가 처리될 수 있고, 의견 내용·선택 이메일·첨부한 화면 조건과 Google 로그인 콜백 쿼리·세션 쿠키도 요청에 포함될 때 경유합니다. [셀프서비스 약관](https://www.cloudflare.com/terms/) · [프록시 동작](https://developers.cloudflare.com/dns/proxy-status/) · [개인정보처리방침](https://www.cloudflare.com/privacypolicy/)
- **데이터 처리 부속계약(DPA).** 셀프서비스 약관 6.1조의 DPA 편입 조항은 EU·영국 등의 데이터 보호법과 미국 캘리포니아 소비자 개인정보 보호법(CCPA)에 해당하는 데이터를 명시합니다. 2027년 1월 15일 시행 예정 약관의 해당 범위도 같습니다. 2026년 4월 3일 공개 표준 DPA v6.4는 적용 법률을 포괄적으로 정의하고 서명 또는 양측 합의 시 효력이 발생한다고 명시합니다. 이 문서들로는 한국 이용자 데이터에 한국 개인정보 보호법만 적용되는 경우의 Free 계정 DPA 자동 적용 여부와 계정별 체결 사실을 확정하기 어렵습니다. [현행 약관](https://www.cloudflare.com/terms/) · [시행 예정 약관](https://www.cloudflare.com/terms-update/) · [표준 DPA](https://www.cloudflare.com/cloudflare-customer-dpa/)
- **국가와 기간.** Cloudflare는 주요 저장 지역으로 미국과 유럽경제지역을 안내하며, 고객 트래픽 메타데이터는 지역 제한을 적용하지 않으면 전 세계 코어 데이터센터에 저장될 수 있다고 설명합니다. HTTPS 복호화와 로그 저장 위치를 지정하는 Data Localization Suite는 Enterprise 유료 옵션입니다. Free에서 보안 이벤트 표본과 도메인 보안 분석의 HTTP 요청 데이터셋은 각각 31일 보관되고, 관리자 계정 활동 감사 로그 v2는 18개월입니다. [개인정보처리방침 7절](https://www.cloudflare.com/privacypolicy/) · [고객 로그 저장 위치](https://developers.cloudflare.com/data-localization/metadata-boundary/) · [지역 제한 기능](https://developers.cloudflare.com/data-localization/) · [보안 로그와 분석](https://developers.cloudflare.com/waf/analytics/security-analytics/#limits) · [관리자 감사 로그](https://developers.cloudflare.com/fundamentals/account/account-security/audit-logs/#retention)
- **지원과 재위탁.** 공개 목록상 Slack Technologies, Inc.(미국), Zendesk, Inc.(미국·유럽경제지역·일본·호주에서 호스팅), Salesforce, Inc.(미국)는 고객 지원 또는 계정 업무 수탁사입니다. Cloudflare Korea LLC(한국), Cloudflare Japan K.K.(일본), Cloudflare Pte. Ltd.(싱가포르) 등 계열사도 계정·기술 지원에 관여할 수 있습니다. 한국 이용자용 부속 안내에는 Cloudflare 자체의 처리 목적과 이전 내역이 나와 있습니다. [재위탁 업체와 RSS 변경 알림](https://www.cloudflare.com/gdpr/subprocessors/cloudflare-services/) · [한국 이용자용 부속 안내](https://www.cloudflare.com/privacypolicy/southkorea-addendum/)

### Cloudflare에 확인할 사항

1. `mapilog.xyz`와 `www.mapilog.xyz`의 Free 프록시·정적 파일 캐시·보안 기능에 적용되는 계약 버전과 효력 발생일을 알려 주세요. 한국 이용자 데이터에 DPA가 자동 적용되는지, 별도 수락이나 서명이 필요하다면 이용할 수 있는 절차와 적용 증빙을 부탁드립니다.
2. 최초 접속, 의견 제출과 Google 로그인 콜백에서 전달·검사에만 쓰는 필드와 저장하는 필드를 알려 주세요. IP·요청 URL의 쿼리(인증 응답 파라미터 포함)·쿠키·헤더·본문이 캐시, 보안 이벤트, 트래픽 분석, 내부 진단·위협 탐지 및 지원 기록 중 어디에 들어가는지와 각각의 삭제·최대 보유 기간을 부탁드립니다. Cloudflare 자체 네트워크 보안에도 사용하는 항목은 처리 주체와 목적을 함께 알려 주세요. Free에서 경로별 기록 제외나 쿼리·헤더 마스킹을 적용할 수 있는지도 확인 부탁드립니다.
3. 위 단계별로 한국 트래픽의 TLS 종료·검사와 캐시가 이루어질 수 있는 엣지 국가, 로그 수집·저장 국가, 원격 지원 접근 국가를 알려 주세요. 실제 적용되는 계열사와 재위탁사, 각 업무와 수령 항목, 연락처, 국가 변경 통지 방식도 확인 부탁드립니다.

## Google Cloud

[Google Cloud 개인정보 문의](https://support.google.com/cloud/contact/dpo)

- [청구지별 표준계약 법인](https://cloud.google.com/terms/google-entity)에서 한국은 Google Cloud Korea LLC가 판매하며 Google Asia Pacific Pte. Ltd.와 관계사가 서비스를 제공한다. 한국 직접 청구가 전제다. [표준 CDPA](https://cloud.google.com/terms/data-processing-addendum)는 계약에 편입되며 10.1조상 별도 위치 약정 외에는 Google·재위탁사 시설 소재국에서 처리가 가능하다. 판매 법인의 나라를 서버 위치로 간주하지 않는다.
- 도쿄 Cloud Run에서 원본 요청 처리. [글로벌 로그 버킷](https://docs.cloud.google.com/logging/docs/region-support)은 두 곳 모두 12월 18일 콘솔에서 미국 아이오와로 표시됐으며 변동 가능하다. CLI에서 일반 30일, 필수 400일을 재확인했다. 프로젝트 기본 싱크에서 정상 요청, 대부분의 4xx, 회원·운영자 인증 콜백 요청 및 참조 주소, 일부 인증 쿼리를 제외한다. 운영자 가입·탈퇴 이후 해당 제외 규칙과 일치하는 저장 요청 로그는 발견되지 않았다. 수집 전 차단을 의미하지 않는다.
- 기존 버킷의 리전 변경은 지원하지 않는다. 향후 신규 서울 버킷으로 일반 로그 경로를 전환하더라도 기존 로그·필수 버킷·지원 접근은 따로 처리해야 한다.

**문의** 한국 직접 청구 프로젝트의 적용 계약 법인과 CDPA 확인 경로, 도쿄 Cloud Run 및 글로벌 로그의 지원·원격 접근 가능 국가, [재위탁 업체](https://cloud.google.com/terms/subprocessors)와 연락처, 로그 라우터 제외 전 처리 필드·기간 및 필수 감사 로그의 위치 제한 방법을 요청한다.

## Google 계정 인증

[Google 개인정보 문의](https://support.google.com/policies/contact/general_privacy_form?hl=ko)

- 한국 거주자용 국가 간 데이터 전송 양식의 자동 접수 안내를 받았다. 구체적인 처리 범위에 관한 답변은 대기 중이다.
- [Google OpenID Connect 문서](https://developers.google.com/identity/openid-connect/openid-connect#authenticationuriparameters)에 따라 openid에 email 또는 profile 중 하나 이상을 조합한다. 현재 openid email을 유지하고 프로필이나 오프라인 접근은 요청하지 않는다. Google이 응답에 포함한 이메일·확인 여부를 회원 식별, 저장이나 연락에 쓰지 않는다. [일반 보유 기준](https://policies.google.com/technologies/retention?hl=ko)의 삭제 처리 기간은 인증 건별 보관 기한이 아니다.

**문의** Google 계정 화면의 직접 수집과 서버 인증 코드 교환·부정 이용 방지 기록을 구분해 처리 법인, 역할·국가, 항목·기간·제한 방법과 이메일·프로필이 필요 없는 최소 인증 방식을 요청한다. Google Analytics와 Gmail의 처리 범위는 회원 로그인과 별개다.

## Supabase

[DPA 및 데이터 위치 문의 안내](https://supabase.com/legal/privacy-resources/data-residency-and-transfers-faq) · privacy@supabase.io

### 2026년 12월 18일 회신에서 확인한 내용

- 2026년 8월 1일부터 별도 약정이 없는 표준 고객의 DPA는 이용약관에 자동 편입되며 별도 서명이 필요하지 않다. 마필로그는 개인정보처리자로서 처리 목적과 방법을 정하고, Supabase는 수탁자로서 고객을 대신해 위탁받은 개인정보를 처리한다. [이용약관](https://supabase.com/terms) · [DPA](https://supabase.com/legal/customer-resources/data-processing-addendum)
- EU 운영 로그의 구체적인 수집·저장 국가와 탈퇴한 개별 회원의 데이터가 포함된 백업을 복구할 때의 처리 절차는 미확인 상태다.

### 공개 자료에서 확인한 내용

- **계약과 수령 법인.** 공식 사이트 직접 결제의 표준 계약 법인은 Supabase Pte. Ltd.(싱가포르)입니다. 별도 계약이 없으면 표준 DPA가 이용약관 7(b)조에 편입되어 계약 효력일부터 적용됩니다. DPA는 고객을 대신해 처리하는 개인정보에 적용되며 Supabase가 자체 목적으로 처리하는 계정 등록·청구 등은 개인정보처리방침이 적용됩니다. [이용약관](https://supabase.com/terms) · [DPA](https://supabase.com/legal/customer-resources/data-processing-addendum) · [개인정보처리방침](https://supabase.com/privacy)
- **서울 호스팅과 전송.** 의견 제출이나 회원 가입·로그인·탈퇴 시 일본 도쿄의 웹 서버가 대한민국 서울의 Supabase 프로젝트에 암호화된 연결로 해당 요청의 처리에 필요한 데이터를 전달합니다. 의견 접수 정보, 변환한 회원 식별자·내부 회원번호·가입 및 동의 내역, 로그인 진행 기록·세션 해시 등이 처리 대상입니다. 회원은 별도 PostgreSQL 영역을 사용하고 운영자만 Supabase Auth를 사용합니다. 공식 안내상 PostgreSQL·Auth·기본 백업은 선택한 AWS 리전에 호스팅되며, 서울은 `ap-northeast-2`입니다. 호스팅 재위탁사 목록에 Amazon Web Services, Inc.(미국 법인)가 기재됩니다. [데이터 위치 FAQ](https://supabase.com/legal/privacy-resources/data-residency-and-transfers-faq) · [리전 목록](https://supabase.com/docs/guides/platform/regions) · [2026년 10월 12일 재위탁 목록](https://supabase.com/legal/subprocessor-list/October-12-2026.pdf)
- **로그와 지원.** 플랫폼 운영 로그는 EU 데이터센터가 수집·저장합니다. 제품 문서상 API 로그에 요청 URL·연결 IP, PostgreSQL 로그에 오류가 난 SQL 문장·오류 상세가 포함될 수 있습니다. Supabase Auth 감사 로그는 외부 로그 저장소에 기록되며 DB에도 저장할 수 있습니다. 지원 요청이나 보안 대응 시 필요한 로그·설정과 일부 데이터 표본에 대한 글로벌 지원 인력의 접근이 기록되며, Supabase, Inc.(미국)가 필요에 따라 지원과 운영을 담당합니다. [데이터 위치 FAQ](https://supabase.com/legal/privacy-resources/data-residency-and-transfers-faq) · [API 로그 항목](https://supabase.com/kb/troubleshooting/discovering-and-interpreting-api-errors-in-the-logs-7xREI9) · [PostgreSQL 기록 설정](https://supabase.com/docs/guides/database/postgres/postgres-log-config) · [Auth 감사 로그](https://supabase.com/docs/guides/auth/audit-logs)
- **기간.** Pro 표준 일일 백업과 Studio 로그의 보관 기간은 각각 7일입니다. DPA 11.2조에 따르면 프로젝트나 고객 계정을 삭제할 때 백업과 재위탁사 사본을 포함해 30일 이내 삭제하되, 시스템 로그는 삭제일부터 최대 365일 보관할 수 있고 법정 보존 예외도 있습니다. 회원 한 명이 탈퇴한 경우의 로그 삭제와 복원 기준은 별도로 확인이 필요합니다. [백업](https://supabase.com/docs/guides/platform/backups) · [Studio 로그](https://supabase.com/docs/guides/observability/logs) · [DPA 11.2조](https://supabase.com/legal/customer-resources/data-processing-addendum)
- **재위탁 변경.** DPA 6.3조는 재위탁 목록 변경 알림을 구독한 고객에게 변경 전 최소 30일 전에 통지한다고 명시합니다. [재위탁 변경 알림 구독](https://supabase.com/legal/customer-resources/subprocessor-list) · [DPA 6.3조](https://supabase.com/legal/customer-resources/data-processing-addendum)

### Supabase에 보낸 질문

1. 직접 결제한 Pro 서울 프로젝트에 적용되는 DPA 버전·효력일을 확인할 수 있는 문서나 계정 내 확인 위치를 알려 주세요. EU 로그가 수집·저장되는 국가와 지원 인력이 접속할 수 있는 국가, 업무별 실제 수령·재위탁 법인과 연락처도 부탁드립니다. 지원 티켓·첨부·접근 감사 기록·내부 진단 로그의 보관 기간과 기존 업체의 처리 국가가 바뀔 때 알리는 방법을 안내해 주세요.
2. 도쿄 서버의 회원 전용 PostgreSQL 연결에서 접속·풀러 기록, SQL 오류, 쿼리 값 또는 오류 세부 정보에 회원번호, 변환한 식별자, 동의 기록이나 세션 관련 값이 포함될 수 있는지 알려 주세요. 의견 DB 데이터와 운영자 Auth는 각각 어떤 필드가 EU 로그 또는 지원 시스템에 들어갈 수 있는지, Pro에서 필드 제외·마스킹·보관 단축이 가능한지도 확인 부탁드립니다.
3. 회원 한 명이 탈퇴하면 삭제 전 일일 백업, 복제본과 관련 로그가 각각 언제 만료되며 건별 삭제가 가능한지 알려 주세요. 탈퇴 이전 백업 복원 시 이미 삭제한 회원 데이터를 다시 삭제하거나 복원에서 제외하는 공식 절차가 있는지도 부탁드립니다.


## 일반 가입 공개 전 판단 기준

- [개인정보 보호법 제15조](https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1029335387) 제1항 제1호에 따른 가입 동의와 같은 항 제4호상 이용자가 요청한 인증·계정 확인의 필요성을 구분한다. 미가입자의 로그인 시도도 Google 인증을 거치므로 인증 전 안내를 제공한다. 해당 처리에 동의가 필수라는 판단이 나오면 최초 전송 전에 절차를 보완한다.
- [개인정보위 안내](https://www.privacy.go.kr/front/contents/cntntsView.do?contsNo=367)에 따라 이용자에게서 Google이 직접 받는 정보와 마필로그가 전송하는 인증 코드·검증값을 나누어 검토한다. 제3자 제공, 자체 보안 목적, 비회원 최초 접속에 회원 계약 근거를 일괄 적용하지 않는다.
- [법 제28조의8](https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1029334869) 제1항 제3호를 쓰는 흐름은 계약 체결·이행에 필요한 **위탁·보관**임을 확인하고, 이전 항목·국가·시기와 방법·수령자와 연락처·목적과 기간·거부 절차와 효과를 사전 공개 또는 통지한다. 별도 동의가 필요한 경로는 전송 전에 구분해 동의를 받는다. 첫 요청 뒤의 가입·쿠키 동의로 소급하지 않는다. GA4는 통계 수집 및 국외 이전을 각각 선택한 경우만 실행한다.
- [시행령 제29조의10](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?chrClsCd=010202&lspttninfSeq=182203)에 따른 안전조치, 고충처리·분쟁해결 등 보호조치의 사전 협의와 계약 반영을 확인한다. 공개 표준계약만으로 개별 계약 이행이나 모든 국외 이전의 적법성이 입증되지는 않는다. 실제 업무별 국가·기간을 특정할 수 없으면 해당 경로의 축소·변경 또는 한국 개인정보 전문가 검토 후 공개 여부를 결정한다.

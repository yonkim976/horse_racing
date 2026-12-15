# 마필로그 개인정보와 방문 통계 운영 기록

2026년 12월 14일 계정·약관·로컬 검증과 12월 15일 웹 배포본에 적용된 구현을 기록한다. 공개 방침의 작성 기준일은 2026년 12월 14일이다. 1인 운영자가 개인정보 보호책임자를 맡으며 공개 방침에서 이름과 문의 이메일을 제공한다. [공개 개인정보처리방침](https://mapilog.xyz/privacy) · [웹 배포 기록](MAPILOG_WEB_RELEASE_2026-12-15.md)

## 배포본 동작

- 첫 방문 시 ‘필수만 허용’, ‘설정하기’, ‘전체 동의’를 제공한다. 방문 통계 수집·이용과 국외 이전 모두에 동의한 경우에만 `mapilog.xyz` 또는 `www.mapilog.xyz`에서 GTM을 시작한다. 하나만 허용한 상태, 만료·잘못된 값과 저장소 차단에서는 태그가 시작되지 않는다. 광고 저장·광고 사용자 데이터·개인 맞춤 광고는 거부 설정이다.
- 선택과 시각은 브라우저에 180일간 저장한다. 푸터 또는 방침의 ‘쿠키 및 개인정보 설정’에서 변경할 수 있다. 철회하면 같은 출처의 열린 탭에 반영하고 분석 쿠키를 지운다. 태그가 이미 실행된 페이지는 새로고침한다. 과거 수집분의 삭제는 방침의 문의 창구에서 접수한다. [방문 통계 설정](https://mapilog.xyz/privacy#choices) · [동의 구현](../src/horse_racing/web/static/js/analytics-consent.js)
- 공개 페이지와 관리 화면은 Pretendard 1.3.9와 JetBrains Mono 가변 글꼴을 자체 호스팅한다. 외부 글꼴 연결 코드를 제거했고, 버전별 자산은 1년 캐시를 사용한다. [글꼴과 라이선스](../src/horse_racing/web/static/fonts/README.md)
- 푸터에서 의견 및 선택 이메일을 접수한다. 현재 화면의 경로와 조회 조건을 함께 보낼지는 양식에서 선택할 수 있다. 의견 저장 항목은 IP 주소를 제외하며 접속 기록은 운영 로그에서 따로 처리된다. 받거나 보낸 메일과 휴지통은 담당자가 직접 정리한다. 공개 방침은 이메일로 받은 의견을 수신 후 7일, 일반 문의와 권리 요청 이메일을 처리 완료 후 7일 이내에 삭제한다고 안내한다. [Cloud Run의 의견 접수 설정](DEPLOYMENT_CLOUD_RUN.md#feedback-writes) · [보관 기간 안내](https://mapilog.xyz/privacy#retention)

## 12월 14일 계정·약관 확인

| 업무 | 계약·계정에서 확인한 사항 | 위치와 보관 |
| --- | --- | --- |
| Cloud Run·Cloud Logging | Google Cloud 결제 프로필은 대한민국이다. 표준약관상 Google Cloud Korea LLC가 공인 재판매사이며 약정에 따라 Google Asia Pacific Pte. Ltd.와 관계사가 서비스를 제공한다. | Cloud Run은 일본 도쿄에서 요청을 처리한다. 일반 로그는 30일, 필수 감사 로그는 400일 보관하며 두 버킷 위치는 `global`이다. 콘솔에서 개별 저장 국가는 확인되지 않았다. |
| Supabase DB·Auth | 운영자가 Supabase 직접 결제를 확인했다. 표준약관의 계약 법인은 Supabase Pte. Ltd.(싱가포르)이며, 운영 프로젝트는 Pro 요금제다. | DB·Auth 기본 위치는 AWS 서울 리전이다. 의견 원본은 7일 경과 후 매시 17분 실행되는 작업에서 정리하며 검토 당시 최근 작업 성공을 확인했다. Pro의 일일 백업, API·DB 로그, 인증 감사 로그 기본 보관은 각각 7일이다. 원본 삭제와 백업 만료 시점은 다를 수 있다. |
| GTM·GA4 | 표준 애널리틱스 계약 법인은 Google LLC다. 확인한 웹 스트림은 마필로그 도메인과 일치했다. | 가까운 수집 센터를 거쳐 Google 또는 재위탁 업체의 시설이 있는 국가에서 처리될 수 있다. 속성별로 특정 저장 국가를 표시하는 설정과 개별 접속의 처리 국가는 확인되지 않았다. |

- Google은 일본 데이터센터 운영에 Asa G.K.와 Google Cloud Japan G.K.를, 유지보수와 기술 지원에 Google Cloud Japan G.K.와 Google Japan G.K. 등을 명시했다. [계약 주체](https://cloud.google.com/terms/google-entity) · [지역별 재위탁 업무](https://cloud.google.com/terms/subprocessors) · [로그 위치](https://docs.cloud.google.com/logging/docs/region-support) · [개인정보 문의](https://support.google.com/cloud/contact/dpo)
- Supabase 호스팅은 Amazon Web Services, Inc.가 담당한다. 지원·운영이 필요한 경우 미국 Supabase, Inc.가 접근할 수 있다. 제공자가 안내하는 EU 플랫폼 운영 로그와 Pro 사용자가 조회하는 로그의 범위는 다르다. [표준약관](https://supabase.com/terms) · [데이터 위치](https://supabase.com/legal/privacy-resources/data-residency-and-transfers-faq) · [검토 당시 재위탁 명단](https://supabase.com/legal/subprocessor-list/October-12-2026.pdf) · [Pro 보관 기준](https://supabase.com/pricing) · [백업](https://supabase.com/docs/guides/platform/backups) · [개인정보 문의](mailto:privacy@supabase.com)
- Google의 데이터 처리 약관 제10.1항에는 Google 또는 재위탁사의 시설이 있는 국가에서의 처리가 명시돼 있다. [GA 약관](https://marketingplatform.google.com/about/analytics/terms/kr/) · [처리 약관](https://business.safety.google/adsprocessorterms/) · [적용 서비스](https://business.safety.google/adsservices/) · [재위탁 업무](https://business.safety.google/adssubprocessors/) · [지역별 수집](https://support.google.com/analytics/answer/11598602?hl=ko) · [개인정보 문의](https://support.google.com/policies/contact/general_privacy_form?hl=ko)
- 국내 공개 방침은 보호책임자와 연락처 표시, 웹 요청·DB·해외 지원의 구분, 처리 항목과 보관 기간, 통계 동의 안내의 구성 사례로 검토했다. [peige](https://peige.kr/legal/privacy) · [바이더](https://vider.co.kr/privacy) · [BGF](https://origin.bgf.co.kr/privacy/) · [오상테크놀로지](https://www.osangtech.co.kr/privacy)

### GA4 세부 설정

- 이벤트 2개월, 사용자 14개월, 새 활동 시 사용자 식별자의 보관 기간 재설정을 확인했다. 만료 자료는 월 단위로 삭제되며 이 기간은 표준 집계 보고서에 적용되지 않는다. [GA4 보관 기준](https://support.google.com/analytics/answer/7667196?hl=ko)
- Google 신호 데이터는 미사용이고 세부 위치·기기 수집은 활성화돼 있었다. 페이지 조회, 스크롤, 외부 링크, 동영상 참여, 다운로드 측정은 켜져 있었고 사이트 검색과 양식 상호작용은 꺼져 있었다.
- 이메일 주소와 URL의 `q` · `email` 값 가림이 켜져 있었다. 다른 쿼리 키, 경로 또는 새 이벤트를 추가할 때도 개인 식별 정보 유입 여부를 확인한다. [GA4 데이터 가림](https://support.google.com/analytics/answer/13544947?hl=ko)

## 검증 기록과 추가 확인

12월 14일 모의 운영 호스트 검사에서는 외부 요청을 가로채 태그 로드 시점, 거부·개별·전체 동의, 탭 간 동기화, 철회 시 새로고침과 통계 쿠키 삭제, 저장값 오류·만료·차단을 확인했다. 12월 15일에 같은 검사 항목을 다시 실행해 모두 통과했다. 실행하려면 저장소 루트의 `.venv`, Chrome, Node.js에서 읽을 수 있는 `playwright` 모듈을 준비하고 루트에서 `node tests/browser/check-consent.cjs`를 실행한다. Playwright가 별도 경로에 설치돼 있으면 `NODE_PATH`를 해당 `node_modules` 경로로 지정한다. [모의 운영 호스트 브라우저 테스트](../tests/browser/check-consent.cjs)

실제 운영 호스트에서는 새 브라우저 프로필의 Network와 Application 탭을 열고 첫 방문 → 필수만 허용 → 한 항목만 허용 → 두 항목 허용 → 철회를 순서대로 확인한다. 전체 동의에서만 GTM·GA4 요청이 발생하는지, 철회 후 분석 쿠키와 이후 요청이 사라지는지, 열린 다른 탭에도 상태가 반영되는지 점검한다. [공개 방침 테스트](../tests/test_public_policy_copy.py)

검토 당시 운영자 계약의 특약·별도 주문서, 개별 이용자의 처리 국가, 재위탁사의 실제 접근과 지원 데이터 보관 기간은 확인하지 못했다. 다음 항목은 기존 검토에서 남겨 둔 확인 사항이다.

1. 수령자별 국외 처리 국가·기간과 위탁·재위탁 범위를 확인한다. 통계의 국가 고지 범위, 가입 없는 열람·의견 접수·해외 지원에 관해 계약 체결·이행 근거 및 필요성, Gmail과 Google 로그인 각각의 처리 관계·국가·기간을 확인한다. [수집·이용](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1029334879) · [동의 방식](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1033215015) · [업무 위탁](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1033215213) · [국외 이전 근거](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1029334869) · [국외 이전 고지](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1033215841) · [시행령 제31조](https://law.go.kr/LSW/lsLinkCommonInfo.do?chrClsCd=010202&lspttninfSeq=67001)
2. 동의 이력은 브라우저에만 남는다. 운영상 입증 기록이 필요한지와 필요한 경우 수집 범위·보관 기간을 확인한다. 과거 통계 삭제 요청과 담당자의 메일 수동 삭제 절차도 점검한다.
3. 공개본 보존 방식과 시행일, 문의 이메일의 운영 상태, 상담 가능한 업무용 연락처의 병기 필요성을 확인한다. [개인정보처리방침 관련 조항](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1006185717) · [2026년 작성지침 72쪽](https://www.privacy.go.kr/front/bbs/bbsView.do?bbsNo=BBSMSTR_000000000049&bbscttNo=20885)

# 마필로그 Cloudflare Free 도입에 따른 개인정보처리방침 검토

2026년 12월 16일 검토본. 12월 15일 웹 배포 기록과 로컬 `/privacy` 템플릿을 기준으로 작성했다. Cloudflare 계정의 적용 약관, 실제 트래픽, 로그와 쿠키는 연결 전에 별도로 확인할 항목이다. [현행 방침 템플릿](../src/horse_racing/web/templates/_public_privacy.html) · [개인정보와 방문 통계 운영 기록](MAPILOG_WEB_PRIVACY.md)

## 현행 방침과 1단계 변경 범위

1단계는 Cloudflare Free 웹 프록시, 정적 파일 CDN, 기본 Free Managed Ruleset, 원본 연결 검증과 방문자 IP 전달을 범위로 한다. 사이트 전체 접속 확인창, Under Attack Mode, Bot Fight Mode, Cloudflare Web Analytics는 사용하지 않는 계획이다. 검색봇 접근과 기존 `robots.txt` 정책은 유지한다. [프록시 상태](https://developers.cloudflare.com/dns/proxy-status/) · [관리형 보안 규칙](https://developers.cloudflare.com/waf/managed-rules/)

| 방침 항목 | 현행 공개 문구 | 프록시 적용 시 반영할 사항 |
| --- | --- | --- |
| 처리 항목과 경로 | 접속 기록에 IP 주소, 요청 URL과 시각, 브라우저 정보, 응답 상태 등이 포함될 수 있다. 의견은 브라우저에서 일본 도쿄 Cloud Run을 거쳐 대한민국 서울 Supabase로 전달된다. | 프록시 호스트의 첫 웹 요청부터 Cloudflare를 경유한다. 일반 접속 정보에 더해 의견 본문·선택 이메일·첨부한 조회 조건, 운영자 로그인·세션 정보도 해당 호스트에 보낼 때 프록시를 경유할 수 있다. 의견 데이터베이스 저장 항목에서 IP를 제외하는 것과 접속 과정에서 IP를 처리하는 것을 각각 안내한다. |
| 처리 목적과 보관 | 웹 서버 제공·장애 대응·부정 접속 방지를 안내한다. Google Cloud 일반 로그 30일, 필수 감사 로그 400일, 의견 DB 원본 7일 후 삭제 기준을 명시한다. | 접속 전달, 공개 정적 파일 캐시, 보안 규칙 적용을 추가한다. Cloudflare의 고객용 보안 이벤트, 자체 보안·운영 데이터, 캐시 보관은 각각 범위와 기간을 확인한다. |
| 위탁·국외 이전 | Google Cloud, Supabase, GA4 및 Gmail·Google 로그인 경로를 안내한다. 웹 서버와 의견 접수의 제28조의8 제1항 제3호 적용 여부는 확인 중이다. | Cloudflare의 실제 수령자·업무·재위탁·처리 국가·근거·보유 기간·거부 절차를 확인해 추가한다. 의견 경로와 Cloud Run 항목에 적힌 전달 경로에도 Cloudflare를 반영한다. |
| 쿠키·선택 | 마필로그의 화면 설정·의견·운영자 인증 쿠키와 기기 내 저장을 안내한다. GTM·GA4는 수집·이용과 국외 이전 양쪽에 동의한 후 실행한다. | Cloudflare가 실제 설정하는 쿠키를 확인해 용도·기간·차단 시 영향을 기재한다. 기존 ‘필수만 허용’은 방문 통계에 적용되며 프록시 경유는 사이트 접속 시점에 시작한다. |

Cloudflare의 DNS-only 레코드는 웹 요청을 프록시하지 않는다. 프록시 상태에서는 방문자의 HTTPS 요청이 Cloudflare에 먼저 도달하며, 원본으로 전달되는 요청에는 Cloudflare가 `CF-Connecting-IP`로 방문자 IP를 전달할 수 있다. 정적 파일이 Cloudflare 캐시에서 제공되거나 보안 규칙이 요청을 차단하면 원본까지 도달하지 않는 요청도 생긴다. [프록시 상태](https://developers.cloudflare.com/dns/proxy-status/) · [Cloudflare 요청 헤더](https://developers.cloudflare.com/fundamentals/reference/http-headers/) · [기본 캐시 동작](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/)

## 공식 문서에서 확인한 사항

- 2026년 12월 16일 `mapilog.xyz`를 Free에 등록하고 DNS 전용으로 전환을 신청했다. 등록기관은 가비아에 유지했다. Cloudflare에서 권한 DNS 질의가 처리되는 시점과 웹 요청이 프록시를 거치기 시작하는 시점을 구분해 기록한다. Free의 도메인별 DNS Analytics는 최근 31일의 데이터를 조회할 수 있다. 이 기간은 모든 원본 요청 로그의 보관 기간을 의미하지 않는다. [DNS Analytics](https://developers.cloudflare.com/dns/additional-options/analytics/)
- 한국 PIPA 안내와 한국 이용자 부속서를 확인한다. Cloudflare 가입자에게 적용되는 그룹 내 이전 내용과 국가 목록을 마필로그 방문자의 웹 요청 처리에 그대로 적용하지 않는다. [한국 PIPA 안내](https://www.cloudflare.com/trust-hub/south-korea-pipa/) · [한국 이용자 부속서](https://www.cloudflare.com/privacypolicy/southkorea-addendum/)

- Cloudflare는 고객 사이트 이용자의 IP 주소와 트래픽·라우팅 정보 등을 처리할 수 있다고 밝힌다. 고객 로그와 네트워크를 경유하는 고객·최종 이용자 콘텐츠의 처리자 역할, 자체 네트워크 데이터 처리와 활용도 각각 설명한다. 공개 정책의 일반 기준은 미국·유럽경제지역(EEA) 중심 보관과 여러 국가에서의 이전·접근 가능성이다. 보관 기간은 데이터 유형과 처리 목적, 법적 요건 등에 따라 달라진다. 이 설명만으로 마필로그 요청별 처리 국가와 보관 기간을 확정할 수 없다. [Cloudflare 개인정보처리방침 §§2–7, 11](https://www.cloudflare.com/privacypolicy/)
- 공개 셀프서비스 약관은 서비스 제공자로 Cloudflare, Inc.를 기재하며, 개인정보처리방침에는 그룹 내 여러 법인과 개인정보 문의처 `dpo@cloudflare.com`이 나온다. 약관 §6.1은 EU·영국 등 유럽 법제 및 캘리포니아 CCPA의 데이터 범위를 명시하고, 공개 DPA는 적용 데이터 보호법과 계약 범위를 따로 정의한다. 공개 약관 페이지에는 2027년 1월 15일 시행 예정인 변경본도 표시된다. 마필로그 계정이 수락하는 약관 버전, 계약 법인, 실제 수령 법인과 국내 이용자 데이터의 DPA 적용을 확인한다. [셀프서비스 약관 §§6.1, 20](https://www.cloudflare.com/terms/) · [데이터 처리 부속계약(DPA)](https://www.cloudflare.com/cloudflare-customer-dpa/) · [재위탁 명단](https://www.cloudflare.com/gdpr/subprocessors/cloudflare-services/)
- Cloudflare 쿠키 문서는 기본적으로 쿠키 데이터가 미국 데이터센터에서 처리될 수 있다고 안내한다. `__cf_bm`은 Bot Management 또는 Bot Fight Mode 사용 시 발급될 수 있고 연속 미활동 30분 후 만료된다. `cf_clearance`는 보안 확인에 쓰이며 Challenge Passage 기본 유효기간은 30분이고 설정으로 바꿀 수 있다. 두 기간은 브라우저 쿠키 기준이다. 1단계의 실제 발급 여부와 서버 처리 기간은 별도로 확인한다. [Cloudflare 쿠키](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/cloudflare-cookies/) · [Challenge Passage](https://developers.cloudflare.com/cloudflare-challenges/challenge-types/challenge-pages/challenge-passage/)
- Cloudflare는 Free Security Events의 샘플 로그에 최대 최근 31일의 조회 범위를 문서화한다. 이 값은 해당 데이터셋의 기간이며, 프록시 통신 내용, 보안·지원 기록 전체의 파기 기준을 알려주지는 않는다. [Security Events](https://developers.cloudflare.com/waf/analytics/security-events/)

## 프록시 전환 전 확인 항목

| 확인 항목 | 확인할 내용과 근거 |
| --- | --- |
| 실제 경로와 최소 처리 | 프록시 적용 호스트와 URL을 적는다. 공개 조회, 정적 파일, 의견 제출, 운영자 로그인·콜백, API 각각에서 URL·조회 조건·헤더·쿠키·본문이 Cloudflare를 경유하는지 기록한다. Cloud Run 전달 IP의 사용 목적과 접속 기록 항목을 확인한다. 로그인 정보, 의견 내용, 선택 이메일, 인증 헤더와 원본 검증 값이 캐시나 불필요한 로그에 남는지 모의 입력으로 점검한다. [프록시 상태](https://developers.cloudflare.com/dns/proxy-status/) · [Cloudflare 요청 헤더](https://developers.cloudflare.com/fundamentals/reference/http-headers/) |
| 위탁 계약과 재위탁 | 가입·약관 동의 화면 및 계약 버전으로 계약 법인을 확인한다. 방문자 데이터의 처리 역할을 통과하는 요청 콘텐츠, 고객용 로그, Cloudflare 자체 운영·보안 처리별로 확인한다. 국내 데이터에 적용되는 위탁 약정과 문서화, 목적 외 처리 제한, 안전조치, 실제 재수탁자와 업무, 권리 요청·침해 대응을 확인한다. 업체의 일반 재위탁 명단에서 해당 서비스에 적용되는 범위를 확인한다. [보호법 제26조](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1033215213) · [Cloudflare DPA](https://www.cloudflare.com/cloudflare-customer-dpa/) · [재위탁 명단](https://www.cloudflare.com/gdpr/subprocessors/cloudflare-services/) |
| 위치와 기간 | 프록시 처리, 보안 이벤트·운영 로그, 쿠키 데이터, 캐시, 기술 지원 접근과 재위탁 각각에 대해 해당 국가를 확인하고, 항목별 보유·이용 기간 또는 확인된 적용 기준과 삭제 방법을 확보한다. 접속 응답의 엣지 위치, 업체 본사 주소, 도쿄 원본 리전만으로 실제 처리·보관·지원 접근 국가를 정하지 않는다. [Cloudflare 개인정보처리방침 §§7, 11](https://www.cloudflare.com/privacypolicy/) · [Customer Metadata Boundary 범위](https://developers.cloudflare.com/data-localization/metadata-boundary/faq/) |
| 처리·이전 근거 | 개인정보 수집·이용 근거, 각 처리의 위탁·제3자 제공 여부 및 국외 이전 근거를 각각 확인한다. 제28조의8 제1항 제3호를 검토할 경우 마필로그와 이용자 사이의 계약 체결·이행 및 국외 위탁·보관의 필요성, 제2항 각 사항의 방침 공개 또는 법령상 방법의 고지를 확인한다. 회원가입 없는 공개 조회와 선택 의견 제출에 같은 근거를 적용할 수 있는지 검토한다. 국외 이전 근거가 별도 동의라면 개인정보를 보내기 전에 해당 이전에 대한 동의를 받을 흐름이 필요하다. 첫 요청이 이미 프록시를 지난 뒤 표시되는 동의 창으로는 그 요청의 사전 동의를 받을 수 없다. [보호법 제15조](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1029334879) · [보호법 제28조의8](https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1029332483) |
| 국외 이전 고지와 보호조치 | 이전 항목, 국가·시점·방법, 수령자 법인명·연락처, 목적·보유 및 이용 기간, 거부 방법·절차·효과를 실제 설정에 맞게 작성한다. 실제로 이용할 수 있는 거부 경로와 기능 제한 범위를 확인한다. 시행령상 안전조치, 고충처리·분쟁해결·권리보장 조치를 이전받는 자와 미리 협의하고 계약 등에 반영하는 범위를 확인한다. [보호법 제28조의8](https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1029332483) · [시행령 제29조의10](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?chrClsCd=010202&lspttninfSeq=182203) · [개인정보 포털 국외이전 제도](https://www.privacy.go.kr/front/contents/cntntsView.do?contsNo=367) |
| 캐시·쿠키·방침 검증 | 시험 호스트에서 공개 정적 파일만 캐시되는지, 의견·인증·개인화 응답과 `/privacy` 개정본이 예상대로 제공되는지 확인한다. 깨끗한 브라우저에서 첫 방문, ‘필수만 허용’, 전체 동의와 철회, 의견 접수·운영자 로그인, 보안 확인이 발생하는 경우의 `Set-Cookie`, 저장 항목과 전송을 각각 확인한다. 쿠키 발급 조건·만료·차단 영향을 적고, 실제 쿠키와 일치하는 문구를 반영한다. [기본 캐시 동작](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/) · [Cloudflare 쿠키](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/cloudflare-cookies/) · [보호법 제30조 제1항 제7호](https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1034265579) |

공개 호스트의 프록시는 수령자, 적용 계약, 처리 국가, 보유 기간과 이전 근거가 확인되고 그 내용이 반영된 방침을 시행할 수 있을 때 전환한다. 확인이 남아 있는 동안에는 웹 요청이 기존 원본으로 가는 DNS-only 구성으로 운영한다. [프록시 상태](https://developers.cloudflare.com/dns/proxy-status/) · [보호법 제28조의8](https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1029332483)

## 개인정보처리방침 개정 초안

### 1단계 구성을 반영한 문안

아래 문안은 계획대로 프록시가 적용될 때 현행 방침에 추가할 부분이다. 접속 기록, 의견 양식과 운영자 로그인에 대한 기존 세부 안내와 함께 사용한다.

**사이트 접속과 보안**

> 마필로그는 웹페이지를 제공하고 비정상 요청을 차단하기 위해 Cloudflare를 사용합니다. 사이트에 접속하면 IP 주소, 요청 주소와 시각, 브라우저 정보 등 웹 요청에 포함된 정보가 Cloudflare를 거칩니다. 의견 양식이나 운영자 로그인처럼 사이트로 정보를 보내는 기능을 이용하면, 해당 기능을 사용하며 보낸 정보도 Cloudflare를 거쳐 웹 서버에 전달됩니다. Cloudflare는 웹 서버로 전달하는 요청에 방문자의 IP 주소를 포함합니다.

**의견 제출 경로와 공개 정적 파일**

> 의견을 보내면 이용자 기기에서 Cloudflare를 거쳐 일본 도쿄의 웹 서버에 전달되고, 대한민국 서울의 데이터베이스에 저장됩니다. 공개 이미지, 글꼴, 스타일 파일 등은 Cloudflare가 복사본을 보관해 제공할 수 있습니다.

**방문 통계 설정**

> ‘필수만 허용’을 선택하면 선택형 방문 통계는 시작되지 않습니다. 웹페이지 제공과 접속 보안을 위한 Cloudflare 처리는 사이트에 접속할 때 시작됩니다.

### 확인 후 완성할 문안

대괄호 항목은 계정·계약 및 시험 결과에 따라 채운다. 접속 보안용 쿠키 문구는 실제 발급된 쿠키에 대해 사용한다.

> **Cloudflare 웹 요청 처리 및 국외 이전**
> 마필로그는 웹 요청 전달, 공개 정적 파일 제공과 비정상 요청 차단을 위해 [실제 수령 법인명 및 개인정보 연락처]를 이용합니다. [확인된 위탁 업무와 해당 재수탁자 명칭·업무를 표시합니다.]
> 사이트에 접속하거나 의견을 제출하거나 운영자로 로그인할 때 [경로별 이전 항목]이 HTTPS로 [처리·저장·지원 접근이 이루어지는 국가를 해당 업무별로 표시]에 보내집니다. [해당 처리와 국외 이전에 적용되는 근거 및 요건을 표시합니다.]
> 받는 업체는 [확인된 업무별 이용 목적]을 위해 정보를 처리하고 [데이터 유형별 보유·이용 기간과 파기 기준]에 따라 보유합니다.
> 이전을 원하지 않으면 [이용 전에 가능한 거부 방법과 절차]를 이용해 주세요. 거부하면 [공개 페이지 조회·의견 제출·관리 기능에 미치는 실제 영향과 이용 가능한 대체 경로]가 적용됩니다. 문의와 권리 요청은 마필로그 개인정보 보호책임자에게 보내 주세요.

> **접속 보안용 쿠키**
> [발급 조건]에 해당하면 Cloudflare가 [쿠키 이름]을 브라우저에 저장합니다. 이 쿠키는 [사용 목적]에 사용되며 [실제 유효기간]이 지나면 만료됩니다. 브라우저에서 차단하거나 삭제할 수 있습니다. 차단하거나 삭제하면 [반복 확인 또는 접속 제한 등 확인된 영향]이 발생할 수 있습니다.

공개본에는 적용일과 이전 방침을 확인할 수 있는 경로를 표시한다. 현행 방침에 남아 있는 Google Cloud·Supabase·Gmail·외부 인증의 국외 이전 검토 사항은 각 서비스의 증빙으로 별도 확인한다. [현행 개인정보 운영 기록](MAPILOG_WEB_PRIVACY.md) · [보호법 제30조](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1029331779)

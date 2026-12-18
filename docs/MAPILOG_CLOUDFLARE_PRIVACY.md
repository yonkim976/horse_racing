# 마필로그 Cloudflare Free 도입에 따른 개인정보처리방침 검토

2026년 12월 18일 기준. 운영 기록상 `mapilog.xyz`와 `www.mapilog.xyz`의 Cloudflare Free 프록시는 12월 16일 적용됐다. 12월 17일 배포 검증에서 회원 로그인·설정·콜백은 404였고 회원 공개는 남아 있다. 현재 처리 경로의 근거는 전환·배포 기록이며 계약과 제품 범위의 근거는 공식 공개 문서다. 마필로그 계정의 계약 수락 기록과 Cloudflare의 서면 확인은 미확보다. [전환 기록](MAPILOG_CLOUDFLARE_CUTOVER.md) · [12월 17일 배포 기록](MAPILOG_WEB_RELEASE_2026-12-17.md) · [현행 방침 템플릿](../src/horse_racing/web/templates/_public_privacy.html)

## 운영 프록시와 회원 공개 범위

전환 기록에서 Free 웹 프록시, 정적 파일 CDN, Full (strict) 원본 연결, 원본 인증과 방문자 IP 전달을 확인했다. 공개 정적 파일을 캐시하고 동적·인증 요청은 공유 캐시에서 제외했다. 전체 접속 확인창과 Bot Fight Mode는 켜지 않았다. 기본 Free Managed Ruleset은 도입 범위에 포함됐으며, 규칙별 동작과 Cloudflare 발급 쿠키는 운영 증빙으로 확인한다. [프록시 상태](https://developers.cloudflare.com/dns/proxy-status/) · [관리형 보안 규칙](https://developers.cloudflare.com/waf/managed-rules/)

| 방침 항목 | 현재 안내한 내용 | 회원 공개 때 확인할 내용 |
| --- | --- | --- |
| 처리 항목과 경로 | 접속 기록에 IP 주소, 요청 URL과 시각, 브라우저 정보, 응답 상태 등이 포함될 수 있다. 의견은 브라우저에서 Cloudflare 프록시 및 일본 도쿄 Cloud Run을 거쳐 대한민국 서울 Supabase로 전달된다고 안내한다. | 프록시 호스트의 첫 웹 요청부터 Cloudflare를 경유한다. 일반 접속 정보에 더해 의견 본문·선택 이메일·첨부한 조회 조건, 운영자 로그인·세션 정보도 해당 호스트에 보낼 때 프록시를 경유할 수 있다. 의견 데이터베이스 저장 항목에서 IP를 제외하는 것과 접속 과정에서 IP를 처리하는 것을 각각 안내한다. |
| 처리 목적과 보관 | 웹 서버 제공·장애 대응·부정 접속 방지를 안내한다. Google Cloud 일반 로그 30일, 필수 감사 로그 400일, 의견 DB 원본 7일 후 삭제 기준을 명시한다. | 접속 전달, 공개 정적 파일 캐시, 보안 규칙 적용을 추가한다. Cloudflare의 고객용 보안 이벤트, 자체 보안·운영 데이터, 캐시 보관은 각각 범위와 기간을 확인한다. |
| 위탁·국외 이전 | Google Cloud, Supabase, GA4 및 Gmail·Google 로그인 경로를 안내한다. 웹 서버와 의견 접수의 제28조의8 제1항 제3호 적용 여부는 확인 중이다. | Cloudflare의 실제 수령자·업무·재위탁·처리 국가·근거·보유 기간·거부 절차를 확인해 추가한다. 의견·Cloud Run·회원 인증 항목의 경유 안내를 실제 호스트 및 전달 경로와 일치시킨다. |
| 쿠키·선택 | 마필로그의 화면 설정·의견·운영자 인증 쿠키와 기기 내 저장을 안내한다. GTM·GA4는 수집·이용과 국외 이전 양쪽에 동의한 후 실행한다. | Cloudflare가 실제 설정하는 쿠키를 확인해 용도·기간·차단 시 영향을 기재한다. 기존 ‘필수만 허용’은 방문 통계에 적용되며 프록시 경유는 사이트 접속 시점에 시작한다. |

Cloudflare의 DNS-only 레코드는 웹 요청을 프록시하지 않는다. 프록시 상태에서는 방문자의 HTTPS 요청이 Cloudflare에 먼저 도달하며, 원본으로 전달되는 요청에는 Cloudflare가 `CF-Connecting-IP`로 방문자 IP를 전달할 수 있다. 정적 파일이 Cloudflare 캐시에서 제공되거나 보안 규칙이 요청을 차단하면 원본까지 도달하지 않는 요청도 생긴다. [프록시 상태](https://developers.cloudflare.com/dns/proxy-status/) · [Cloudflare 요청 헤더](https://developers.cloudflare.com/fundamentals/reference/http-headers/) · [기본 캐시 동작](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/)

## 공개 근거와 확인이 필요한 범위

| 항목 | 공개 근거에서 확인한 내용 | 마필로그 운영 근거가 필요한 내용 |
| --- | --- | --- |
| Free 계약과 국내 데이터 | 공개 셀프서비스 약관 §2.6은 무료 서비스, §20은 Cloudflare, Inc.를 명시한다. 현행 §6.1과 2027년 1월 15일 시행본 §6.1은 유럽 정보주체 및 캘리포니아 CCPA를 명시하며 DPA를 편입한다. 공개 DPA는 2026년 4월 3일 시행된 v6.4다. §1.1(c)는 본계약상 처리에 적용되는 모든 법령을 대상으로 삼고 §7은 출발국과 수령국 간 이전을 다룬다. 공식 한국 PIPA FAQ도 셀프서비스에 편입된 DPA와 한국에서 미국으로 이전하는 데이터의 보호조치를 설명한다. [현행 셀프서비스 약관](https://www.cloudflare.com/terms/) · [2027년 시행 약관](https://www.cloudflare.com/terms-update/) · [DPA §§1, 7, 9 및 부속서 1·2](https://www.cloudflare.com/cloudflare-customer-dpa/) · [한국 PIPA FAQ](https://www.cloudflare.com/trust-hub/south-korea-pipa/) | 마필로그 Free 계정이 수락한 계약·DPA 버전, 국내 방문자와 회원 데이터에 적용되는 조항, 별도 약정 필요 여부가 미확정이다. 공개 자료의 문언만으로 한국 데이터의 적용 여부를 확정하기 어렵다. |
| 수령자와 재위탁 | 공개 약관 §20의 서비스 제공자는 미국 Cloudflare, Inc.이며 공개 개인정보처리방침 §19의 DPO 연락처는 `dpo@cloudflare.com`이다. 공개 DPA 부속서 1은 Cloudflare, Inc.를 수령자로 표시한다. DPA §4와 공개 목록에는 그룹 회사와 고객 지원 업체 등이 나온다. 한국 이용자 부속서에도 그룹 내 이전 안내가 있다. [개인정보처리방침 §19](https://www.cloudflare.com/privacypolicy/) · [DPA §4·부속서 1](https://www.cloudflare.com/cloudflare-customer-dpa/) · [재위탁 목록](https://www.cloudflare.com/gdpr/subprocessors/cloudflare-services/) · [한국 이용자 부속서](https://www.cloudflare.com/privacypolicy/southkorea-addendum/) | 실제 처리에 참여하는 계약·수령 법인, 데이터에 접근할 수 있는 재수탁 법인과 각 업무·국가가 미확정이다. 공개 목록과 한국 부속서의 나라·업체가 마필로그 트래픽에 적용되는 범위는 확인이 필요하다. |
| 요청 콘텐츠와 고객용 로그 | Cloudflare 정책은 네트워크를 통과하거나 일부 서비스에서 저장되는 고객·방문자 콘텐츠, 고객에게 제공하는 Customer Logs 등을 고객을 대신해 처리한다고 설명한다. 한국 PIPA FAQ는 주요 애플리케이션·네트워크 서비스에서 트래픽 대부분이 엣지에 머물고 활동 메타데이터는 미국·유럽에서 제한된 기간 동안 처리한다고 설명한다. [개인정보처리방침 §§2, 6–7](https://www.cloudflare.com/privacypolicy/) · [한국 PIPA FAQ](https://www.cloudflare.com/trust-hub/south-korea-pipa/) | Free 설정에서 경유하는 각 요청 항목과 실제 로그 필드, 인증 코드가 있는 콜백 URL, 진행·세션 쿠키, 의견 본문 등이 지속 저장되거나 기술 지원에 노출되는 조건을 확인한다. |
| Cloudflare 자체 네트워크·보안 데이터 | 현행 약관 §2.5는 서비스 제공과 네트워크 보호에 필요한 트래픽 점검을 허용한다. Cloudflare는 IP 위협 점수 등 자체 Network Data 수집·저장을 공개한다. 2027년 1월 15일 시행 예정 문서는 IP·네트워크 지문 등을 예로 드는 Threat Intelligence Data를 추가로 정의한다. [현행 약관 §2.5](https://www.cloudflare.com/terms/) · [현행 개인정보처리방침 §§2–3, 6](https://www.cloudflare.com/privacypolicy/) · [2027년 시행 약관](https://www.cloudflare.com/terms-update/) · [2027년 시행 개인정보처리방침](https://www.cloudflare.com/privacypolicy-update/) | 마필로그 요청 정보 중 자체 보안에 활용되는 항목, 독립적인 처리 목적과 역할, 국가·접근 제한·보유 기준을 확인한다. 이 결과를 근거로 각 흐름의 국내법상 역할과 이전 근거를 검토한다. |
| 엣지·보관·지원 위치 | 엣지 경로는 네트워크 라우팅에 따라 달라진다. `CF-Ray`는 특정 요청의 엣지 관측값이다. 일반 정책은 미국·유럽경제지역(EEA) 중심 보관 및 세계 각지의 접근 가능성을 안내한다. Regional Services는 HTTPS 복호화·처리의 위치 제어이며, Enterprise용 Customer Metadata Boundary는 고객용 로그의 위치 제어다. 후자는 자체 디버그·네트워크 흐름 같은 운영 메타데이터를 포함하지 않는다. [라우팅과 CF-Ray](https://developers.cloudflare.com/support/troubleshooting/general-troubleshooting/geographic-traffic-routing/) · [개인정보처리방침 §7](https://www.cloudflare.com/privacypolicy/) · [Regional Services](https://developers.cloudflare.com/data-localization/regional-services/) · [Customer Metadata Boundary FAQ](https://developers.cloudflare.com/data-localization/metadata-boundary/faq/) | 국내·특정 국가 한정 Free 보장은 확인되지 않았다. HTTPS 복호화 및 캐시, 저장과 백업, 기술 지원·재위탁 접근을 업무별로 확인할 수 있는 국가 범위가 필요하다. |
| 보유·삭제 | Free Security Events는 샘플 데이터 `firewallEventsAdaptive` 기준 최근 31일을 보관하고 한 번에 최대 30일을 조회할 수 있다. Free DNS Analytics도 최근 31일 조회가 가능하다. 공개 DPA §3.1(i)·부속서 1은 계약 종료 또는 처리 필요가 끝났을 때 적용되는 일반 보유·반환·삭제 기준을 담는다. [Security Events](https://developers.cloudflare.com/waf/analytics/security-events/) · [DNS Analytics](https://developers.cloudflare.com/dns/additional-options/analytics/) · [DPA §3.1(i)·부속서 1](https://www.cloudflare.com/cloudflare-customer-dpa/) | 각 제품의 조회·샘플 보관 범위와 별도로 원본 로그, 보안 파생 정보, 진단·지원 기록 및 백업의 최대 보유 기간과 삭제 조건을 확인한다. |
| 쿠키 | 기본적으로 쿠키 데이터가 미국 데이터센터에서 처리될 수 있다. `__cf_bm`은 Bot Management 또는 Bot Fight Mode 사용 시 발급될 수 있고 연속 미활동 30분 뒤 만료된다. `cf_clearance`는 보안 확인에 쓰이며 Challenge Passage의 기본 유효기간은 30분이다. [Cloudflare 쿠키](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/cloudflare-cookies/) · [Challenge Passage](https://developers.cloudflare.com/cloudflare-challenges/challenge-types/challenge-pages/challenge-passage/) | 운영에서 발급되는 쿠키, 발생 조건, 실제 브라우저 유효기간과 별도로 서버 처리·저장 기간을 확인한다. |

## Cloudflare에 서면으로 확인할 최소 항목

운영자는 Free의 리버스 프록시, CDN과 WAF를 사용하며 공개 요청과 향후 회원 Google 로그인 콜백·세션 요청에 적용된다는 사용 범위를 제시한다. 공개 방침이 국외이전 안전조치 문의처로 안내하는 `privacyquestions@cloudflare.com` 또는 DPO `dpo@cloudflare.com`을 이용할 수 있다. Free 지원 케이스 범위는 결제·계정·등록기관 문제로 제한된다. [Cloudflare 개인정보처리방침 §§7, 19](https://www.cloudflare.com/privacypolicy/) · [Free 지원 범위](https://developers.cloudflare.com/support/contacting-cloudflare-support/)

1. 적용 계약·DPA의 버전과 한국 개인정보보호법 적용 대상인 한국 이용자 정보에도 DPA가 적용되는지 확인한다. 적용 범위를 명시한 조항 또는 별도 약정, 권리 요청과 침해 대응 절차, 계약 및 데이터 처리의 책임 법인과 연락처를 요청한다.
2. 통과하는 HTTPS 요청·공개 캐시, 고객용 보안 및 DNS 이벤트, Cloudflare 자체 운영·위협 데이터와 진단·지원 기록 각각에 대해 처리 항목·목적·역할, 처리·저장·지원 접근 국가 및 실제 수탁사·재수탁사와 그 업무를 요청한다.
3. 같은 데이터 유형별 최대 보유·이용 기간, 파기와 백업 삭제 조건, 로그의 URL 쿼리·쿠키·본문 제외나 가림 옵션, 이용자 요청에 따른 로그 삭제 또는 처리 제한 가능성을 요청한다. 개별 요청의 특정 국가를 고정할 수 없는 경우 계약상 확인 가능한 국가의 범위를 요청한다.

## 회원 공개 전 확인 항목

| 확인 항목 | 확인할 내용과 근거 |
| --- | --- |
| 실제 경로와 최소 처리 | 프록시 적용 호스트와 URL을 적는다. 공개 조회, 정적 파일, 의견 제출, 운영자 로그인·콜백, API 각각에서 URL·조회 조건·헤더·쿠키·본문이 Cloudflare를 경유하는지 기록한다. Cloud Run 전달 IP의 사용 목적과 접속 기록 항목을 확인한다. 로그인 정보, 의견 내용, 선택 이메일, 인증 헤더와 원본 검증 값이 캐시나 불필요한 로그에 남는지 모의 입력으로 점검한다. [프록시 상태](https://developers.cloudflare.com/dns/proxy-status/) · [Cloudflare 요청 헤더](https://developers.cloudflare.com/fundamentals/reference/http-headers/) |
| 위탁 계약과 재위탁 | 가입·약관 동의 화면 및 계약 버전으로 계약 법인을 확인한다. 방문자 데이터의 처리 역할을 통과하는 요청 콘텐츠, 고객용 로그, Cloudflare 자체 운영·보안 처리별로 확인한다. 국내 데이터에 적용되는 위탁 약정과 문서화, 목적 외 처리 제한, 안전조치, 실제 재수탁자와 업무, 권리 요청·침해 대응을 확인한다. 업체의 일반 재위탁 명단에서 해당 서비스에 적용되는 범위를 확인한다. [보호법 제26조](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1033215213) · [Cloudflare DPA](https://www.cloudflare.com/cloudflare-customer-dpa/) · [재위탁 명단](https://www.cloudflare.com/gdpr/subprocessors/cloudflare-services/) |
| 위치와 기간 | 프록시 처리, 보안 이벤트·운영 로그, 쿠키 데이터, 캐시, 기술 지원 접근과 재위탁 각각에 대해 해당 국가를 확인하고, 항목별 보유·이용 기간 또는 확인된 적용 기준과 삭제 방법을 확보한다. 접속 응답의 엣지 위치, 업체 본사 주소, 도쿄 원본 리전만으로 실제 처리·보관·지원 접근 국가를 정하지 않는다. [Cloudflare 개인정보처리방침 §§7, 11](https://www.cloudflare.com/privacypolicy/) · [Customer Metadata Boundary 범위](https://developers.cloudflare.com/data-localization/metadata-boundary/faq/) |
| 처리·이전 근거 | 개인정보 수집·이용 근거, 각 처리의 위탁·제3자 제공 여부 및 국외 이전 근거를 각각 확인한다. 제28조의8 제1항 제3호를 검토할 경우 마필로그와 이용자 사이의 계약 체결·이행 및 국외 위탁·보관의 필요성, 제2항 각 사항의 방침 공개 또는 법령상 방법의 고지를 확인한다. 회원가입 없는 공개 조회와 선택 의견 제출에 같은 근거를 적용할 수 있는지 검토한다. 국외 이전 근거가 별도 동의라면 개인정보를 보내기 전에 해당 이전에 대한 동의를 받을 흐름이 필요하다. 첫 요청이 이미 프록시를 지난 뒤 표시되는 동의 창으로는 그 요청의 사전 동의를 받을 수 없다. [보호법 제15조](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?lsJoLnkSeq=1029334879) · [보호법 제28조의8](https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1029332483) |
| 국외 이전 고지와 보호조치 | 이전 항목, 국가·시점·방법, 수령자 법인명·연락처, 목적·보유 및 이용 기간, 거부 방법·절차·효과를 실제 설정에 맞게 작성한다. 실제로 이용할 수 있는 거부 경로와 기능 제한 범위를 확인한다. 시행령상 안전조치, 고충처리·분쟁해결·권리보장 조치를 이전받는 자와 미리 협의하고 계약 등에 반영하는 범위를 확인한다. [보호법 제28조의8](https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1029332483) · [시행령 제29조의10](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?chrClsCd=010202&lspttninfSeq=182203) · [개인정보 포털 국외이전 제도](https://www.privacy.go.kr/front/contents/cntntsView.do?contsNo=367) |
| 캐시·쿠키·방침 검증 | 시험 호스트에서 공개 정적 파일만 캐시되는지, 의견·인증·개인화 응답과 `/privacy` 개정본이 예상대로 제공되는지 확인한다. 깨끗한 브라우저에서 첫 방문, ‘필수만 허용’, 전체 동의와 철회, 의견 접수·운영자 로그인, 보안 확인이 발생하는 경우의 `Set-Cookie`, 저장 항목과 전송을 각각 확인한다. 쿠키 발급 조건·만료·차단 영향을 적고, 실제 쿠키와 일치하는 문구를 반영한다. [기본 캐시 동작](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/) · [Cloudflare 쿠키](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/cloudflare-cookies/) · [보호법 제30조 제1항 제7호](https://www.law.go.kr/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1034265579) |

두 공개 호스트는 첫 요청부터 프록시를 경유한다. 사이트를 열기 전에 접속하지 않거나 연결을 차단하면 이후 요청 전송을 피할 수 있고, 같은 호스트의 페이지 조회·의견 제출·로그인에도 접속할 수 없다. 별도의 비프록시 공개 경로는 운영 기록으로 확인되지 않았으며 전환 기록에서 원본 직접 요청은 403이었다. 회원가입을 선택하지 않으면 회원 인증용 요청은 시작되지 않는다. 가입 화면의 선택, ‘필수만 허용’, 브라우저 쿠키 차단, 사후 권리 요청은 이미 시작된 공통 프록시 요청에 대한 사전 거부 절차가 될 수 없다. 각 처리의 법적 근거 및 이용자에게 안내할 거부 방법과 효과를 확정한 뒤 회원 공개 여부를 판단한다. [전환 기록](MAPILOG_CLOUDFLARE_CUTOVER.md) · [보호법 제28조의8](https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1029332483)

## 개인정보처리방침 개정 초안

### 현재 경로에 근거해 안내할 수 있는 문안

아래 문안은 전환·배포 기록에서 확인한 서비스 구성에 관한 안내다. 회원 가입·콜백 경로는 공개 전에 실제 동작을 검증해 반영한다.

**사이트 접속과 보안**

> 마필로그는 웹페이지를 제공하고 비정상 요청을 차단하기 위해 Cloudflare를 사용합니다. 사이트에 접속하면 IP 주소, 요청 주소와 시각, 브라우저 정보 등 웹 요청에 포함된 정보가 Cloudflare를 거칩니다. 의견 양식이나 운영자 로그인처럼 사이트로 정보를 보내는 기능을 이용하면, 해당 기능을 사용하며 보낸 정보도 Cloudflare를 거쳐 웹 서버에 전달됩니다. Cloudflare는 웹 서버로 전달하는 요청에 방문자의 IP 주소를 포함합니다.

**의견 제출 경로와 공개 정적 파일**

> 의견을 보내면 이용자 기기에서 Cloudflare를 거쳐 일본 도쿄의 웹 서버에 전달되고, 대한민국 서울의 데이터베이스에 저장됩니다. 공개 이미지, 글꼴, 스타일 파일 등은 Cloudflare가 복사본을 보관해 제공할 수 있습니다.

**방문 통계 설정**

> ‘필수만 허용’을 선택하면 선택형 방문 통계는 시작되지 않습니다. 웹페이지 제공과 접속 보안을 위한 Cloudflare 처리는 두 공개 주소에 접속할 때 시작됩니다. 이후 접속을 중단하면 추가 요청은 보내지 않으며, 접속을 차단하면 해당 주소에서 경주 조회나 의견 제출을 이용할 수 없습니다.

### 확인 후 완성할 문안

대괄호 항목은 계정·계약 및 시험 결과에 따라 채운다. 접속 보안용 쿠키 문구는 실제 발급된 쿠키에 대해 사용한다.

> **Cloudflare 웹 요청 처리 및 국외 이전**
> 마필로그는 웹 요청 전달, 공개 정적 파일 제공과 비정상 요청 차단을 위해 [실제 수령 법인명 및 개인정보 연락처]를 이용합니다. [확인된 위탁 업무와 해당 재수탁자 명칭·업무를 표시합니다.]
> 사이트에 접속하거나 의견을 제출하거나 회원·운영자로 로그인할 때 [경로별 이전 항목]이 HTTPS로 [처리·저장·지원 접근이 이루어지는 국가를 해당 업무별로 표시]에 보내집니다. [해당 처리와 국외 이전에 적용되는 근거 및 요건을 표시합니다.]
> 받는 업체는 [확인된 업무별 이용 목적]을 위해 정보를 처리하고 [데이터 유형별 보유·이용 기간과 파기 기준]에 따라 보유합니다.
> 이전을 원하지 않으면 [이용 전에 가능한 거부 방법과 절차]를 이용해 주세요. 거부하면 [공개 페이지 조회·의견 제출·관리 기능에 미치는 실제 영향과 이용 가능한 대체 경로]가 적용됩니다. 문의와 권리 요청은 마필로그 개인정보 보호책임자에게 보내 주세요.

> **접속 보안용 쿠키**
> [발급 조건]에 해당하면 Cloudflare가 [쿠키 이름]을 브라우저에 저장합니다. 이 쿠키는 [사용 목적]에 사용되며 [실제 유효기간]이 지나면 만료됩니다. 브라우저에서 차단하거나 삭제할 수 있습니다. 차단하거나 삭제하면 [반복 확인 또는 접속 제한 등 확인된 영향]이 발생할 수 있습니다.

공개본에는 적용일과 이전 방침을 확인할 수 있는 경로를 표시한다. 현행 방침에 남아 있는 Google Cloud·Supabase·Gmail·외부 인증의 국외 이전 검토 사항은 각 서비스의 증빙으로 별도 확인한다. [현행 개인정보 운영 기록](MAPILOG_WEB_PRIVACY.md) · [보호법 제30조](https://www.law.go.kr/LSW/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1029331779)

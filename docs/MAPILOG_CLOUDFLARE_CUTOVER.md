# 마필로그 웹 프록시 적용 기록

## 운영 상태

2026년 12월 16일 22시 KST 기준으로 Cloudflare Free 웹 프록시, Full (strict), 원본 인증과 방문자 IP 구분을 적용했다. Cloud Run 리비전 `mapilog-web-cf-efdcd86431`이 100%를 처리한다. 전체 접속 확인창과 Bot Fight Mode는 켜지 않았다. 원본 인증이 없는 웹 리비전으로 일반 재배포하면 직접 접근이 다시 열릴 수 있다. 이후 배포에서도 환경설정과 고정 비밀 버전을 보존하고 직접 접근 403을 재검증한다.

## 전환 전 기준

19시 50분 KST에는 DNS만 위임된 상태로, SSL/TLS 모드는 Full이고 기존 리비전 `mapilog-web-e923ad36-20261216`이 요청을 처리했다.

- 상위 .xyz 네임서버 4곳과 Cloudflare 권한 서버 2곳, 외부 리졸버 2곳, 로컬에서 위임을 확인했다. 권한 서버와 리졸버의 DNS 레코드 11개가 이관 전 백업과 일치했다.
- 홈, 준비 상태 점검, robots.txt, 사이트맵, 정적 CSS, 강풍마 이야기, 길라잡이 3편, 분석글 목록은 HTTPS 200이었다. www는 기본 도메인으로 301을 반환했다. 웹 응답에서 CF-Ray가 관찰되지 않았다.
- 로컬 원본 인증 시험에서 유효한 토큰과 방문자 IP를 함께 요구한다. 인증되지 않은 헤더는 캐시·정적 파일·상태 확인 경로에서도 거부된다. 서로 다른 IP와 IPv4 매핑 주소, 검색봇 접근, 원본 HTTPS 링크 생성을 시험했다. 운영에서의 확인 결과는 아래에 기록했다.

## 적용 순서

1. [처리방침 검토](MAPILOG_CLOUDFLARE_PRIVACY.md)에 따라 요청 경로와 처리 국가·기간, 국외 이전 근거 및 이용자 안내를 점검한다. 기존 DNS 백업과 현재 트래픽 리비전을 확인한다.
2. 원본 인증서 유효성과 대상 호스트를 확인한 후 Full (strict)를 사용한다. Cloud Run 도메인 매핑 인증서 갱신을 위해 Cloudflare의 Always Use HTTPS는 켜지 않는다. 검색봇을 포함한 일괄 확인창을 추가하지 않는다.
3. 호스트를 `mapilog.xyz`와 `www.mapilog.xyz`로 한정한다. 요청 헤더 규칙은 `X-Mapilog-Origin-Token`을 전용 난수로 덮어쓴다. 토큰은 서비스 계정 키와 분리하고 Cloud Run 측에는 Secret Manager 버전을 지정한다. 원문은 문서·로그·Git에 남기지 않는다.
4. 기본 캐시는 공개 정적 파일에 한정한다. `/static/` 외 경로 및 인증 헤더가 있는 요청은 캐시에서 제외한다. HTML·관리·의견·콜백·API·상태 확인과 robots.txt 및 사이트맵에 공유 캐시가 적용되지 않는지 확인한다.
5. 루트 A 4개와 www CNAME 1개만 프록시로 전환한다. MX와 TXT는 유지한다. DNS 전파를 기다리면서 각 호스트의 인증서, 리디렉션, 검색봇, 정적 파일 캐시, 동적 응답 및 쿠키를 확인한다.
6. 원본 토큰을 설정하면 즉시 검증이 시작된다. 기존 DNS를 사용하는 이용자가 남은 동안 검증 리비전으로 전환하지 않는다. 원본 검증 대상 리비전에는 `MAPILOG_REQUIRE_ORIGIN_TOKEN=1`, `MAPILOG_ORIGIN_TOKEN`, `MAPILOG_CLIENT_IP_HEADER=cf-connecting-ip`, `MAPILOG_ORIGIN_HTTPS=1`을 설정한다. 같은 이미지의 무트래픽 리비전부터 검증하고 소량 전환 후 403·429·5xx와 지연을 확인한다. Uvicorn의 `--no-proxy-headers`는 유지한다.
7. 문제가 있으면 먼저 Cloud Run의 기존 정상 리비전으로 복귀한다. 그 다음 웹 레코드를 DNS 전용으로 되돌린다. 원본 인증이 켜진 상태에서 프록시를 먼저 끄면 정상 사용자도 403을 받을 수 있다.

## 공유 IP 부하 점검

로컬 ASGI와 SQLite에서 같은 IP의 브라우저 100개를 가정했다. 직접 접속 시험은 정적 파일의 순간 요청 한도와 과거 경주 상세 동시 처리 한도에 걸려 실패했다. 별도 모의 프록시 시험에서는 공개 정적 파일의 동일 URL 요청을 합치고 원본 인증 헤더를 사용했다. 처음 4,000건 중 경주 상세 44건에서 429가 발생했고, 캐시가 채워진 뒤 4,000건에서는 429가 없었다. 수치는 실행 시점에 따라 달라질 수 있다. 실제 Cloudflare·Cloud Run 부하 결과로 해석하지 않는다. 운영 제한값은 변경하지 않았다.

## 2026년 12월 16일 전환 작업

- 전환 전 Cloud Run 웹 리비전은 `mapilog-web-e923ad36-20261216`이다. 운영 소스 e923ad36에 `app.py`, `history_guard.py`, `_public_privacy.html`, `public_info.html`만 반영했다. Cloud Build `7f917d4e-d108-469d-b718-bd54cb21c23d`에서 컨테이너 내부 페이지 검사까지 통과했다. 빌드 이미지 해시는 `sha256:eecbfea57d70cebc7e40eeb4db41011af6e8fd8cc225f957df94603b78f78d7a`이다.
- 경주 조회 개선과 개인정보처리방침 보완 리비전 `mapilog-web-history-efdcd86431`을 15%, 100% 순으로 배포했다. 이 리비전은 원본 인증 강제 전으로 복귀할 때 사용할 수 있다. 원본 인증 리비전은 같은 이미지에 Secret Manager 버전 1과 원본 설정을 연결했다. 비밀 값은 코드와 문서에 기록하지 않는다. Cloudflare에서 규칙을 읽을 수 있는 관리자는 고정 헤더 값도 볼 수 있으므로 접근 권한을 최소화한다.
- SSL/TLS를 Full (strict)로 설정하고 `Mapilog HTTPS origin authentication` 요청 헤더 규칙을 두 호스트의 HTTPS 요청에만 적용했다. 웹 레코드 5개를 21시 50분경 프록시로 전환했다. MX·TXT 6개는 기존 값과 일치했다. robots.txt는 기존 사이트맵을 유지한다.
- `Mapilog bypass dynamic and authorized requests` 캐시 규칙은 아래 조건으로 캐시를 우회한다. HTTP/1.1 요청에서는 헤더 이름의 대소문자를 유지하므로 소문자로 변환한 뒤 비교한다. 공개 CSS는 HIT, 인증 헤더의 일반 표기·소문자·모두 대문자 요청은 각각 DYNAMIC으로 확인했다.

```text
(http.host in {"mapilog.xyz" "www.mapilog.xyz"}) and (not starts_with(http.request.uri.path, "/static/") or any(lower(http.request.headers.names[*])[*] eq "authorization") or not http.request.method in {"GET" "HEAD"})
```

[Cloudflare 헤더 이름 처리](https://developers.cloudflare.com/ruleset-engine/rules-language/fields/reference/http.request.headers.names/) · [원본 인증서 검증](https://developers.cloudflare.com/ssl/origin-configuration/ssl-modes/full-strict/)

### 경주 상세 개선 후 재현

동일 분석 데이터에 대한 여러 화면 요청은 먼저 같은 키로 묶는다. 다른 과거 조회는 동시에 한 개만 DB에서 실행하고 최대 11개가 3초까지 대기한다. 동일 데이터의 화면 변형 대기도 최대 128개, 개별 대기 시간 8초로 제한한다. 전체 DB 작업은 최대 3개이며 과거 조회 비용 제한은 초기 12건과 2초당 1건 충전을 유지한다.

```sh
.venv/bin/python scripts/verify_shared_ip_load.py --scratch "$(mktemp -d)" --simulated-session-latency-ms 1 --simulate-cloudflare
```

로컬 모의 프록시에서 같은 IP의 100명이 10개 경주를 조회했을 때 첫 4,000건과 다음 4,000건 모두 429가 없었다. 각 단계의 상세 300건은 모두 200이었다. 최초의 모의 시험에서 44건, 동일한 임시 도구 재실행에서 47건, 새 CLI로 수정 전 앱을 교차 시험했을 때는 3건의 콜드 429가 나왔다. 실행 시점에 따라 거부 건수가 달라진다. 캐시를 생략한 직접 접속 모드는 정적 파일 요청만으로도 기존 제한에 도달한다. 운영 사이트에 대량 트래픽을 보내지 않았다.

### 운영 검증과 미확인 사항

- Mac의 IPv4 DNS 캐시가 21시 55분경 갱신된 뒤 원본 인증 리비전에 10%, 50%, 100% 순으로 트래픽을 배정했다. 공개 HTTPS 경로에서 상태 확인 200, www 리디렉션 301, 두 호스트의 원본 직접 요청 403과 no-store를 확인했다. HTTP는 HTTPS로 302를 반환했다.
- 로컬과 별개 Google Cloud 네트워크에서 Cloudflare가 관찰한 접속 주소가 다르고 두 경로 모두 동적 원본에 접근함을 확인했다. 비교 작업 `913f1a5c-548a-4b7e-b810-56457e9caa0e`은 원문 IP를 출력하지 않았다. 앱 진단 로그에서 인증된 원본의 IP를 선택한 표본을 확인했다. 같은 공용 IP로 접속하는 기기들은 IP만으로 구별되지 않는다.
- 100% 전환 후 데스크톱·모바일 14개 화면과 정적 자산 8개 체크섬이 통과했다. 검색봇 UA는 길라잡이 200, 기존 차단 대상 수집봇 UA는 403을 받았다. 이는 식별 문자열에 대한 시험이며 실제 검색엔진의 색인을 보장하지 않는다.
- 전환 중 타임아웃이 발생한 사이트맵은 별도 연결 3회 모두 200이었다. 경주 상세와 분석의 403 기록에서 확인한 공개 경주 경로 8건을 정상 프록시로 재검사해 모두 200이었다. 기존 거부 요청의 실제 발신자와 경유 경로는 확인되지 않았다. 원본 인증이 누락된 요청이 늘면 Cloudflare 경유 여부와 DNS부터 비교한다.
- 공개 개인정보처리방침에 조건부 경유와 처리 범위를 추가했다. 실제 수령 법인, 처리 국가, 보관 기간, 재위탁과 국외 이전 근거는 계약과 운영 자료로 별도 확인이 필요하다.

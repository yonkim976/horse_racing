# 마필로그 웹 배포 기록 · 2026년 12월 17일

Cloud Run `mapilog` · 프로젝트 `mapilog-509017` · 리전 `asia-northeast1`

## 진행 상태

2026년 12월 17일 밤(한국 시간) [운영 사이트](https://mapilog.xyz/)를 0% → 10% → 50% → 100% 순으로 전환했다. 회원가입은 공개하지 않았다. 운영자 로그인 설정과 기존 의견 접수, 수집 작업은 유지했다.

- 기본 run.app URL은 비활성 상태로 유지했다. 무트래픽 단계에서는 이미지 격리 실행, 실제 읽기 DB를 연결한 로컬 앱, 대조한 리비전 구성과 Ready 상태로 검증했다. 실제 공개 요청은 10% 전환부터 확인했다.
- 100% 전환 후 상태 확인, 홈, 12월 13일 일정과 경주 상세·분석, 분석글, 강풍마 이야기, 마필·기수·조교사·마주 상세, 이용 안내와 개인정보처리방침 모두 200이었다. 운영자 화면은 303으로 로그인 절차를 요구했다. 회원 로그인·설정·콜백은 모두 404, Cloudflare DYNAMIC, no-store였다. 배포 후 총 21개 경로 중 변경된 정적 파일 세 개의 SHA-256도 원본과 일치했다.
- 새 리비전의 시작과 공개 편집 저장소 조회 성공 이벤트를 확인했다. 실제 관리자 로그인·발행, 의견 제출과 운영 회원가입은 수행하지 않았다. 자동 요청 로그는 선택적으로 보관되므로 오류 집계는 확인한 구간의 로그에 한정한다.

- 모바일 요청 8개에서도 공개 화면 6개가 200이었고 회원 로그인은 404, 운영자 화면은 로그인으로 303이었다. 회원 메뉴가 노출되지 않았다. 전환 직후 확인한 신규 리비전 로그에서 서버 오류는 0건이었다. 이전 리비전 Ready와 인증 콜백 제외 필터 활성 상태도 확인했다.

## 빌드와 배포 범위

- `main`의 `0d02d133670df66e4e2a49c7fe01a6f13521894e`를 기반으로 미커밋 변경 중 `src/horse_racing/web`, `Dockerfile`, `.dockerignore`, `.gcloudignore`, `pyproject.toml`, `uv.lock`만 선별해 대입했다. 매니페스트 SHA-256은 `d610201998c274dc90c9e9e228d36daf340cf00236e795391745d30eaae5f409`이다.
- Cloud Build `1adf91ff-4cc7-497a-82cd-502e43130cfc`는 격리 이미지의 스모크 테스트와 이미지 푸시 전용이다. 이미지는 `asia-northeast1-docker.pkg.dev/mapilog-509017/mapilog/mapilog@sha256:d1ab460ffd33eda5df9aa83c7d97a82d6f454d484987ac5c227dfc3af8d34102`이며, 새 리비전은 `mapilog-web-reader-d610201998c2`다.
- 자동 테스트는 Python 379개 통과, 경고 1건과 Node 28개 통과다.

## 런타임과 개인정보 보호

새 서비스 계정 `mapilog-web-runtime`에는 기존 feedback DB, signing key, article writer, CA, `web-cf-origin`과 새 reader DB에 해당하는 Secret 6개의 읽기 권한만 부여했다. 프로젝트 수준 권한은 부여하지 않았다. `HORSE_RACING_DATABASE_URL`과 `HORSE_RACING_WEB_DATABASE_URL`은 모두 `mapilog-web-reader-database-url:1`을 참조한다.

`MAPILOG_MEMBER_ENABLED=0`이며 회원 비밀과 원고는 연결하지 않았다. Cloud Logging `_Default`에 `mapilog-oauth-callback-privacy` 제외를 추가하고 Uvicorn access log를 껐다.

## 회원 공개 전 남은 작업

회원 기능 활성화와 운영 비밀·원고 연결, 운영 Google 콜백과 실제 계정 로그인, 인스턴스 간 세션, 회원과 비회원 접근 및 원본·Cloudflare 캐시 분리를 검증해야 한다. 개인정보 처리방침과 연령 검토 등 공개 조건도 확인한다. 상세 절차는 [회원 로그인 출시 체크리스트](MAPILOG_MEMBER_LOGIN_CHECKLIST_KO.md)와 [개인정보 방침 검토](MAPILOG_MEMBER_PRIVACY_REVIEW_KO.md)를 따른다. 기존 문서의 배포 상태 표현은 이 배포 기록의 진행 상태를 기준으로 확인한다.

## 트래픽 복구

기존 리비전은 이전 서비스 계정과 넓은 DB 권한을 다시 사용한다. 복구 시 회원 비활성 상태를 유지하고 조회 권한을 재점검한다. 복구 대상은 `mapilog-web-migration-7c55b5bf777c`다. 적용 직전 현재 트래픽과 대상 리비전의 준비 상태를 확인하고, 복구 후 트래픽과 대표 공개 화면을 재확인한다.

```sh
gcloud run services describe mapilog --project=mapilog-509017 \
  --region=asia-northeast1 --format='json(status.traffic)'
gcloud run revisions describe mapilog-web-migration-7c55b5bf777c \
  --project=mapilog-509017 --region=asia-northeast1 \
  --format='json(status.conditions,spec.containers[0].image)'
gcloud run services update-traffic mapilog --project=mapilog-509017 \
  --region=asia-northeast1 --to-revisions=mapilog-web-migration-7c55b5bf777c=100
```

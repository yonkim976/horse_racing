# 마필로그 웹 배포 기록 · 2026년 12월 15일

Cloud Run `mapilog` · 프로젝트 `mapilog-509017` · 리전 `asia-northeast1` · [운영 사이트](https://mapilog.xyz)

## 배포 이력

| 트래픽 확인 시각 (KST) | 리비전 | 커밋 | Cloud Build ID | 이미지 다이제스트 |
| --- | --- | --- | --- | --- |
| 21:45:45 | `mapilog-web-dac88158-20261215` | `dac88158` | `93f6db7b-5493-429c-b143-a5d3b0b85c3f` | `sha256:c561ab74f5668b114171057c1b53d24bc92c63b94f798297d0c4e957ce48a383` |
| 22:11:47 | `mapilog-web-05b4d5e7-20261215` | `05b4d5e7` | `be9c5812-fc69-4a0c-8cdb-d031b9778334` | `sha256:d2ab84f1a7bd6648e842b1d68323db5bdfeee374cfc26b44861c64c46c6a6366` |

트래픽은 `mapilog-article-silk-v29-20261213`에서 첫 번째 리비전으로, 이어 두 번째 리비전으로 이동했다. 두 후보 모두 무트래픽 배포에서 `Ready`, 지정한 이미지 다이제스트, 이전 리비전 100%와 기존 런타임 설정을 확인했다. 전환 후에는 각 새 리비전이 100%를 받았고 런타임 설정 비교가 통과했다. 마지막 확인 시점에는 `mapilog-web-05b4d5e7-20261215`가 100%였다.

## 반영 범위

- `dac88158`에서 홈과 공통 메뉴, 일정·경주 상세·분석 화면과 경주 결과·구간 기록 표시를 개편했다. 존재하지 않는 경주 ID를 지정하면 상세·분석에서 404를 반환하고, 모바일에서도 전체 경주 기록으로 이동할 수 있다. 마필·관계자·경주로·거리 화면과 분석글, 길라잡이·마필 이야기·데이터·이용 안내를 정리했다. 자체 호스팅 글꼴, 개인정보처리방침, 두 항목 동의에 따른 방문 통계 로딩을 반영했다.
- `05b4d5e7`에서 공통 푸터의 시험 운영 문구를 정리했다. 이용 안내·개인정보처리방침·의견 남기기·쿠키 설정을 푸터에 모았다. 홈의 ‘마필로그 유튜브’는 채널로 연결한다. Android Chrome에서 홈의 지원 대상 유튜브 링크를 누르면 앱으로 열기를 시도하고, 앱을 열 수 없으면 원래 HTTPS 주소로 이동한다. iOS와 PC는 HTTPS 링크를 사용한다.

## 검증 기록과 재검증

- 두 Cloud Build에서 비루트 컨테이너와 네트워크를 차단한 SQLite 표본으로 `/health`, 경주·마필 상세, 대표 공개 화면과 이미지에 포함된 정적 자산을 점검했다. 두 번째 배포의 로컬 웹 테스트는 616개가 통과했다. FastAPI TestClient의 `httpx` 사용 중단 경고 1건이 있었다.
- 운영 재검증은 [상태 확인](https://mapilog.xyz/health)과 홈(`/`), `/guide`, `/privacy`, `/schedule?date=2026-12-13`, `/races/55655?view=full`, `/stories/gangpungma`, `/articles`를 데스크톱과 모바일에서 열어 HTTP 200을 확인한다. 일정에서 경주 상세와 실제 출전마 상세로 이동한다. 공통 푸터의 네 항목과 홈 유튜브 채널 연결, 통계 기본 상태에서 GTM 미로딩을 확인한다.
- `05b4d5e7` 배포 자산은 공개 응답과 해당 커밋 원본의 SHA-256을 비교한다. 아래 예시의 두 값이 일치해야 한다. 같은 방식으로 `analytics-consent.js?v=3`, `analytics-consent.css?v=3`, `mapilog-shell.css?v=5`도 확인할 수 있다.

```sh
curl -fsS 'https://mapilog.xyz/static/css/site-footer.css?v=4' | shasum -a 256
git show '05b4d5e7:src/horse_racing/web/static/css/site-footer.css' | shasum -a 256
curl -fsS 'https://mapilog.xyz/static/js/home-follow.js?v=6' | shasum -a 256
git show '05b4d5e7:src/horse_racing/web/static/js/home-follow.js' | shasum -a 256
```

- 실기기에서 앱 설치 여부에 따른 유튜브 연결과 실제 운영 GTM·GA4 전송은 별도 확인 항목이다. 동의 상태별 재검증 방법은 [개인정보와 방문 통계 운영 기록](MAPILOG_WEB_PRIVACY.md)에 있다. 의견 창은 열기·닫기까지 확인하고 실제 제출이 필요한 경우 테스트 환경을 사용한다.

## 트래픽 복구

푸터나 유튜브 링크 변경으로 문제가 생기면 `05b4d5e7` 직전의 `mapilog-web-dac88158-20261215`를 복구 대상으로 사용한다. 첫 웹 개편까지 되돌려야 하면 `mapilog-article-silk-v29-20261213`을 선택한다. 적용 직전 실제 트래픽과 대상 리비전의 `Ready` 상태를 확인한다.

```sh
revision=mapilog-web-dac88158-20261215
gcloud run services describe mapilog --project=mapilog-509017 \
  --region=asia-northeast1 --format='json(status.traffic)'
gcloud run revisions describe "$revision" --project=mapilog-509017 \
  --region=asia-northeast1 --format='json(status.conditions,spec.containers[0].image)'
```

대상이 맞으면 위에서 선택한 리비전으로 100% 전환한다. 같은 조회로 실제 비율을 재확인하고 `/health`, 홈, 일정과 대표 경주 상세를 다시 점검한다.

```sh
gcloud run services update-traffic mapilog --project=mapilog-509017 \
  --region=asia-northeast1 --to-revisions="${revision}=100"
```

트래픽 복구 후에는 선택한 리비전의 이미지로 요청을 처리한다. DB와 GA4·GTM 콘솔에서 한 변경은 각 서비스에서 확인한다. 다시 빌드할 때는 기본 작업 폴더의 미반영 변경이 유입되지 않도록 검토한 커밋과 빌드 범위를 확인한다. 일반 배포 절차는 [Cloud Run 운영 문서](DEPLOYMENT_CLOUD_RUN.md)를 참고한다.

# 마필로그 검색 개선 · 2026-12-16

## 변경 내용

- 홈페이지의 제목과 설명에 한국 경마 일정·결과, 경주 예측과 분석 범위를 명시했다. JSON-LD에서 `WebSite`와 마필로그 발행 조직을 연결하고 공식 YouTube 채널을 `sameAs`에 넣었다.
- 경마 길라잡이, 마필 이야기, 분석글, 마필로그 노트의 공개 상세 페이지에 `Article`과 `BreadcrumbList`를 연결했다. PC와 모바일은 동일한 표준 URL과 발행 조직을 사용한다. 길라잡이에는 한국마사회 자료명과 경주 기록 링크를, 마필 이야기에는 주요 경주 기록과 다큐멘터리 링크를 표시했다. 분석글의 공개 근거 링크와 노트의 자료 출처는 화면에서 계속 확인할 수 있다.
- 분석글에는 저장된 발행·수정 일시를, 노트에는 화면에 표시된 발행일을 사용한다. 발행일이 없는 길라잡이와 마필 이야기는 해당 필드를 생략한다. 경주일과 집계일을 발행일로 추정하지 않는다.
- 기본 `/sitemap.xml`에 `/racing-data`와 앱에 포함된 공개 노트 상세를 추가했다. XML은 앱 시작 시 생성하므로 해당 사이트맵 요청에 DB 조회가 없다. 기존 하위 사이트맵과 캐시를 유지한다.

## 수집 정책과 운영 로그

9월 표본에서 Serpstat UA 요청 1,327건이 약 641.6MB의 웹 응답을 발생시켰다. 관측 시간 평균은 분당 약 7.1건이었다. 웹 응답량과 Supabase 전송량은 별도 지표로 본다.

이번 변경은 대량 수집 봇의 조기 차단, 원본 접근 검사, 경로별·공통 요청 한도와 캐시 정책을 유지한다. Google, 네이버, Bing, OAI-SearchBot의 기존 공개 접근 범위도 유지한다. 필터·탭과 비공개 경로에 기존 `noindex` 정책을 적용한다.

12월 16일 확인한 직전 24시간 표본에서 구 리비전 `mapilog-article-silk-v29-20261213`은 12월 15일 18:05~18:33 KST에 503 113건, 504 27건을 기록했다. 오류 중 110건의 경로는 `/analysis`였다. UA 집계에는 Amzn-SearchBot 3건과 Applebot 1건이 있었으며 봇과 오류의 인과는 미확정이다. 같은 24시간 표본 중 현행 리비전 배포 후 관측 구간에는 해당 오류가 나타나지 않았다. 두 리비전의 관측 시간이 달라 성능을 직접 비교하기 어렵다.

## 검증

동일한 SQLite 샘플과 `TestClient`로 `5182561c`와 로컬 수정본을 비교했다. `/analysis`, `/races/1`, `/horses/003001`의 SQL 실행 횟수는 각각 25회, 14회, 30회로 동일했고 비압축 응답 크기는 모두 기존 이하로 유지됐다. 홈페이지, `/racing-guide/2`, 기본 `/sitemap.xml`의 SQL 실행 횟수는 각각 7회, 0회, 0회로 유지됐고 비압축 응답은 각각 약 1KB, 약 2.8KB, 132바이트 증가했다. 이 수치는 로컬 표본에서 측정했다.

```sh
.venv/bin/python -m pytest -q \
  tests/test_web_seo.py tests/test_racing_data.py tests/test_racing_guide.py \
  tests/test_horse_stories.py tests/test_race_articles.py \
  tests/test_crawler_protection.py tests/test_web_cost_cache.py \
  tests/test_web_security_integration.py tests/test_web_request_policy.py
```

- 로컬에서는 PC·모바일의 표준 URL, JSON-LD와 본문 일치, 확인된 날짜만 출력하는지, 기본 사이트맵의 DB 미사용, 공개 검색 봇 접근과 차단·한도 정책을 확인한다.
- 배포 후에는 실제 검색 검사 도구에서 대표 페이지와 사이트맵을 확인한다. 검색 수집, 색인과 AI 검색 노출은 각각 추적한다. 리비전·경로별 429와 5xx, 캐시 적중률, 웹과 DB 전송량을 함께 확인한다.

참고 문서 [Google AI 검색 최적화](https://developers.google.com/search/docs/fundamentals/ai-optimization-guide) · [Google Article 구조화 데이터](https://developers.google.com/search/docs/appearance/structured-data/article) · [OpenAI 크롤러 안내](https://developers.openai.com/api/docs/bots)

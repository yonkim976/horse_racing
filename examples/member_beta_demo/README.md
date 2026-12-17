# 마필로그 회원 베타 원고 전달

이 폴더는 회원 베타 화면 검증용 가상 원고입니다. `2026-12-18-busan-8r`은 로컬 미리보기 주소에 사용하는 예시 식별자입니다. 마명, 등록번호, 발주 시각, 거리, 등급, 추천마와 해설 수치는 가상입니다. 경주별로 공개 원고와 회원 원고를 별도 UTF-8 JSON 파일로 전달하고, 출전 상태는 `race_state.json`으로 전달합니다. 같은 경주 주소를 사용하려면 세 파일의 `slug`를 맞춥니다.

비공개 검토 원고는 Git과 빌드에서 제외한 `examples/member_beta/`에 두고 `.venv/bin/python scripts/member_beta_preview.py --example-dir examples/member_beta`로 확인합니다. 공개 예시 폴더에는 실제 원고를 넣지 않습니다.

## 공통 입력

| 항목 | 입력값 |
| --- | --- |
| `schema_version` | 정수 `1` |
| `kind` | 공개 원고에 `public`, 회원 원고에 `member` |
| `slug` | `YYYY-MM-DD-busan-8r` 형태. 부산 1~10경주를 지원합니다. |
| `revision` | 같은 출전 상태를 대조할 수 있는 버전명. 예시 세 파일은 모두 `demo-busan-8-v1`입니다. |
| `preview_only` | 미리보기 원고는 `true` |
| `as_of` | 확인한 자료의 기준 시각. 날짜와 `T`, 한국 표준시 `+09:00`을 포함합니다. |

## 공개 원고

[공개 원고 예시](public.json)

- `race`에 경주일 `race_date`, 한국 표준시 발주 예정 `start_time` (`HH:MM`), 거리 `distance_m`, 확인한 등급 `grade`를 적습니다. `race_date`를 주소의 날짜와 맞춥니다. 미확인 등급은 `grade`를 생략합니다.
- `question`은 경주 핵심 질문입니다. `recommendations`에는 확정 원고의 5두를 `{number, name}`으로 적어서 마번 오름차순으로 전달합니다. 공개 추천 목록에는 편집 순위를 넣지 않습니다.
- `pace`의 `kind`는 예상 `projected` 또는 실측 `measured`입니다. `stages`에는 근거가 있는 지점과 `text`를 담습니다. 지점 순서는 `early_200` → `to_go_600` → `to_go_400` → `to_go_200` → `finish`입니다. 말의 위치 근거를 확인한 지점에서만 `horses`에 마번 배열을 넣습니다. 가상 예시는 각 지점의 관찰 문장만 사용합니다. 지점 자료가 없으면 `pace`를 생략하고 `key_point`와 `failure_condition`에 근거가 있는 설명과 예상이 달라질 조건을 적습니다.
- `member_teaser`에는 심층 해설에서 살펴볼 구간, 기록 차이 또는 변수를 한 문장으로 소개합니다. `methodology`에는 사용한 추정, 자동화 역할과 자료 한계를 풀어 씁니다. 두 항목은 근거가 있을 때 넣습니다. 공개 원고 파일에는 회원 전문과 회원 해설의 준비 상태를 담지 않습니다.

## 회원 원고

[회원 원고 예시](member.json)

- `status`는 해설 제공이 준비된 `ready` 또는 `unpublished`입니다. `roster`에는 해당 버전에서 확인한 전체 유효 출전마를 `{number, horse_id}`로 입력합니다. `horse_id`는 앞자리 0을 보존하는 말 식별 문자열입니다. `status`가 `unpublished`일 때는 `sections`와 `metrics`를 생략합니다.
- `sections`에 근거가 확인된 항목만 적습니다. 화면 순서는 `judgment` 마필로그의 판단, `pace_analysis` 구간별로 볼 장면, `comparison` 기록과 전개 모의 비교, `variables` 판단이 달라지는 조건, `changes` 당일 바뀐 점입니다. `ready` 원고에는 한 항목 이상이 필요합니다.
- 회원 원고와 공개 베타 글·예고에서 구체적인 승식과 마번 조합을 제외합니다. 서버는 이전 `combinations` 필드가 있는 원고와 베타 본문·수치 이름·예고에 명시적인 승식 용어나 조합 표기가 있는 원고를 거부합니다. 기존 원고의 기록과 출처를 활용해 구간별 관찰과 예상이 달라지는 조건을 다시 쓰고, 발행 전에 문장 전체를 확인합니다.
- `changes`의 각 항목에는 변경 항목 `item`, 수정 전 `before`, 수정 후 `after`, 근거 `reason`, 한국 표준시 확인 시각 `checked_at`을 적습니다. 주로 상태와 마체중은 발표 뒤에 확인 시각과 함께 반영합니다.
- 확률을 다룰 때 `metrics`에 추정 대상 `label`, 기록 기반 추정 `record_estimate` 또는 전개 모의 `pace_simulation`인 `kind`, 백분율 `value_pct`, 한국 표준시 기준 `as_of`, 출처 `source`를 기록합니다. 수치의 이름과 기준 시각을 독자 화면에 표시하고 내부 자료 경로와 모델 식별자는 원고 검증에 사용합니다. 추정 전제나 지표가 다르면 각각의 의미를 풀어 적습니다.

## 출전 상태와 임시 미발행

[출전 상태 예시](race_state.json)

- `race_state.json`의 `slug`, `revision`, 현재 `roster`와 `ready`를 서버가 해설을 내보내기 전에 확인합니다. `ready`가 `false`면 독자는 공개 원고와 준비 중 상태를 봅니다. 준비 상태만 확인하는 과정에서는 회원 원고 파일을 열지 않습니다.
- 출전취소나 기수·부담중량 변경을 확인하면 상태의 `revision`을 새 버전으로 바꾸고 `ready`를 `false`로 둡니다. 출전취소는 `roster`에도 반영합니다. 회원 원고는 새 출전 상태에서 다시 검토하고, 같은 `revision`과 같은 유효 출전마 `{number, horse_id}` 전체 목록을 입력합니다. 공개 원고도 해당 버전으로 검토한 뒤 `ready`를 `true`로 올립니다.
- 세 파일은 경주별 폴더 하나에 둘 수 있습니다. 운영에 넘길 실제 회원 원고 파일에는 서버 측 접근 제어를 적용하고 정적 파일 경로, 공개 원고 JSON, 배포용 공개 에셋에서 제외합니다.

## 로컬 확인

`runner_names.json`은 로컬 화면 검증에 사용하는 가상 등록번호와 마명의 대응표입니다.

저장소 루트에서 파일별 검증을 실행합니다. 이 명령은 파일 형식만 검증합니다. 로컬 미리보기에서 버전과 출전마 일치 여부, 로그인 화면을 확인합니다.

```sh
.venv/bin/python -m horse_racing.web.member_content public examples/member_beta_demo/public.json
.venv/bin/python -m horse_racing.web.member_content member examples/member_beta_demo/member.json
.venv/bin/python -m horse_racing.web.member_content race-state examples/member_beta_demo/race_state.json
.venv/bin/python -m pytest -q tests/test_member_content.py
.venv/bin/python scripts/member_beta_preview.py
```

미리보기 주소는 [로컬 부산 8경주](http://127.0.0.1:8765/articles/2026-12-18-busan-8r)입니다. 다른 파일 세트는 `--example-dir <folder>`로 지정합니다. 로컬 서버는 격리된 데이터베이스와 테스트 계정을 사용합니다.

## 가상 수치의 설정

가상 구간 기록으로 계산한 값을 23.7%, 직선 진로 확보를 가정한 모의 값을 32.6%로 설정합니다. 두 값의 추정 대상은 가상 8번 예시달그림의 3착 이내 확률입니다. 47.2%는 같은 모의의 순위 변화 예시로, 결승 400m 전보다 도착 순위가 한 자리 이상 올라가는 경우를 뜻합니다.

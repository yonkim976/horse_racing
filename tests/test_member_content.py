import json
from pathlib import Path

import pytest

from horse_racing.web import member_content

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "member_beta_demo"


def _example(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def test_examples_preserve_the_handoff_and_separate_visibility():
    public = _example("public.json")
    member = _example("member.json")
    state = _example("race_state.json")
    assert member_content.validate_public_content(public) == public
    assert member_content.validate_member_content(member) == member
    assert member_content.validate_race_state(state) == state
    assert all(public[key] == member[key] == state[key] for key in ("slug", "revision"))
    assert public["preview_only"] is member["preview_only"] is state["ready"] is True
    assert state["roster"] == member["roster"]
    assert [horse["number"] for horse in public["recommendations"]] == [3, 4, 5, 8, 9]
    assert [metric["value_pct"] for metric in member["metrics"]] == [23.7, 32.6, 47.2]
    assert all("horses" not in stage for stage in public["pace"]["stages"])
    assert "sections" not in public and "metrics" not in public and "ready" not in public


def test_public_allows_text_without_stage_data():
    public = _example("public.json")
    del public["pace"]
    del public["race"]["grade"]
    public["slug"] = "2026-12-18-busan-10r"
    assert member_content.validate_public_content(public) == public


@pytest.mark.parametrize(
    "slug", ["2026-12-18-busan-11r", "2026-12-18-seoul-8r", "2026-02-30-busan-1r"]
)
def test_slug_is_a_real_date_and_a_supported_busan_race(slug):
    for name, validator in (
        ("public.json", member_content.validate_public_content),
        ("member.json", member_content.validate_member_content),
        ("race_state.json", member_content.validate_race_state),
    ):
        payload = _example(name)
        payload["slug"] = slug
        with pytest.raises(ValueError, match="slug"):
            validator(payload)


def test_public_validates_race_date_and_pick_order():
    public = _example("public.json")
    public["race"]["race_date"] = "2026-12-19"
    with pytest.raises(ValueError, match="주소의 날짜"):
        member_content.validate_public_content(public)
    public["race"]["race_date"] = "2026-12-18"
    public["recommendations"].reverse()
    with pytest.raises(ValueError, match="추천 5두"):
        member_content.validate_public_content(public)


def test_public_rejects_nested_member_fields():
    public = _example("public.json")
    public["pace"]["stages"][0]["combinations"] = [{"bet_type": "quinella", "horses": [2, 6]}]
    with pytest.raises(ValueError, match=r"pace\.stages\.0\.combinations"):
        member_content.validate_public_content(public)


def test_public_rejects_early_measurement_and_wrong_pace_order():
    public = _example("public.json")
    public["pace"]["kind"] = "measured"
    with pytest.raises(ValueError, match="발주 전"):
        member_content.validate_public_content(public)
    public["as_of"] = "2026-12-18T08:15:00+00:00"
    with pytest.raises(ValueError, match=r"UTC 오프셋 \+09:00"):
        member_content.validate_public_content(public)
    public["as_of"] = "2026-12-18T17:15:00+09:00"
    assert member_content.validate_public_content(public) == public
    public["pace"]["stages"].reverse()
    with pytest.raises(ValueError, match="전개 지점"):
        member_content.validate_public_content(public)


def test_unpublished_member_document_omits_sections_and_metrics():
    member = _example("member.json")
    member["status"] = "unpublished"
    with pytest.raises(ValueError, match="미발행 원고"):
        member_content.validate_member_content(member)
    del member["sections"], member["metrics"]
    assert member_content.validate_member_content(member) == member


def test_member_rejects_legacy_combinations():
    member = _example("member.json")
    member["sections"]["combinations"] = [
        {"bet_type": "quinella", "horses": [2, 6], "condition": "검증 문구"},
    ]
    with pytest.raises(ValueError, match=r"sections\.combinations"):
        member_content.validate_member_content(member)


@pytest.mark.parametrize("copy", ["복 승 2번과 6번", "２번→６번", "2-6-7.", "추천 조합"])
def test_member_copy_and_public_teaser_reject_betting_notation(copy):
    member = _example("member.json")
    public = _example("public.json")
    with pytest.raises(ValueError, match="member_teaser.*승식·마번 조합"):
        member_content.validate_public_content({**public, "member_teaser": copy})
    with pytest.raises(ValueError, match="key_point.*승식·마번 조합"):
        member_content.validate_public_content({**public, "key_point": copy})
    public["pace"]["stages"][0]["text"] = copy
    with pytest.raises(ValueError, match=r"pace\.stages\.0\.text.*승식·마번 조합"):
        member_content.validate_public_content(public)
    with pytest.raises(ValueError, match=r"sections\.judgment.*승식·마번 조합"):
        member_content.validate_member_content({**member, "sections": {"judgment": copy}})
    member["metrics"][0]["label"] = copy
    with pytest.raises(ValueError, match=r"metrics\.0\.label.*승식·마번 조합"):
        member_content.validate_member_content(member)


def test_analysis_copy_allows_racing_observations_and_measurements():
    member = _example("member.json")
    member["sections"]["comparison"] = (
        "2026-12-17 기준 1번과 6번을 비교합니다. 6번은 직전 1,800m에서 1·2·3위를 오갔고 "
        "이번에는 마지막 200m에서 뒤와의 간격 5–10m를 유지하는지 확인합니다."
    )
    assert member_content.validate_member_content(member) == member


def test_member_metric_requires_a_finite_value_source_and_timezone():
    member = _example("member.json")
    metric = member["metrics"][0]
    metric["value_pct"] = float("nan")
    with pytest.raises(ValueError, match="value_pct"):
        member_content.validate_member_content(member)
    metric["value_pct"] = 23.7
    metric["as_of"] = "2026-12-17T14:00:00"
    with pytest.raises(ValueError, match="UTC 오프셋"):
        member_content.validate_member_content(member)
    metric["as_of"] = "2026-12-17T16:00:00+09:00"
    with pytest.raises(ValueError, match="수치 기준 시각"):
        member_content.validate_member_content(member)
    metric["as_of"] = "2026-12-17T14:00:00+09:00"
    del metric["source"]
    with pytest.raises(ValueError, match=r"metrics\.0\.source"):
        member_content.validate_member_content(member)


def test_member_change_requires_a_difference_reason_and_check_time():
    member = _example("member.json")
    change = {
        "item": "테스트 항목",
        "before": "확인 중",
        "after": "확인 중",
        "reason": "검증용",
        "checked_at": "2026-12-17T14:00:00+09:00",
    }
    member["sections"]["changes"] = [change]
    with pytest.raises(ValueError, match="수정 전후"):
        member_content.validate_member_content(member)
    change["after"] = "확인 완료"
    change["checked_at"] = "2026-12-17T16:00:00+09:00"
    with pytest.raises(ValueError, match="변경 확인 시각"):
        member_content.validate_member_content(member)
    change.update(reason="검증 조합 2→6", checked_at="2026-12-17T14:00:00+09:00")
    with pytest.raises(ValueError, match=r"sections\.changes\.0\.reason.*승식·마번 조합"):
        member_content.validate_member_content(member)


def test_cli_rejects_duplicate_json_keys(tmp_path, monkeypatch, capsys):
    path = tmp_path / "public.json"
    path.write_text('{"kind":"member","kind":"public"}', encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["member_content", "public", str(path)])
    with pytest.raises(SystemExit) as error:
        member_content.main()
    assert error.value.code == 1
    assert "중복 키" in capsys.readouterr().err

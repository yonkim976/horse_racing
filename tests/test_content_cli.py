import json

import pytest
from sqlalchemy.engine import Engine

from horse_racing import content_cli


@pytest.fixture
def guide():
    return {
        "kind": "guide",
        "slug": "12",
        "title": "경주 기록 읽기",
        "summary": "기록표에 나오는 용어를 살펴봅니다.",
        "blocks": [{"type": "paragraph", "text": "경주 기록을 비교합니다."}],
        "sources": [],
    }


def _write_json(path, document):
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return str(path)


def _success(capsys, *args):
    result = content_cli.main(list(args))
    output = capsys.readouterr()
    assert result == 0, output.err
    return json.loads(output.out)


def _failure(capsys, *args):
    result = content_cli.main(list(args))
    output = capsys.readouterr()
    assert result == 1
    assert output.out == ""
    assert output.err
    return output.err


def _assert_head(result, latest, published, version):
    assert result["latest_revision"] == latest
    assert result["published_revision"] == published
    assert result["version"] == version


def test_validate_and_preview_without_a_database(monkeypatch, capsys, tmp_path, guide):
    def unexpected_connection(*args, **kwargs):
        pytest.fail("A local document operation tried to connect to a database")

    monkeypatch.setattr(Engine, "connect", unexpected_connection)
    source = _write_json(tmp_path / "guide.json", guide)
    output = tmp_path / "guide.html"
    assert isinstance(_success(capsys, "validate", source), dict)
    _success(capsys, "preview", source, "--output", str(output))
    preview = output.read_text(encoding="utf-8")
    assert guide["title"] in preview

    other = _write_json(tmp_path / "other.json", {**guide, "title": "수정 원고"})
    _failure(capsys, "preview", other, "--output", str(output))
    assert output.read_text(encoding="utf-8") == preview
    _failure(capsys, "validate", _write_json(tmp_path / "invalid.json", {"kind": "guide"}))


def test_sqlite_publication_flow(capsys, tmp_path, guide):
    target = ("--sqlite", str(tmp_path / "editorial.sqlite3"))
    identity = ("guide", "12")
    confirmation = ("--confirm", "guide/12")
    source = _write_json(tmp_path / "guide.json", guide)
    revised = {**guide, "title": "경주 기록과 흐름 읽기"}
    second_source = _write_json(tmp_path / "guide-v2.json", revised)

    _assert_head(_success(capsys, *target, "draft", source, "--expected-version", "0"), 1, None, 1)
    _assert_head(_success(capsys, *target, "draft", source, "--expected-version", "0"), 1, None, 1)
    assert _success(capsys, *target, "read", *identity, "--revision", "1") == guide
    _failure(capsys, *target, "read", *identity, "--published")

    _failure(
        capsys,
        *target,
        "publish",
        *identity,
        "--revision",
        "1",
        "--expected-version",
        "1",
        "--confirm",
        "guide/13",
    )
    _assert_head(_success(capsys, *target, "status", *identity), 1, None, 1)
    _assert_head(
        _success(
            capsys,
            *target,
            "publish",
            *identity,
            "--revision",
            "1",
            "--expected-version",
            "1",
            *confirmation,
        ),
        1,
        1,
        2,
    )
    _assert_head(
        _success(capsys, *target, "draft", second_source, "--expected-version", "2"), 2, 1, 3
    )
    assert _success(capsys, *target, "read", *identity, "--published") == guide
    _failure(
        capsys,
        *target,
        "publish",
        *identity,
        "--revision",
        "2",
        "--expected-version",
        "2",
        *confirmation,
    )
    _assert_head(_success(capsys, *target, "status", *identity), 2, 1, 3)
    _assert_head(
        _success(
            capsys,
            *target,
            "publish",
            *identity,
            "--revision",
            "2",
            "--expected-version",
            "3",
            *confirmation,
        ),
        2,
        2,
        4,
    )
    assert _success(capsys, *target, "read", *identity, "--published") == revised

    _assert_head(
        _success(
            capsys,
            *target,
            "publish",
            *identity,
            "--revision",
            "1",
            "--expected-version",
            "4",
            *confirmation,
        ),
        2,
        1,
        5,
    )
    assert _success(capsys, *target, "read", *identity, "--published") == guide
    _assert_head(
        _success(capsys, *target, "unpublish", *identity, "--expected-version", "5", *confirmation),
        2,
        None,
        6,
    )
    _failure(capsys, *target, "read", *identity, "--published")
    assert _success(capsys, *target, "read", *identity, "--revision", "2") == revised


@pytest.mark.parametrize(
    "args",
    [
        ["draft", "guide.json"],
        ["read", "guide", "12"],
        ["read", "guide", "12", "--revision", "1", "--published"],
        ["publish", "guide", "12", "--expected-version", "1", "--confirm", "guide/12"],
        ["publish", "guide", "12", "--revision", "1", "--expected-version", "1"],
        ["unpublish", "guide", "12", "--expected-version", "1"],
    ],
)
def test_required_options_are_parsed_before_opening_a_database(tmp_path, args):
    database = tmp_path / "editorial.sqlite3"
    with pytest.raises(SystemExit) as error:
        content_cli.main(["--sqlite", str(database), *args])
    assert error.value.code == 2
    assert not database.exists()


def test_database_target_must_be_explicit(monkeypatch, capsys):
    def unexpected_connection(*args, **kwargs):
        pytest.fail("A database command selected an implicit database")

    monkeypatch.setattr(Engine, "connect", unexpected_connection)
    monkeypatch.setenv(
        "HORSE_RACING_CONTENT_WRITER_DATABASE_URL",
        "postgresql+psycopg://mapilog_content_writer:placeholder@localhost/editorial",
    )
    try:
        result = content_cli.main(["status", "guide", "12"])
    except SystemExit as error:
        assert error.code == 2
    else:
        assert result == 1
    assert capsys.readouterr().err


@pytest.mark.parametrize(
    ("username", "query"), [("postgres", ""), ("mapilog_content_writer", "?user=postgres")]
)
def test_production_requires_the_dedicated_writer_role(monkeypatch, capsys, username, query):
    def unexpected_connection(*args, **kwargs):
        pytest.fail("A production command tried to connect with an unauthorized role")

    monkeypatch.setattr(Engine, "connect", unexpected_connection)
    secret = "sample-secret-value"
    monkeypatch.setenv(
        "HORSE_RACING_CONTENT_WRITER_DATABASE_URL",
        f"postgresql+psycopg://{username}:{secret}@localhost/editorial{query}",
    )
    error = _failure(capsys, "--production", "status", "guide", "12")
    assert secret not in error


def test_production_loads_only_the_dedicated_configuration(monkeypatch, capsys, tmp_path):
    setting = "HORSE_RACING_CONTENT_WRITER_DATABASE_URL"
    dedicated = (
        "postgresql+psycopg://mapilog_content_writer:placeholder@dedicated.invalid/editorial"
    )
    observed_hosts = []

    def record_connection(engine):
        observed_hosts.append(engine.url.host)
        raise OSError("Test intercepted the database connection")

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(setting, raising=False)
    monkeypatch.setenv("HORSE_RACING_DATABASE_URL", dedicated)
    monkeypatch.setattr(Engine, "connect", record_connection)
    (tmp_path / ".env").write_text(f"{setting}={dedicated}\n", encoding="utf-8")
    _failure(capsys, "--production", "status", "guide", "12")
    assert observed_hosts == []

    (tmp_path / ".env.content").write_text(f"{setting}={dedicated}\n", encoding="utf-8")
    _failure(capsys, "--production", "status", "guide", "12")
    assert observed_hosts == ["dedicated.invalid"]

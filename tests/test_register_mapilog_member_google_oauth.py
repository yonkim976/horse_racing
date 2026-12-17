import json
import subprocess
from unittest.mock import Mock

import pytest

from scripts import register_mapilog_member_google_oauth as registration

CLIENT_ID = "123456789012-offline-fixture-clientid.apps.googleusercontent.com"
CLIENT_SECRET = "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"
PROJECT_FLAG = "--project=mapilog-509017"
CLIENT_ID_NAME = "mapilog-member-google-client-id"
CLIENT_SECRET_NAME = "mapilog-member-google-client-secret"
CALLBACK = "https://mapilog.xyz/member/auth/callback"


@pytest.fixture
def oauth_document():
    return {
        "web": {
            "project_id": "mapilog-509017",
            "redirect_uris": [CALLBACK],
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
        },
    }


@pytest.fixture
def client_file(tmp_path, oauth_document):
    path = tmp_path / "client.json"
    path.write_text(json.dumps(oauth_document), encoding="utf-8")
    return path


@pytest.fixture
def gcloud(monkeypatch):
    command = Mock(return_value=subprocess.CompletedProcess([], 0, stdout=""))
    monkeypatch.setattr(registration.subprocess, "run", command)
    return command


def test_default_only_validates_and_keeps_credentials_out_of_output(client_file, gcloud, capsys):
    assert registration.main([str(client_file)]) == 0
    gcloud.assert_not_called()
    out, err = capsys.readouterr()
    assert "--apply" in out
    assert CLIENT_ID not in out + err
    assert CLIENT_SECRET not in out + err


def test_explicit_empty_javascript_origins_are_valid(client_file, oauth_document, gcloud):
    oauth_document["web"]["javascript_origins"] = []
    client_file.write_text(json.dumps(oauth_document), encoding="utf-8")

    assert registration.main([str(client_file)]) == 0
    gcloud.assert_not_called()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("project_id", "other-project"),
        ("redirect_uris", []),
        ("redirect_uris", [CALLBACK, CALLBACK]),
        ("redirect_uris", [CALLBACK + "/"]),
        ("redirect_uris", CALLBACK),
        ("javascript_origins", ["https://mapilog.xyz"]),
        ("javascript_origins", None),
        ("client_id", CLIENT_ID + "\n"),
        ("client_id", "example.apps.googleusercontent.com"),
        ("client_secret", CLIENT_SECRET + "\n"),
        ("client_secret", "invalid"),
    ],
)
def test_invalid_configuration_stops_before_gcloud(
    field, value, client_file, oauth_document, gcloud
):
    oauth_document["web"][field] = value
    client_file.write_text(json.dumps(oauth_document), encoding="utf-8")

    assert registration.main([str(client_file), "--apply"]) == 1
    gcloud.assert_not_called()


@pytest.mark.parametrize("kind", ["installed", "both", "malformed", "duplicate"])
def test_requires_unambiguous_web_client_json(kind, client_file, oauth_document, gcloud, capsys):
    if kind == "installed":
        raw = json.dumps({"installed": oauth_document["web"]})
    elif kind == "both":
        raw = json.dumps({**oauth_document, "installed": oauth_document["web"]})
    elif kind == "malformed":
        raw = json.dumps(oauth_document)[:-1]
    else:
        raw = json.dumps(oauth_document).replace(
            '"project_id":', '"project_id": "other", "project_id":'
        )
    client_file.write_text(raw, encoding="utf-8")

    assert registration.main([str(client_file), "--apply"]) == 1
    gcloud.assert_not_called()
    out, err = capsys.readouterr()
    assert CLIENT_ID not in out + err
    assert CLIENT_SECRET not in out + err


def test_apply_sends_credentials_only_over_standard_input(client_file, gcloud, capsys):
    assert registration.main([str(client_file), "--apply"]) == 0
    listing, id_create, secret_create = gcloud.call_args_list
    assert listing.args[0] == [
        "gcloud",
        "secrets",
        "list",
        "--format=value(name)",
        PROJECT_FLAG,
        "--quiet",
    ]
    for call, name, value in (
        (id_create, CLIENT_ID_NAME, CLIENT_ID),
        (secret_create, CLIENT_SECRET_NAME, CLIENT_SECRET),
    ):
        assert call.args[0] == [
            "gcloud",
            "secrets",
            "create",
            name,
            "--data-file=-",
            "--replication-policy=automatic",
            PROJECT_FLAG,
            "--quiet",
        ]
        assert call.kwargs["input"] == value.encode("ascii")
        assert call.kwargs["stdout"] == subprocess.DEVNULL
        assert call.kwargs["stderr"] == subprocess.DEVNULL
        assert call.kwargs["env"]["CLOUDSDK_CORE_LOG_HTTP"] == "false"
        assert call.kwargs["env"]["CLOUDSDK_CORE_DISABLE_FILE_LOGGING"] == "true"
    out, err = capsys.readouterr()
    assert CLIENT_ID not in out + err
    assert CLIENT_SECRET not in out + err


@pytest.mark.parametrize("existing", [CLIENT_ID_NAME, f"projects/123/secrets/{CLIENT_SECRET_NAME}"])
def test_existing_secret_stops_before_any_create(existing, client_file, gcloud, capsys):
    gcloud.return_value = subprocess.CompletedProcess([], 0, stdout=existing + "\n")

    assert registration.main([str(client_file), "--apply"]) == 1
    gcloud.assert_called_once()
    assert existing.rsplit("/", 1)[-1] in capsys.readouterr().err


def test_listing_failure_stops_before_any_create(client_file, gcloud, capsys):
    gcloud.side_effect = subprocess.CalledProcessError(1, [], stderr=CLIENT_SECRET)

    assert registration.main([str(client_file), "--apply"]) == 1
    gcloud.assert_called_once()
    assert CLIENT_SECRET not in capsys.readouterr().err


def test_partial_registration_reports_status_without_leaking_gcloud_error(
    client_file, gcloud, capsys
):
    gcloud.side_effect = [
        subprocess.CompletedProcess([], 0, stdout=""),
        subprocess.CompletedProcess([], 0),
        subprocess.CalledProcessError(1, [], output=CLIENT_ID, stderr=CLIENT_SECRET),
    ]

    assert registration.main([str(client_file), "--apply"]) == 1
    assert gcloud.call_count == 3
    out, err = capsys.readouterr()
    assert CLIENT_ID_NAME in out
    assert CLIENT_SECRET_NAME in err
    assert CLIENT_ID not in out + err
    assert CLIENT_SECRET not in out + err

"""Validate and optionally register the production Mapilog member OAuth credentials."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PROJECT = "mapilog-509017"
CALLBACK = "https://mapilog.xyz/member/auth/callback"
CLIENT_ID_SECRET = "mapilog-member-google-client-id"
CLIENT_SECRET_SECRET = "mapilog-member-google-client-secret"
CLIENT_ID_PATTERN = re.compile(r"[0-9]+-[a-z0-9_-]{16,128}\.apps\.googleusercontent\.com")
CLIENT_SECRET_PATTERN = re.compile(r"GOCSPX-[A-Za-z0-9_-]{20,128}")
MAX_JSON_BYTES = 64 * 1024


class RegistrationError(Exception):
    """An error whose message is safe to display to the operator."""


def unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise RegistrationError("OAuth JSON에 중복 키가 있습니다.")
    return obj


def load_credentials(path: Path) -> dict[str, str]:
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_JSON_BYTES + 1)
    except OSError:
        raise RegistrationError("OAuth JSON 파일을 읽을 수 없습니다.") from None
    if len(raw) > MAX_JSON_BYTES:
        raise RegistrationError("OAuth JSON 파일이 너무 큽니다.")
    try:
        document = json.loads(raw, object_pairs_hook=unique_json_object)
    except (ValueError, RecursionError):
        raise RegistrationError("올바른 OAuth JSON 파일이 아닙니다.") from None

    if not isinstance(document, dict) or document.keys() != {"web"}:
        raise RegistrationError("Google OAuth 웹 애플리케이션 클라이언트 JSON이 필요합니다.")
    web = document["web"]
    if not isinstance(web, dict):
        raise RegistrationError("Google OAuth 웹 애플리케이션 클라이언트 JSON이 필요합니다.")
    if web.get("project_id") != PROJECT:
        raise RegistrationError(f"OAuth 클라이언트의 프로젝트는 {PROJECT}여야 합니다.")
    if web.get("redirect_uris") != [CALLBACK]:
        raise RegistrationError(f"승인된 리디렉션 URI는 {CALLBACK} 하나여야 합니다.")
    if web.get("javascript_origins", []) != []:
        raise RegistrationError("승인된 JavaScript 원본을 모두 비워야 합니다.")

    client_id = web.get("client_id")
    if not isinstance(client_id, str) or not CLIENT_ID_PATTERN.fullmatch(client_id):
        raise RegistrationError("Google OAuth 클라이언트 ID 형식을 확인하세요.")
    client_secret = web.get("client_secret")
    if not isinstance(client_secret, str) or not CLIENT_SECRET_PATTERN.fullmatch(client_secret):
        raise RegistrationError("Google OAuth 클라이언트 보안 비밀번호 형식을 확인하세요.")
    return {CLIENT_ID_SECRET: client_id, CLIENT_SECRET_SECRET: client_secret}


def register_credentials(credentials: dict[str, str]) -> None:
    gcloud = ["gcloud", "secrets"]
    options = [f"--project={PROJECT}", "--quiet"]
    env = {
        **os.environ,
        "CLOUDSDK_CORE_LOG_HTTP": "false",
        "CLOUDSDK_CORE_DISABLE_FILE_LOGGING": "true",
    }
    try:
        listing = subprocess.run(
            [*gcloud, "list", "--format=value(name)", *options],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            env=env,
            timeout=60,
            check=True,
        )
    except (OSError, UnicodeError, subprocess.SubprocessError):
        raise RegistrationError("Secret Manager에서 기존 Secret을 확인할 수 없습니다.") from None

    existing_names = {name.strip().rsplit("/", 1)[-1] for name in listing.stdout.splitlines()}
    existing = credentials.keys() & existing_names
    if existing:
        raise RegistrationError(f"이미 등록된 Secret이 있습니다 ({', '.join(sorted(existing))}).")

    for name, value in credentials.items():
        try:
            subprocess.run(
                [
                    *gcloud,
                    "create",
                    name,
                    "--data-file=-",
                    "--replication-policy=automatic",
                    *options,
                ],
                input=value.encode("ascii"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                timeout=60,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
            raise RegistrationError(
                f"{name} 등록이 완료되지 않았습니다. Secret Manager에서 두 Secret을 확인하세요."
            ) from None
        print(f"{name} 등록 완료.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client_json", type=Path, help="Downloaded Google OAuth web client JSON")
    parser.add_argument(
        "--apply", action="store_true", help="Create the two Secret Manager secrets"
    )
    args = parser.parse_args(argv)

    try:
        credentials = load_credentials(args.client_json)
        if args.apply:
            register_credentials(credentials)
        else:
            print("운영용 OAuth JSON 검증을 통과했습니다. 등록하려면 --apply를 사용하세요.")
    except RegistrationError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Opt-in Google membership with independent member credentials and database."""

import os
import re
from collections.abc import Callable
from pathlib import Path

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError

from horse_racing.config import get_settings
from horse_racing.web.article_admin_auth import ArticleAdminAuth
from horse_racing.web.member_files import FileEdition
from horse_racing.web.member_google import GoogleOIDC
from horse_racing.web.member_login import GoogleMemberAccess
from horse_racing.web.member_store import MemberStore

SITE = "https://mapilog.xyz"
LOCAL_SITE = "http://127.0.0.1:8766"


def member_engine() -> Engine:
    try:
        url = make_url(os.environ["MAPILOG_MEMBER_DATABASE_URL"])
        valid = (
            url.drivername == "postgresql+psycopg"
            and url.host and url.password and url.database
            and re.fullmatch(r"mapilog_member_app(?:\.[a-z0-9]+)?", url.username or "")
            and set(url.query) <= {"sslmode", "sslrootcert"}
            and url.query.get("sslmode") == "verify-full"
        )
    except (KeyError, ValueError, TypeError, ArgumentError):
        raise ValueError("Invalid MAPILOG_MEMBER_DATABASE_URL") from None
    if not valid:
        raise ValueError("Expected a dedicated mapilog_member_app role with verify-full")
    return create_engine(
        url, hide_parameters=True, pool_pre_ping=True, pool_size=2, max_overflow=1,
        pool_timeout=3, connect_args={"connect_timeout": 5, "prepare_threshold": None},
    )


def build_access(
    *, store: MemberStore, edition: FileEdition | None, google: GoogleOIDC,
    secret: bytes, mobile_view: Callable[[Request], bool], origin: str,
    subject_secret: bytes | None = None,
    operator_auth: ArticleAdminAuth | None = None,
) -> GoogleMemberAccess:
    if operator_auth and (origin != SITE or operator_auth.origin != SITE
                          or not operator_auth.operator_ids or edition is not None):
        raise ValueError("Operator testing requires a configured administrator and no edition")
    if origin not in (SITE, LOCAL_SITE) or (
        edition is not None and edition.preview != (origin == LOCAL_SITE)
    ):
        raise ValueError("Member edition does not match its environment")
    return GoogleMemberAccess(
        articles=list(edition.articles.values()) if edition else [],
        is_ready=edition.is_ready if edition else lambda slug: False,
        load_member_article=edition.load_member_article if edition else lambda slug: None,
        sessions=store, origin=origin, mobile_view=mobile_view, google=google, secret=secret,
        subject_secret=subject_secret,
        operator_subject=operator_auth.operator_google_subject if operator_auth else None,
    )


def _key(name: str) -> bytes:
    value = os.getenv(name, "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", value) or len(set(bytes.fromhex(value))) < 12:
        raise ValueError(f"Expected 32 random bytes in {name}")
    return bytes.fromhex(value)


def production_access(
    mobile_view: Callable[[Request], bool], *, operator_test: bool = False,
) -> GoogleMemberAccess:
    operator_auth = None
    if operator_test:
        operator_auth = ArticleAdminAuth.from_settings(get_settings())
        if (
            not operator_auth or not operator_auth.operator_ids or operator_auth.origin != SITE
            or not operator_auth.api_url.startswith("https://")
            or os.getenv("MAPILOG_MEMBER_CONTENT_DIR")
        ):
            raise ValueError("Operator testing requires secure admin auth without member content")
    client_id = os.getenv("MAPILOG_MEMBER_GOOGLE_CLIENT_ID", "")
    client_secret = os.getenv("MAPILOG_MEMBER_GOOGLE_CLIENT_SECRET", "")
    secret = _key("MAPILOG_MEMBER_SECRET_HEX")
    subject_secret = _key("MAPILOG_MEMBER_SUBJECT_KEY_HEX")
    if (
        not re.fullmatch(r"[0-9]+-[A-Za-z0-9_-]+\.apps\.googleusercontent\.com", client_id)
        or len(client_secret.strip()) < 16
        or subject_secret == secret
    ):
        raise ValueError("Missing or invalid member Google credentials or HMAC key")
    directory = os.getenv("MAPILOG_MEMBER_CONTENT_DIR")
    edition = None
    if directory:
        root = Path(directory).resolve(strict=True)
        if not Path(directory).is_absolute() or root.is_relative_to(Path(__file__).parent):
            raise ValueError("Use a private, absolute member content directory")
        edition = FileEdition(root, preview=False)
    return build_access(
        store=MemberStore(member_engine()), edition=edition, mobile_view=mobile_view,
        google=GoogleOIDC(client_id, client_secret, SITE + "/member/auth/callback"),
        secret=secret, subject_secret=subject_secret, origin=SITE, operator_auth=operator_auth,
    )


if __name__ == "__main__":
    # Run periodically with the member DB credential alone. No HTTP cleanup endpoint.
    engine = member_engine()
    try:
        MemberStore(engine).prune()
    finally:
        engine.dispose()

"""Manage structured Mapilog copy. Publication always targets a specific revision."""

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from horse_racing import content_store as store
from horse_racing.content_document import MAX_CONTENT_BYTES, validate_content_json
from horse_racing.content_preview import render_preview
from horse_racing.db.engine import create_engine_for_url

_WRITER = "mapilog_content_writer"
_URL_KEY = "HORSE_RACING_CONTENT_WRITER_DATABASE_URL"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mapilog-content")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--sqlite", type=Path, help="로컬 검토용 DB 파일")
    target.add_argument("--production", action="store_true", help="운영 발행 전용 계정 사용")
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("validate", "preview", "draft", "status", "read", "publish", "unpublish"):
        sub = commands.add_parser(name)
        if name in ("validate", "preview", "draft"):
            sub.add_argument("file", type=Path)
        else:
            sub.add_argument("kind", choices=("guide", "story", "note"))
            sub.add_argument("slug")
        if name == "preview":
            sub.add_argument("--output", type=Path, required=True)
        if name in ("draft", "publish", "unpublish"):
            sub.add_argument("--expected-version", type=int, required=True)
        if name in ("publish", "unpublish"):
            sub.add_argument("--confirm", required=True, metavar="KIND/SLUG")
        if name == "publish":
            sub.add_argument("--revision", type=int, required=True)
        if name == "read":
            source = sub.add_mutually_exclusive_group(required=True)
            source.add_argument("--revision", type=int)
            source.add_argument("--published", action="store_true")
    return parser


def _engine(args: argparse.Namespace) -> Engine:
    if args.sqlite:
        if "?" in str(args.sqlite):
            raise ValueError("SQLite 경로에 물음표를 사용할 수 없습니다.")
        engine = create_engine_for_url(f"sqlite:///{args.sqlite}")
        store.metadata.create_all(engine)
        return engine
    if not args.production:
        raise ValueError("DB 작업에는 --sqlite 경로 또는 --production이 필요합니다.")
    raw = os.getenv(_URL_KEY) or dotenv_values(".env.content", interpolate=False).get(_URL_KEY)
    if not raw:
        raise ValueError("발행 전용 DB 연결 설정이 없습니다.")
    try:
        url = make_url(raw)
        if (
            url.drivername not in ("postgresql", "postgresql+psycopg")
            or (url.username or "").split(".")[0] != _WRITER
            or not url.host
            or not url.password
            or not url.database
            or set(url.query) - {"sslmode", "sslrootcert"}
            or not isinstance(url.query.get("sslrootcert", "system"), str)
        ):
            raise ValueError
        return create_engine(
            url.set(drivername="postgresql+psycopg"),
            hide_parameters=True,
            connect_args={
                "sslmode": "verify-full",
                "sslrootcert": url.query.get("sslrootcert", "system"),
                "connect_timeout": 8,
                "prepare_threshold": None,
            },
        )
    except (SQLAlchemyError, ValueError, TypeError):
        raise ValueError("발행 전용 PostgreSQL 계정과 주소를 확인하세요.") from None


def _saved(session: Session, args: argparse.Namespace) -> dict:
    key = (args.kind, args.slug)
    if args.revision is None:
        doc = store.get_published(session, *key)
    else:
        doc = store.get_revision(session, *key, args.revision)
    if doc is None:
        raise ValueError("해당 원고 버전이 없습니다.")
    clean = validate_content_json(
        json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()
    )
    if (clean["kind"], clean["slug"]) != key or clean != doc:
        raise ValueError("저장된 원고를 다시 검토하세요.")
    return clean


def _execute(session: Session, args: argparse.Namespace, doc: dict | None) -> dict:
    if args.production:
        if session.scalar(text("select current_user")) != _WRITER:
            raise ValueError("발행 전용 DB 역할을 확인하세요.")
        session.execute(text("set local search_path = pg_catalog, public"))
    if doc is not None:
        key = (doc["kind"], doc["slug"])
        result = store.save_draft(session, doc, expected_version=args.expected_version)
    else:
        key = (args.kind, args.slug)
        if args.action == "read":
            return _saved(session, args)
        if args.action == "status":
            result = store.status(session, *key)
            if result is None:
                raise ValueError("저장된 원고가 없습니다.")
        elif args.action == "publish":
            _saved(session, args)
            result = store.publish(
                session, *key, revision=args.revision, expected_version=args.expected_version
            )
        else:
            result = store.unpublish(session, *key, expected_version=args.expected_version)
    return {"kind": key[0], "slug": key[1], **result}


def _run(args: argparse.Namespace) -> dict:
    doc = None
    if args.action in ("validate", "preview", "draft"):
        with args.file.open("rb") as stream:
            doc = validate_content_json(stream.read(MAX_CONTENT_BYTES + 1))
        if args.action == "validate":
            return {"valid": True, "kind": doc["kind"], "slug": doc["slug"]}
        if args.action == "preview":
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(render_preview(doc))
            return {"preview": str(args.output)}
    if args.action in ("publish", "unpublish") and args.confirm != f"{args.kind}/{args.slug}":
        raise ValueError("--confirm에 대상 종류와 슬러그를 정확히 입력하세요.")
    if getattr(args, "revision", None) is not None and not 1 <= args.revision <= 2147483647:
        raise ValueError("유효한 원고 번호가 필요합니다.")
    if not 0 <= getattr(args, "expected_version", 0) < 2147483647:
        raise ValueError("유효한 상태 버전이 필요합니다.")
    engine = _engine(args)
    try:
        with Session(engine) as session, session.begin():
            return _execute(session, args, doc)
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        result = _run(args)
    except (ValueError, OSError, SQLAlchemyError) as exc:
        if isinstance(exc, SQLAlchemyError):
            message = "DB 연결, 권한 및 스키마를 확인하세요."
        elif isinstance(exc, OSError):
            message = "파일 경로와 권한을 확인하세요. 기존 미리보기는 덮어쓰지 않습니다."
        else:
            message = str(exc)
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

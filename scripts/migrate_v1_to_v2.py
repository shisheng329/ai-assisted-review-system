from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _resolved(path: str) -> Path:
    return Path(path).expanduser().resolve()


def _copy_database(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as source_conn, sqlite3.connect(target) as target_conn:
        source_conn.backup(target_conn)


def _copy_tree(source: Path | None, target: Path | None) -> None:
    if source is None or target is None or not source.exists():
        return
    if target.exists():
        raise FileExistsError(f"Target directory already exists: {target}")
    shutil.copytree(source, target)


def _replace_path(value: str | None, mappings: list[tuple[Path, Path]]) -> str | None:
    if not value:
        return value
    source_value = Path(value)
    for source_root, target_root in mappings:
        try:
            relative = source_value.resolve().relative_to(source_root)
        except (OSError, ValueError):
            continue
        return str(target_root / relative)
    return value


def _rewrite_json_paths(value: Any, mappings: list[tuple[Path, Path]]) -> Any:
    if isinstance(value, dict):
        return {key: _rewrite_json_paths(item, mappings) for key, item in value.items()}
    if isinstance(value, list):
        return [_rewrite_json_paths(item, mappings) for item in value]
    if isinstance(value, str):
        return _replace_path(value, mappings)
    return value


def _rewrite_managed_paths(database: Path, mappings: list[tuple[Path, Path]]) -> None:
    if not mappings:
        return
    with sqlite3.connect(database) as conn:
        for table, column in (
            ("data_files", "stored_path"),
            ("screening_runs", "export_path"),
            ("topic_runs", "output_path"),
            ("pdf_templates", "stored_path"),
            ("pdf_files", "stored_path"),
            ("pdf_runs", "output_path"),
        ):
            rows = conn.execute(f"SELECT id, {column} FROM {table}").fetchall()
            for row_id, value in rows:
                updated = _replace_path(value, mappings)
                if updated != value:
                    conn.execute(f"UPDATE {table} SET {column} = ? WHERE id = ?", (updated, row_id))
        rows = conn.execute("SELECT id, artifacts_json FROM topic_runs WHERE artifacts_json IS NOT NULL").fetchall()
        for row_id, raw in rows:
            try:
                payload = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                continue
            updated = _rewrite_json_paths(payload, mappings)
            conn.execute(
                "UPDATE topic_runs SET artifacts_json = ? WHERE id = ?",
                (json.dumps(updated, ensure_ascii=False), row_id),
            )
        conn.commit()


def migrate(args: argparse.Namespace) -> None:
    source_db = _resolved(args.source_db)
    target_db = _resolved(args.target_db)
    if source_db == target_db:
        raise ValueError("V1 source database and V2 target database must be different paths.")
    if not source_db.is_file():
        raise FileNotFoundError(f"V1 database does not exist: {source_db}")
    if target_db.exists():
        raise FileExistsError(f"V2 target database already exists: {target_db}")

    source_uploads = _resolved(args.source_uploads) if args.source_uploads else None
    target_uploads = _resolved(args.target_uploads) if args.target_uploads else None
    source_exports = _resolved(args.source_exports) if args.source_exports else None
    target_exports = _resolved(args.target_exports) if args.target_exports else None
    if bool(source_uploads) != bool(target_uploads) or bool(source_exports) != bool(target_exports):
        raise ValueError("Source and target file roots must be supplied as pairs.")

    _copy_database(source_db, target_db)
    try:
        _copy_tree(source_uploads, target_uploads)
        _copy_tree(source_exports, target_exports)
        os.environ["APP_EDITION"] = "v2"
        os.environ["DATABASE_PATH"] = str(target_db)
        if target_uploads:
            os.environ["UPLOADS_PATH"] = str(target_uploads)
        if target_exports:
            os.environ["EXPORTS_PATH"] = str(target_exports)
        from app.services import db

        db.init_db()
        mappings = [
            pair
            for pair in ((source_uploads, target_uploads), (source_exports, target_exports))
            if pair[0] is not None and pair[1] is not None
        ]
        _rewrite_managed_paths(target_db, mappings)
    except Exception:
        target_db.unlink(missing_ok=True)
        raise

    print(f"V2 database created: {target_db}")
    if target_uploads:
        print(f"V2 uploads copied: {target_uploads}")
    if target_exports:
        print(f"V2 exports copied: {target_exports}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Copy a V1 runtime into an isolated V2 runtime and apply V2 migrations.")
    parser.add_argument("--source-db", required=True)
    parser.add_argument("--target-db", required=True)
    parser.add_argument("--source-uploads")
    parser.add_argument("--target-uploads")
    parser.add_argument("--source-exports")
    parser.add_argument("--target-exports")
    return parser


if __name__ == "__main__":
    migrate(build_parser().parse_args())
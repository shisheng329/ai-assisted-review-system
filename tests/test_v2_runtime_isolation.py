from __future__ import annotations

import argparse
import importlib
import sqlite3
from pathlib import Path

import pytest


def test_v2_runtime_defaults_are_isolated(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    monkeypatch.delenv("UPLOADS_PATH", raising=False)
    monkeypatch.delenv("EXPORTS_PATH", raising=False)
    monkeypatch.setenv("APP_EDITION", "v2")

    runtime = importlib.import_module("app.services.runtime")
    assert runtime.default_database_path().as_posix().endswith("data-v2/app-v2.db")
    assert runtime.default_uploads_path().name == "uploads-v2"
    assert runtime.default_exports_path().name == "exports-v2"

    monkeypatch.setenv("APP_EDITION", "v1")
    assert runtime.default_database_path().as_posix().endswith("data/app.db")
    assert runtime.default_uploads_path().name == "uploads"
    assert runtime.default_exports_path().name == "exports"


def test_v2_schema_migration_is_idempotent(monkeypatch, tmp_path: Path) -> None:
    database = tmp_path / "data-v2" / "app-v2.db"
    monkeypatch.setenv("APP_EDITION", "v2")
    monkeypatch.setenv("DATABASE_PATH", str(database))

    db = importlib.import_module("app.services.db")
    db.init_db()
    db.init_db()

    with sqlite3.connect(database) as conn:
        versions = conn.execute("SELECT version FROM schema_versions ORDER BY version").fetchall()
        assert versions == [(1,), (2,), (3,)]
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        assert {"human_review_runs", "human_reviews", "adjudications"} <= tables
        data_columns = {row[1] for row in conn.execute("PRAGMA table_info(data_files)").fetchall()}
        assert "purpose" in data_columns


def test_migration_rejects_same_database_path(tmp_path: Path) -> None:
    from scripts.migrate_v1_to_v2 import migrate

    database = tmp_path / "same.db"
    args = argparse.Namespace(
        source_db=str(database),
        target_db=str(database),
        source_uploads=None,
        target_uploads=None,
        source_exports=None,
        target_exports=None,
    )
    with pytest.raises(ValueError, match="must be different"):
        migrate(args)
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

from .records import make_record_key
from .runtime import default_database_path
from .utils import ensure_dir


CURRENT_SCHEMA_VERSION = 3


def db_path() -> Path:
    configured = os.getenv("DATABASE_PATH")
    if configured:
        path = Path(configured)
    else:
        path = default_database_path()
    ensure_dir(path.parent)
    return path


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = MEMORY")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn

def _ensure_column(conn: sqlite3.Connection, table_name: str, column_name: str, definition: str) -> None:
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()}
    if column_name not in columns:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")


def _schema_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT MAX(version) AS version FROM schema_versions").fetchone()
    return int(row["version"] or 0)


def _record_schema_version(conn: sqlite3.Connection, version: int, description: str) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO schema_versions (version, description, applied_at)
        VALUES (?, ?, datetime('now'))
        """,
        (version, description),
    )


def _migrate_v2(conn: sqlite3.Connection) -> None:
    _ensure_column(conn, "data_files", "purpose", "TEXT NOT NULL DEFAULT 'screening'")
    _ensure_column(conn, "screening_results", "record_key", "TEXT")
    _ensure_column(conn, "topic_runs", "human_review_run_id", "INTEGER")
    statements = (
        """CREATE TABLE IF NOT EXISTS human_review_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            screening_run_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'in_progress',
            total_records INTEGER NOT NULL DEFAULT 0,
            reviewed_records INTEGER NOT NULL DEFAULT 0,
            current_position INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            completed_at TEXT,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(screening_run_id) REFERENCES screening_runs(id) ON DELETE RESTRICT
        )""",
        """CREATE TABLE IF NOT EXISTS human_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            human_review_run_id INTEGER NOT NULL,
            record_key TEXT NOT NULL,
            decision TEXT NOT NULL,
            exclusion_reason TEXT,
            tags_json TEXT NOT NULL DEFAULT '[]',
            comment TEXT,
            is_locked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(human_review_run_id, record_key),
            FOREIGN KEY(human_review_run_id) REFERENCES human_review_runs(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE IF NOT EXISTS adjudications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            human_review_run_id INTEGER NOT NULL,
            record_key TEXT NOT NULL,
            decision TEXT NOT NULL,
            exclusion_reason TEXT,
            rationale TEXT NOT NULL,
            is_locked INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(human_review_run_id, record_key),
            FOREIGN KEY(human_review_run_id) REFERENCES human_review_runs(id) ON DELETE CASCADE
        )""",
        "CREATE INDEX IF NOT EXISTS idx_screening_results_record_key ON screening_results(record_key)",
        "CREATE INDEX IF NOT EXISTS idx_human_review_runs_screening ON human_review_runs(screening_run_id)",
        "CREATE INDEX IF NOT EXISTS idx_human_reviews_run ON human_reviews(human_review_run_id)",
        "CREATE INDEX IF NOT EXISTS idx_adjudications_run ON adjudications(human_review_run_id)",
    )
    for statement in statements:
        conn.execute(statement)


def _migrate_v3_record_keys(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        """
        SELECT screening_results.id, screening_results.row_index, screening_runs.data_file_id
        FROM screening_results
        JOIN screening_runs ON screening_runs.id = screening_results.screening_run_id
        WHERE screening_results.record_key IS NULL OR screening_results.record_key = ''
        """
    ).fetchall()
    for row in rows:
        conn.execute(
            "UPDATE screening_results SET record_key = ? WHERE id = ?",
            (make_record_key(int(row["data_file_id"]), int(row["row_index"])), int(row["id"])),
        )
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_screening_results_run_record_key
        ON screening_results(screening_run_id, record_key)
        """
    )

def _apply_versioned_migrations(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_versions (
            version INTEGER PRIMARY KEY,
            description TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    if _schema_version(conn) < 1:
        _record_schema_version(conn, 1, "V1 baseline schema")
    if _schema_version(conn) < 2:
        conn.execute("SAVEPOINT migrate_v2")
        try:
            _migrate_v2(conn)
            _record_schema_version(conn, 2, "V2 human review schema")
        except Exception:
            conn.execute("ROLLBACK TO SAVEPOINT migrate_v2")
            conn.execute("RELEASE SAVEPOINT migrate_v2")
            raise
        else:
            conn.execute("RELEASE SAVEPOINT migrate_v2")
    if _schema_version(conn) < 3:
        conn.execute("SAVEPOINT migrate_v3")
        try:
            _migrate_v3_record_keys(conn)
            _record_schema_version(conn, 3, "Immutable screening record keys")
        except Exception:
            conn.execute("ROLLBACK TO SAVEPOINT migrate_v3")
            conn.execute("RELEASE SAVEPOINT migrate_v3")
            raise
        else:
            conn.execute("RELEASE SAVEPOINT migrate_v3")


@contextmanager
def connect() -> Iterable[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                display_name TEXT NOT NULL,
                preferred_language TEXT NOT NULL DEFAULT 'zh-CN',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS api_configs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                provider_name TEXT NOT NULL,
                base_url TEXT NOT NULL,
                api_key TEXT NOT NULL,
                model_name TEXT NOT NULL,
                language_pref TEXT NOT NULL DEFAULT 'zh-CN',
                is_active INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT,
                active_data_file_id INTEGER,
                active_pdf_template_id INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS data_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                file_type TEXT NOT NULL,
                row_count INTEGER NOT NULL DEFAULT 0,
                abstract_count INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS criteria_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                review_topic TEXT NOT NULL,
                key_points TEXT NOT NULL,
                inclusion_draft TEXT NOT NULL,
                exclusion_draft TEXT NOT NULL,
                dimensions_json TEXT NOT NULL,
                ai_expanded_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS prompt_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                prompt_text TEXT NOT NULL,
                bilingual_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS screening_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                data_file_id INTEGER NOT NULL,
                prompt_version_id INTEGER,
                config_json TEXT NOT NULL,
                status TEXT NOT NULL,
                total_records INTEGER NOT NULL DEFAULT 0,
                include_count INTEGER NOT NULL DEFAULT 0,
                exclude_count INTEGER NOT NULL DEFAULT 0,
                maybe_count INTEGER NOT NULL DEFAULT 0,
                export_path TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(data_file_id) REFERENCES data_files(id) ON DELETE CASCADE,
                FOREIGN KEY(prompt_version_id) REFERENCES prompt_versions(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS screening_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                screening_run_id INTEGER NOT NULL,
                row_index INTEGER NOT NULL,
                record_id TEXT NOT NULL,
                title TEXT NOT NULL,
                decision TEXT NOT NULL,
                confidence TEXT NOT NULL,
                primary_reason_code TEXT NOT NULL,
                rationale TEXT NOT NULL,
                dimensions_json TEXT NOT NULL,
                FOREIGN KEY(screening_run_id) REFERENCES screening_runs(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS topic_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                source_type TEXT NOT NULL,
                data_file_id INTEGER,
                screening_run_id INTEGER,
                params_json TEXT NOT NULL,
                status TEXT NOT NULL,
                topic_info_json TEXT,
                artifacts_json TEXT,
                output_path TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(data_file_id) REFERENCES data_files(id) ON DELETE SET NULL,
                FOREIGN KEY(screening_run_id) REFERENCES screening_runs(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS topic_interpretations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic_run_id INTEGER NOT NULL,
                chart_key TEXT NOT NULL,
                interpretation_text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(topic_run_id, chart_key),
                FOREIGN KEY(topic_run_id) REFERENCES topic_runs(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS pdf_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                columns_json TEXT NOT NULL,
                preview_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS pdf_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS pdf_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                template_id INTEGER NOT NULL,
                params_json TEXT NOT NULL,
                status TEXT NOT NULL,
                output_path TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(template_id) REFERENCES pdf_templates(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS pdf_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pdf_run_id INTEGER NOT NULL,
                row_index INTEGER NOT NULL,
                file_name TEXT NOT NULL,
                extracted_json TEXT NOT NULL,
                error_message TEXT,
                FOREIGN KEY(pdf_run_id) REFERENCES pdf_runs(id) ON DELETE CASCADE
            );
            """
        )
        _ensure_column(conn, "criteria_snapshots", "name", "TEXT")
        _ensure_column(conn, "criteria_snapshots", "review_type", "TEXT DEFAULT \"\"")
        _ensure_column(conn, "criteria_snapshots", "review_objective", "TEXT DEFAULT \"\"")
        _ensure_column(conn, "criteria_snapshots", "target_literature_type", "TEXT DEFAULT \"\"")
        _ensure_column(conn, "prompt_versions", "name", "TEXT")
        _ensure_column(conn, "prompt_versions", "criteria_snapshot_id", "INTEGER")
        _ensure_column(conn, "prompt_versions", "is_active", "INTEGER NOT NULL DEFAULT 0")
        conn.execute(
            """
            UPDATE prompt_versions
            SET is_active = 1
            WHERE id IN (
                SELECT MAX(id)
                FROM prompt_versions
                GROUP BY project_id, user_id
                HAVING SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END) = 0
            )
            """
        )
        _ensure_column(conn, "topic_runs", "error_type", "TEXT")
        _ensure_column(conn, "topic_runs", "error_message", "TEXT")
        _ensure_column(conn, "topic_runs", "error_detail_json", "TEXT")
        _apply_versioned_migrations(conn)


def fetch_one(query: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
    with connect() as conn:
        return conn.execute(query, params).fetchone()


def fetch_all(query: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
    with connect() as conn:
        return list(conn.execute(query, params).fetchall())


def execute(query: str, params: tuple[Any, ...] = ()) -> int:
    with connect() as conn:
        cur = conn.execute(query, params)
        return int(cur.lastrowid)


def executemany(query: str, params: list[tuple[Any, ...]]) -> None:
    with connect() as conn:
        conn.executemany(query, params)

from __future__ import annotations

import importlib
import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest


def _configure(monkeypatch, tmp_path: Path) -> Path:
    database = tmp_path / "data-v2" / "app-v2.db"
    monkeypatch.setenv("APP_EDITION", "v2")
    monkeypatch.setenv("DATABASE_PATH", str(database))
    monkeypatch.setenv("UPLOADS_PATH", str(tmp_path / "uploads-v2"))
    monkeypatch.setenv("EXPORTS_PATH", str(tmp_path / "exports-v2"))
    return database


def _seed_project(db, tmp_path: Path) -> tuple[int, int, int, int]:
    now = "2026-07-30T00:00:00+00:00"
    user_id = db.execute(
        "INSERT INTO users (username, email, password_hash, display_name, created_at) VALUES (?, ?, ?, ?, ?)",
        ("reviewer", "reviewer@example.com", "hash", "Reviewer", now),
    )
    project_id = db.execute(
        "INSERT INTO projects (user_id, name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        (user_id, "Review", "", now, now),
    )
    data_file_id = db.execute(
        """
        INSERT INTO data_files (
            project_id, user_id, filename, stored_path, file_type, row_count,
            abstract_count, purpose, is_active, created_at
        ) VALUES (?, ?, ?, ?, 'csv', 2, 2, 'screening', 1, ?)
        """,
        (project_id, user_id, "source.csv", str(tmp_path / "source.csv"), now),
    )
    prompt_id = db.execute(
        """
        INSERT INTO prompt_versions (project_id, user_id, prompt_text, name, is_active, created_at)
        VALUES (?, ?, 'prompt', 'Prompt 1', 1, ?)
        """,
        (project_id, user_id, now),
    )
    db.execute(
        """
        INSERT INTO api_configs (
            user_id, provider_name, base_url, api_key, model_name, language_pref,
            is_active, created_at, updated_at
        ) VALUES (?, 'Mock Provider', 'https://example.invalid/v1', 'not-a-real-key', 'mock-model', 'en', 1, ?, ?)
        """,
        (user_id, now, now),
    )
    return user_id, project_id, data_file_id, prompt_id


def test_screening_preserves_source_identity_and_uses_unique_exports(monkeypatch, tmp_path: Path) -> None:
    database = _configure(monkeypatch, tmp_path)
    db = importlib.import_module("app.services.db")
    screening = importlib.import_module("app.services.screening")
    db.init_db()
    user_id, project_id, data_file_id, prompt_id = _seed_project(db, tmp_path)
    dataframe = pd.DataFrame(
        {
            "Record-id": ["R1", "R2"],
            "Title": ["Source title one", "Source title two"],
            "Abstract": ["Abstract one", "Abstract two"],
        }
    )
    calls: list[str] = []

    def fake_chat(_user_id, _system, prompt, temperature=0.0):
        calls.append(prompt)
        header = "record_id,title,decision,confidence,D1,primary_reason_code,rationale\n"
        if "SCREEN THE FOLLOWING 2 RECORDS" in prompt:
            return header + "R1,Wrong one,include,high,yes,NA,ok\nR1,Wrong two,exclude,high,no,E_D1,no"
        decision = "include" if "Record ID: R1" in prompt else "maybe"
        reason = "NA" if decision == "include" else "M_D1"
        return header + f"MODEL-ID,Model supplied title,{decision},high,yes,{reason},model rationale"

    monkeypatch.setattr(screening, "chat_text", fake_chat)
    dimensions = [{"field_name": "Population", "definition": "Target population"}]
    first = screening.run_screening(
        project_id,
        user_id,
        data_file_id,
        dataframe,
        "prompt",
        dimensions,
        2,
        0,
        0.0,
        prompt_id,
    )
    second = screening.run_screening(
        project_id,
        user_id,
        data_file_id,
        dataframe,
        "prompt",
        dimensions,
        1,
        0,
        0.0,
        prompt_id,
    )

    assert len(calls) == 5  # Invalid batch IDs force two single-record retries.
    first_results = db.fetch_all(
        "SELECT * FROM screening_results WHERE screening_run_id = ? ORDER BY row_index",
        (first["run_id"],),
    )
    second_results = db.fetch_all(
        "SELECT * FROM screening_results WHERE screening_run_id = ? ORDER BY row_index",
        (second["run_id"],),
    )
    assert [row["record_id"] for row in first_results] == ["R1", "R2"]
    assert [row["title"] for row in first_results] == ["Source title one", "Source title two"]
    assert [row["record_key"] for row in first_results] == [row["record_key"] for row in second_results]
    assert len({row["record_key"] for row in first_results}) == 2

    first_run = db.fetch_one("SELECT * FROM screening_runs WHERE id = ?", (first["run_id"],))
    second_run = db.fetch_one("SELECT * FROM screening_runs WHERE id = ?", (second["run_id"],))
    assert Path(first_run["export_path"]).name == f"source-screening-run-{first['run_id']}.csv"
    assert Path(second_run["export_path"]).name == f"source-screening-run-{second['run_id']}.csv"
    assert first_run["export_path"] != second_run["export_path"]
    config = json.loads(first_run["config_json"])
    assert config["source"]["data_file_id"] == data_file_id
    assert config["prompt_version_id"] == prompt_id
    assert config["api"]["provider"] == "Mock Provider"
    assert config["api"]["model"] == "mock-model"
    assert config["output_schema_version"] == 2
    assert database.exists()


def test_v3_migration_backfills_historical_record_keys(monkeypatch, tmp_path: Path) -> None:
    database = _configure(monkeypatch, tmp_path)
    db = importlib.import_module("app.services.db")
    db.init_db()
    user_id, project_id, data_file_id, prompt_id = _seed_project(db, tmp_path)
    run_id = db.execute(
        """
        INSERT INTO screening_runs (
            project_id, user_id, data_file_id, prompt_version_id, config_json,
            status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, '{}', 'completed', 'now', 'now')
        """,
        (project_id, user_id, data_file_id, prompt_id),
    )
    db.execute(
        """
        INSERT INTO screening_results (
            screening_run_id, row_index, record_id, title, decision, confidence,
            primary_reason_code, rationale, dimensions_json, record_key
        ) VALUES (?, 0, 'R1', 'Title', 'include', 'high', 'NA', 'ok', '{}', NULL)
        """,
        (run_id,),
    )
    with sqlite3.connect(database) as conn:
        conn.execute("DROP INDEX IF EXISTS idx_screening_results_run_record_key")
        conn.execute("DELETE FROM schema_versions WHERE version = 3")
        conn.commit()

    db.init_db()
    row = db.fetch_one("SELECT record_key FROM screening_results WHERE screening_run_id = ?", (run_id,))
    assert row["record_key"]
    assert db.fetch_one("SELECT version FROM schema_versions WHERE version = 3")

def test_review_dependencies_block_upstream_deletion(monkeypatch, tmp_path: Path) -> None:
    _configure(monkeypatch, tmp_path)
    db = importlib.import_module("app.services.db")
    screening = importlib.import_module("app.services.screening")
    storage = importlib.import_module("app.services.storage")
    db.init_db()
    user_id, project_id, data_file_id, prompt_id = _seed_project(db, tmp_path)
    run_id = db.execute(
        """
        INSERT INTO screening_runs (
            project_id, user_id, data_file_id, prompt_version_id, config_json,
            status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, '{}', 'completed', 'now', 'now')
        """,
        (project_id, user_id, data_file_id, prompt_id),
    )
    db.execute(
        """
        INSERT INTO human_review_runs (
            project_id, user_id, screening_run_id, status, total_records,
            reviewed_records, current_position, created_at, updated_at
        ) VALUES (?, ?, ?, 'in_progress', 0, 0, 0, 'now', 'now')
        """,
        (project_id, user_id, run_id),
    )

    with pytest.raises(screening.ScreeningRunInUseError):
        screening.delete_screening_run(project_id, user_id, run_id)
    with pytest.raises(storage.DataFileInUseError):
        storage.delete_data_file(project_id, user_id, data_file_id)
    assert db.fetch_one("SELECT id FROM screening_runs WHERE id = ?", (run_id,))
    assert db.fetch_one("SELECT id FROM data_files WHERE id = ?", (data_file_id,))

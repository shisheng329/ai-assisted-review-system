from __future__ import annotations

import importlib
from pathlib import Path

import pandas as pd


def _configure(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_EDITION", "v2")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "data-v2" / "app-v2.db"))
    monkeypatch.setenv("UPLOADS_PATH", str(tmp_path / "uploads-v2"))
    monkeypatch.setenv("EXPORTS_PATH", str(tmp_path / "exports-v2"))


def test_topic_export_path_preserves_chinese_filename(monkeypatch, tmp_path) -> None:
    _configure(monkeypatch, tmp_path)
    topic = importlib.import_module("app.services.bertopic_service")

    output_path = topic._topic_export_path(
        1,
        2,
        "20260625-\u7ec8sheet1_159\u7bc7\u57fa\u7840\u4fe1\u606f.csv",
    )

    assert output_path.name == "20260625-\u7ec8sheet1_159\u7bc7\u57fa\u7840\u4fe1\u606f-\u805a\u7c7b.csv"
    assert output_path.parent == tmp_path / "exports-v2" / "user_1" / "project_2"
    assert not set('<>:"/\\|?*').intersection(output_path.name)


def test_bertopic_run_persists_human_review_source_without_heavy_worker(monkeypatch, tmp_path) -> None:
    _configure(monkeypatch, tmp_path)
    db = importlib.import_module("app.services.db")
    auth = importlib.import_module("app.services.auth")
    projects = importlib.import_module("app.services.projects")
    storage = importlib.import_module("app.services.storage")
    topic = importlib.import_module("app.services.bertopic_service")
    utils = importlib.import_module("app.services.utils")
    db.init_db()
    user_id = auth.register_user("topic-v2", "topic-v2@example.com", "pass123456")
    project_id = projects.create_project(user_id, "Topic V2", "")
    source = pd.DataFrame(
        {
            "Record-id": ["R1", "R2", "R3"],
            "Title": ["Urban heat", "Green space", "Housing equity"],
            "Abstract": ["Heat risk in cities", "Access to parks", "Housing inequality"],
        }
    )
    saved = storage.save_data_bytes(
        user_id,
        project_id,
        "topic-source.csv",
        source.to_csv(index=False).encode("utf-8"),
        purpose="screening",
    )
    data_file_id = int(saved["file_id"])
    now = "2026-07-30T00:00:00+00:00"
    screening_run_id = db.execute(
        """
        INSERT INTO screening_runs (
            project_id, user_id, data_file_id, config_json, status,
            total_records, created_at, updated_at
        ) VALUES (?, ?, ?, '{}', 'completed', 3, ?, ?)
        """,
        (project_id, user_id, data_file_id, now, now),
    )
    review_run_id = db.execute(
        """
        INSERT INTO human_review_runs (
            project_id, user_id, screening_run_id, status, total_records,
            reviewed_records, current_position, created_at, completed_at, updated_at
        ) VALUES (?, ?, ?, 'completed', 3, 3, 2, ?, ?, ?)
        """,
        (project_id, user_id, screening_run_id, now, now, now),
    )

    class FakeProcess:
        returncode = 0

        def __init__(self, args, **_kwargs):
            self.payload_path = Path(args[-1])

        def communicate(self, timeout=None):
            payload = utils.json_loads(self.payload_path.read_text(encoding="utf-8"), {})
            output_path = tmp_path / "topic-output.csv"
            source.assign(Topic=[0, 0, 1], Topic_Name=["Urban", "Urban", "Housing"]).to_csv(
                output_path, index=False
            )
            Path(payload["result_path"]).write_text(
                utils.json_dumps(
                    {
                        "status": "completed",
                        "run_id": payload["run_id"],
                        "output_path": str(output_path),
                        "topic_info": [{"Topic": 0, "Count": 2, "Name": "Urban"}],
                        "artifacts": {},
                        "detail": {"source": "mock-worker"},
                    }
                ),
                encoding="utf-8",
            )
            return "", ""

    monkeypatch.setattr(topic.subprocess, "Popen", FakeProcess)
    result = topic.run_bertopic(
        project_id,
        user_id,
        source,
        "human_final",
        {"random_state": 42, "n_neighbors": 2, "n_components": 2, "min_topic_size": 2, "nr_topics": 2},
        data_file_id=data_file_id,
        screening_run_id=screening_run_id,
        human_review_run_id=review_run_id,
        timeout_seconds=5,
    )
    row = db.fetch_one("SELECT * FROM topic_runs WHERE id = ?", (result["run_id"],))
    assert row["source_type"] == "human_final"
    assert row["screening_run_id"] == screening_run_id
    assert row["human_review_run_id"] == review_run_id


def test_independent_topic_upload_has_topic_analysis_purpose(monkeypatch, tmp_path) -> None:
    _configure(monkeypatch, tmp_path)
    db = importlib.import_module("app.services.db")
    auth = importlib.import_module("app.services.auth")
    projects = importlib.import_module("app.services.projects")
    storage = importlib.import_module("app.services.storage")
    db.init_db()
    user_id = auth.register_user("upload-v2", "upload-v2@example.com", "pass123456")
    project_id = projects.create_project(user_id, "Independent Topic", "")
    frame = pd.DataFrame(
        {"Record-id": ["R1"], "Title": ["Topic"], "Abstract": ["Independent topic data"]}
    )
    saved = storage.save_data_bytes(
        user_id,
        project_id,
        "independent.csv",
        frame.to_csv(index=False).encode("utf-8"),
        purpose="topic_analysis",
    )
    row = db.fetch_one("SELECT purpose FROM data_files WHERE id = ?", (saved["file_id"],))
    assert row["purpose"] == "topic_analysis"

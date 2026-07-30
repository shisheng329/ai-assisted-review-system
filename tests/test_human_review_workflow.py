from __future__ import annotations

import importlib

import pandas as pd
import pytest


def _configure(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_EDITION", "v2")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "data-v2" / "app-v2.db"))
    monkeypatch.setenv("UPLOADS_PATH", str(tmp_path / "uploads-v2"))
    monkeypatch.setenv("EXPORTS_PATH", str(tmp_path / "exports-v2"))


def _seed_completed_screening(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    db = importlib.import_module("app.services.db")
    auth = importlib.import_module("app.services.auth")
    projects = importlib.import_module("app.services.projects")
    records = importlib.import_module("app.services.records")
    storage = importlib.import_module("app.services.storage")
    db.init_db()
    user_id = auth.register_user("reviewer", "review@example.com", "pass123456")
    project_id = projects.create_project(user_id, "Human Review", "")
    dataframe = pd.DataFrame(
        {
            "Record-id": ["R1", "R2", "R3"],
            "Title": ["One", "Two", "Three"],
            "Abstract": ["Abstract one", "Abstract two", "Abstract three"],
            "Author": ["A", "B", "C"],
            "Publication Year": [2023, 2024, 2025],
        }
    )
    saved = storage.save_data_bytes(
        user_id,
        project_id,
        "source.csv",
        dataframe.to_csv(index=False).encode("utf-8"),
        purpose="screening",
    )
    data_file_id = int(saved["file_id"])
    now = "2026-07-30T00:00:00+00:00"
    run_id = db.execute(
        """
        INSERT INTO screening_runs (
            project_id, user_id, data_file_id, config_json, status, total_records,
            include_count, exclude_count, maybe_count, created_at, updated_at
        ) VALUES (?, ?, ?, '{}', 'completed', 3, 1, 1, 1, ?, ?)
        """,
        (project_id, user_id, data_file_id, now, now),
    )
    decisions = ["include", "exclude", "maybe"]
    for row_index, decision in enumerate(decisions):
        db.execute(
            """
            INSERT INTO screening_results (
                screening_run_id, row_index, record_id, title, decision, confidence,
                primary_reason_code, rationale, dimensions_json, record_key
            ) VALUES (?, ?, ?, ?, ?, 'high', 'NA', ?, '{}', ?)
            """,
            (
                run_id,
                row_index,
                f"R{row_index + 1}",
                ["One", "Two", "Three"][row_index],
                decision,
                f"AI rationale {row_index}",
                records.make_record_key(data_file_id, row_index),
            ),
        )
    return db, user_id, project_id, run_id


def test_blind_review_hides_ai_and_restores_position(monkeypatch, tmp_path) -> None:
    db, user_id, project_id, screening_run_id = _seed_completed_screening(monkeypatch, tmp_path)
    review = importlib.import_module("app.services.human_review")
    review_run_id = review.create_human_review_run(project_id, user_id, screening_run_id)
    blind = review.get_blind_review_records(review_run_id, project_id, user_id)
    assert [row["title"] for row in blind] == ["One", "Two", "Three"]
    forbidden = {"decision", "confidence", "rationale", "dimensions_json", "primary_reason_code"}
    assert all(not forbidden.intersection(row) for row in blind)

    review.update_review_position(review_run_id, project_id, user_id, 2)
    assert review.get_human_review_run(review_run_id, project_id, user_id)["current_position"] == 2
    assert db.fetch_one("SELECT id FROM human_review_runs WHERE id = ?", (review_run_id,))


def test_human_review_autosave_completion_lock_and_new_batch(monkeypatch, tmp_path) -> None:
    _db, user_id, project_id, screening_run_id = _seed_completed_screening(monkeypatch, tmp_path)
    review = importlib.import_module("app.services.human_review")
    first_batch = review.create_human_review_run(project_id, user_id, screening_run_id)
    records = review.get_blind_review_records(first_batch, project_id, user_id)

    with pytest.raises(review.HumanReviewError):
        review.save_human_review(first_batch, project_id, user_id, records[0]["record_key"], "exclude")
    with pytest.raises(review.HumanReviewError):
        review.complete_human_review_run(first_batch, project_id, user_id)

    review.save_human_review(first_batch, project_id, user_id, records[0]["record_key"], "include", tags=["priority"])
    review.save_human_review(
        first_batch,
        project_id,
        user_id,
        records[1]["record_key"],
        "exclude",
        exclusion_reason="Wrong population",
    )
    review.save_human_review(first_batch, project_id, user_id, records[2]["record_key"], "maybe", comment="Check later")
    review.complete_human_review_run(first_batch, project_id, user_id)
    assert review.get_human_review_run(first_batch, project_id, user_id)["status"] == "completed"
    assert all(item["is_locked"] for item in review.get_human_reviews(first_batch, project_id, user_id).values())
    with pytest.raises(review.HumanReviewLockedError):
        review.save_human_review(first_batch, project_id, user_id, records[0]["record_key"], "maybe")

    second_batch = review.create_human_review_run(project_id, user_id, screening_run_id)
    assert second_batch != first_batch
    assert review.get_human_review_run(second_batch, project_id, user_id)["status"] == "in_progress"


def test_human_review_enforces_ownership(monkeypatch, tmp_path) -> None:
    _db, user_id, project_id, screening_run_id = _seed_completed_screening(monkeypatch, tmp_path)
    review = importlib.import_module("app.services.human_review")
    auth = importlib.import_module("app.services.auth")
    other_user_id = auth.register_user("other", "other@example.com", "pass123456")
    review_run_id = review.create_human_review_run(project_id, user_id, screening_run_id)
    with pytest.raises(review.HumanReviewNotFoundError):
        review.get_blind_review_records(review_run_id, project_id, other_user_id)

def test_ai_human_comparison_is_hidden_until_completion(monkeypatch, tmp_path) -> None:
    _db, user_id, project_id, screening_run_id = _seed_completed_screening(monkeypatch, tmp_path)
    review = importlib.import_module("app.services.human_review")
    review_run_id = review.create_human_review_run(project_id, user_id, screening_run_id)
    with pytest.raises(review.HumanReviewLockedError):
        review.get_ai_human_comparison(review_run_id, project_id, user_id)


def test_ai_human_comparison_classification(monkeypatch, tmp_path) -> None:
    _db, user_id, project_id, screening_run_id = _seed_completed_screening(monkeypatch, tmp_path)
    review = importlib.import_module("app.services.human_review")
    review_run_id = review.create_human_review_run(project_id, user_id, screening_run_id)
    records = review.get_blind_review_records(review_run_id, project_id, user_id)
    human_decisions = ["include", "include", "exclude"]
    for record, decision in zip(records, human_decisions, strict=True):
        review.save_human_review(
            review_run_id,
            project_id,
            user_id,
            record["record_key"],
            decision,
            exclusion_reason="Out of scope" if decision == "exclude" else "",
        )
    review.complete_human_review_run(review_run_id, project_id, user_id)
    rows = review.get_ai_human_comparison(review_run_id, project_id, user_id)
    assert [row["comparison_status"] for row in rows] == ["agreement", "hard_conflict", "soft_conflict"]
    assert rows[0]["ai_rationale"] == "AI rationale 0"
    assert rows[1]["human_decision"] == "include"
    assert review.summarize_ai_human_comparison(rows) == {
        "agreement": 1,
        "hard_conflict": 1,
        "soft_conflict": 1,
        "pending": 0,
    }

def _complete_review_with_conflicts(review, project_id, user_id, screening_run_id):
    review_run_id = review.create_human_review_run(project_id, user_id, screening_run_id)
    records = review.get_blind_review_records(review_run_id, project_id, user_id)
    for record, decision in zip(records, ["include", "include", "exclude"], strict=True):
        review.save_human_review(
            review_run_id,
            project_id,
            user_id,
            record["record_key"],
            decision,
            exclusion_reason="Out of scope" if decision == "exclude" else "",
        )
    review.complete_human_review_run(review_run_id, project_id, user_id)
    return review_run_id, records


def test_adjudication_only_accepts_conflicts_and_is_immutable(monkeypatch, tmp_path) -> None:
    _db, user_id, project_id, screening_run_id = _seed_completed_screening(monkeypatch, tmp_path)
    review = importlib.import_module("app.services.human_review")
    review_run_id, records = _complete_review_with_conflicts(
        review, project_id, user_id, screening_run_id
    )
    conflicts = review.get_conflicts_for_adjudication(review_run_id, project_id, user_id)
    assert [row["comparison_status"] for row in conflicts] == ["hard_conflict", "soft_conflict"]

    with pytest.raises(review.HumanReviewError):
        review.save_adjudication(
            review_run_id, project_id, user_id, records[0]["record_key"], "include", "Already agreed"
        )
    with pytest.raises(review.HumanReviewError):
        review.save_adjudication(
            review_run_id, project_id, user_id, records[1]["record_key"], "include", ""
        )
    with pytest.raises(review.HumanReviewError):
        review.save_adjudication(
            review_run_id, project_id, user_id, records[1]["record_key"], "exclude", "Final exclusion"
        )

    adjudication_id = review.save_adjudication(
        review_run_id,
        project_id,
        user_id,
        records[1]["record_key"],
        "exclude",
        "The population is clearly out of scope.",
        "Wrong population",
    )
    assert adjudication_id
    saved = review.get_adjudications(review_run_id, project_id, user_id)
    assert saved[records[1]["record_key"]]["decision"] == "exclude"
    assert saved[records[1]["record_key"]]["is_locked"] == 1
    with pytest.raises(review.HumanReviewLockedError):
        review.save_adjudication(
            review_run_id, project_id, user_id, records[1]["record_key"], "include", "Changed mind"
        )

def test_final_results_are_deterministic_and_exports_are_separate(monkeypatch, tmp_path) -> None:
    _db, user_id, project_id, screening_run_id = _seed_completed_screening(monkeypatch, tmp_path)
    review = importlib.import_module("app.services.human_review")
    review_run_id, records = _complete_review_with_conflicts(
        review, project_id, user_id, screening_run_id
    )
    review.save_adjudication(
        review_run_id,
        project_id,
        user_id,
        records[1]["record_key"],
        "exclude",
        "The population is outside scope.",
        "Wrong population",
    )
    partial = review.get_title_abstract_final_results(review_run_id, project_id, user_id)
    assert [row["resolution_status"] for row in partial] == [
        "resolved_by_agreement",
        "resolved_by_adjudication",
        "pending_adjudication",
    ]
    assert [row["final_decision"] for row in partial] == ["include", "exclude", None]
    assert partial[1]["final_exclusion_reason"] == "Wrong population"

    review.save_adjudication(
        review_run_id,
        project_id,
        user_id,
        records[2]["record_key"],
        "maybe",
        "The abstract does not resolve eligibility.",
    )
    complete = review.get_title_abstract_final_results(review_run_id, project_id, user_id)
    assert complete[2]["resolution_status"] == "resolved_by_adjudication"
    assert complete[2]["final_decision"] == "maybe"

    paths = review.export_title_abstract_results(review_run_id, project_id, user_id)
    assert paths["final"].exists()
    assert paths["audit"].exists()
    assert paths["final"] != paths["audit"]
    final_frame = pd.read_csv(paths["final"])
    audit_frame = pd.read_csv(paths["audit"])
    assert "final_decision" in final_frame.columns
    assert "ai_rationale" not in final_frame.columns
    assert {"ai_rationale", "human_comment", "adjudication_rationale"}.issubset(audit_frame.columns)
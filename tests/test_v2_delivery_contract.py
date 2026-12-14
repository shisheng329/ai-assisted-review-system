from __future__ import annotations

import importlib
import inspect
import sqlite3
from pathlib import Path


def test_v2_human_review_messages_have_language_parity() -> None:
    messages = importlib.import_module("app.i18n.messages").MESSAGES
    required = {
        "screening_tab_ai",
        "screening_tab_human",
        "screening_tab_adjudication",
        "screening_tab_final",
        "human_review_blind_notice",
        "ai_hidden_during_blind_review",
        "comparison_hard_conflict",
        "comparison_soft_conflict",
        "adjudication_rationale",
        "final_decision",
        "title_abstract_final_results",
        "ai_prescreening_results",
    }
    for language in ("zh-CN", "en"):
        assert required - set(messages[language]) == set()


def test_ai_prescreening_page_is_hidden_during_blind_review() -> None:
    screening_page = importlib.import_module("app.modules.llm_screening")
    source = inspect.getsource(screening_page.render)
    assert "in_progress_reviews" in source
    assert "ai_hidden_during_blind_review" in source
    assert "_render_ai_prescreening" in source


def test_pdf_schema_remains_independent_from_human_review(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("APP_EDITION", "v2")
    database = tmp_path / "data-v2" / "app-v2.db"
    monkeypatch.setenv("DATABASE_PATH", str(database))
    db = importlib.import_module("app.services.db")
    db.init_db()
    with sqlite3.connect(database) as connection:
        pdf_tables = {"pdf_templates", "pdf_files", "pdf_runs"}
        for table in pdf_tables:
            foreign_tables = {
                row[2] for row in connection.execute(f"PRAGMA foreign_key_list({table})").fetchall()
            }
            assert "human_review_runs" not in foreign_tables
            assert "human_reviews" not in foreign_tables
            assert "adjudications" not in foreign_tables


def test_readme_documents_v1_v2_isolation_and_rollback() -> None:
    readme = Path("README.md").read_text(encoding="utf-8")
    for expected in (
        "release/v1-stable",
        "v1-stable-before-human-review",
        "feature/v2-human-review",
        "data-v2/app-v2.db",
        "--server.port 8504",
        "scripts/migrate_v1_to_v2.py",
    ):
        assert expected in readme
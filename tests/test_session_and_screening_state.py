from __future__ import annotations

import pandas as pd

from app import session_state as session
from app.modules import bertopic_analysis
from app.modules import llm_screening
from app.modules import human_review
from app.modules import pdf_extraction


def _patch_session_state(monkeypatch) -> dict[str, object]:
    state: dict[str, object] = {}
    monkeypatch.setattr(session.st, "session_state", state)
    monkeypatch.setattr(llm_screening.st, "session_state", state)
    monkeypatch.setattr(human_review.st, "session_state", state)
    monkeypatch.setattr(bertopic_analysis.st, "session_state", state)
    monkeypatch.setattr(pdf_extraction.st, "session_state", state)
    return state


def test_human_review_decision_state_normalization(monkeypatch) -> None:
    state = _patch_session_state(monkeypatch)
    record = {"record_key": "record-1"}
    decision_key = human_review._record_widget_key(1, "record-1", "decision")

    human_review._initialize_record_widgets(1, record, None)
    assert state[decision_key] is None

    state[decision_key] = ""
    human_review._initialize_record_widgets(1, record, None)
    assert state[decision_key] is None

    state[decision_key] = "invalid"
    human_review._initialize_record_widgets(1, record, {"decision": "include"})
    assert state[decision_key] == "include"

    state[decision_key] = " MAYBE "
    human_review._initialize_record_widgets(1, record, {"decision": "include"})
    assert state[decision_key] == "maybe"


def test_human_review_autosave_ignores_missing_or_invalid_decisions(monkeypatch) -> None:
    state = _patch_session_state(monkeypatch)
    record = {"record_key": "record-2"}
    human_review._initialize_record_widgets(2, record, None)
    decision_key = human_review._record_widget_key(2, "record-2", "decision")
    saved_calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(human_review, "save_human_review", lambda *args: saved_calls.append(args))
    monkeypatch.setattr(human_review.st, "toast", lambda *args, **kwargs: None)

    for value in (None, "", "none", "invalid"):
        state[decision_key] = value
        human_review._autosave_record(2, 10, 20, record, None)

    assert saved_calls == []

    state[decision_key] = " INCLUDE "
    human_review._autosave_record(2, 10, 20, record, None)

    assert len(saved_calls) == 1
    assert saved_calls[0][4] == "include"


def test_busy_state_lifecycle_rejects_duplicate_tasks(monkeypatch) -> None:
    _patch_session_state(monkeypatch)

    task_id = session.begin_task("screening", 3, "screening", "preparing")

    assert task_id
    assert session.is_busy() is True
    assert session.begin_task("pdf", 3, "pdf_extraction") is None
    assert session.task_matches(task_id, task_type="screening", project_id=3)
    assert session.update_task_stage(task_id, "running") is True
    assert session.get_busy_state()["stage"] == "running"
    assert session.end_task("wrong-task") is False
    assert session.end_task(task_id) is True
    assert session.is_busy() is False


def test_dimension_completion_and_middle_removal_reindex(monkeypatch) -> None:
    state = _patch_session_state(monkeypatch)
    prefix = "screening_7"
    dimensions = []
    for name, definition in (("A", "Definition A"), ("B", "Definition B"), ("C", "Definition C")):
        dimension = llm_screening._empty_dimension()
        dimension["field_name"] = name
        dimension["definition"] = definition
        dimensions.append(dimension)

    assert llm_screening._dimension_is_complete({"field_name": "A", "definition": ""}) is False
    assert llm_screening._dimension_is_complete(dimensions[0]) is True
    assert llm_screening._completed_dimension_count(dimensions) == 3

    state[f"{prefix}_dimensions"] = dimensions
    llm_screening._sync_dimension_widget_state(prefix, dimensions)
    state[f"{prefix}_pending_dimension_action"] = ("remove", 1)
    llm_screening._apply_pending_dimension_action(prefix)

    updated = state[f"{prefix}_dimensions"]
    assert [item["id"] for item in updated] == ["D1", "D2"]
    assert [item["field_name"] for item in updated] == ["A", "C"]
    assert not any(key.startswith(f"{prefix}_dim_") and key.endswith("_2") for key in state)


def test_blank_draft_reset_preserves_history_state(monkeypatch) -> None:
    state = _patch_session_state(monkeypatch)
    prefix = "screening_9"
    llm_screening._ensure_state(prefix)
    dimensions = llm_screening._default_dimensions()
    dimensions[0]["field_name"] = "Population"
    dimensions[0]["definition"] = "Target population"
    state[f"{prefix}_dimensions"] = dimensions
    llm_screening._sync_dimension_widget_state(prefix, dimensions)
    state[f"{prefix}_review_topic"] = "Unsaved topic"
    state[f"{prefix}_prompt_editor"] = "Unsaved prompt"
    state[f"{prefix}_bilingual"] = {"english": "A", "chinese": "B"}
    state[f"{prefix}_prompt_library_open_ids"] = {11}
    state[f"{prefix}_criteria_library_open_ids"] = {12}
    state[f"{prefix}_last_saved_prompt_id"] = 15

    llm_screening._reset_draft_state(prefix)
    reset_dimensions = state[f"{prefix}_dimensions"]

    assert state[f"{prefix}_review_topic"] == ""
    assert state[f"{prefix}_prompt_editor"] == ""
    assert state[f"{prefix}_bilingual"] is None
    assert len(reset_dimensions) == 1
    assert reset_dimensions[0]["field_name"] == ""
    assert state[f"{prefix}_prompt_library_open_ids"] == {11}
    assert state[f"{prefix}_criteria_library_open_ids"] == {12}
    assert state[f"{prefix}_last_saved_prompt_id"] == 15
    assert llm_screening._draft_is_dirty(prefix, reset_dimensions) is False

    state[f"{prefix}_review_topic"] = "Changed"
    assert llm_screening._draft_is_dirty(prefix, reset_dimensions) is True


def test_pending_settings_task_applies_result_and_unlocks(monkeypatch) -> None:
    state = _patch_session_state(monkeypatch)
    prefix = "screening_10"
    llm_screening._ensure_state(prefix)
    dimensions = llm_screening._default_dimensions()
    state[f"{prefix}_dimensions"] = dimensions
    task_id = session.begin_task("criteria_expansion", 10, "screening_settings", "starting")
    state[f"{prefix}_pending_settings_task"] = {
        "task_id": task_id,
        "kind": "criteria_expansion",
        "phase": "run",
    }
    expanded = {
        "review_topic": "Expanded",
        "review_type": "scoping review",
        "review_objective": "Objective",
        "target_literature_type": "primary studies",
        "inclusion_criteria": "Include",
        "exclusion_criteria": "Exclude",
        "dimensions": dimensions,
    }
    monkeypatch.setattr(llm_screening, "expand_criteria_with_ai", lambda *args, **kwargs: expanded)
    monkeypatch.setattr(llm_screening.st, "rerun", lambda: None)

    llm_screening._run_pending_settings_task(prefix, 10, 5, dimensions)

    assert state[f"{prefix}_pending_settings_task"]["phase"] == "apply"
    assert session.is_busy() is True
    llm_screening._apply_pending_settings_result(prefix)
    assert state[f"{prefix}_expanded_topic"] == "Expanded"
    assert state[f"{prefix}_pending_settings_task"] is None
    assert session.is_busy() is False


def test_pending_settings_task_failure_unlocks(monkeypatch) -> None:
    state = _patch_session_state(monkeypatch)
    prefix = "screening_11"
    llm_screening._ensure_state(prefix)
    dimensions = llm_screening._default_dimensions()
    state[f"{prefix}_dimensions"] = dimensions
    task_id = session.begin_task("criteria_expansion", 11, "screening_settings", "starting")
    state[f"{prefix}_pending_settings_task"] = {
        "task_id": task_id,
        "kind": "criteria_expansion",
        "phase": "run",
    }

    def fail_expansion(*args, **kwargs):
        raise RuntimeError("controlled failure")

    monkeypatch.setattr(llm_screening, "expand_criteria_with_ai", fail_expansion)
    monkeypatch.setattr(llm_screening.st, "rerun", lambda: None)

    llm_screening._run_pending_settings_task(prefix, 11, 5, dimensions)

    assert state[f"{prefix}_pending_settings_task"] is None
    assert state[f"{prefix}_task_notice"][0] == "error"
    assert session.is_busy() is False


class _ProgressStub:
    def progress(self, value: float) -> None:
        self.value = value


class _CaptionStub:
    def caption(self, value: str) -> None:
        self.value = value


class _StatusStub:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        return False

    def update(self, **kwargs) -> None:
        self.update_kwargs = kwargs


def _patch_task_widgets(monkeypatch, module) -> None:
    monkeypatch.setattr(module.st, "progress", lambda value: _ProgressStub())
    monkeypatch.setattr(module.st, "empty", lambda: _CaptionStub())
    monkeypatch.setattr(module.st, "status", lambda *args, **kwargs: _StatusStub())
    monkeypatch.setattr(module.st, "rerun", lambda: None)


def _prepare_screening_task(monkeypatch, project_id: int = 20):
    state = _patch_session_state(monkeypatch)
    prefix = f"screening_{project_id}"
    llm_screening._ensure_state(prefix)
    state[f"{prefix}_batch_size"] = 10
    state[f"{prefix}_rate_limit"] = 60
    state[f"{prefix}_temperature"] = 0.2
    task_id = session.begin_task("screening", project_id, "screening", "starting")
    state[f"{prefix}_pending_screening_task"] = {"task_id": task_id, "phase": "run"}
    _patch_task_widgets(monkeypatch, llm_screening)
    dataframe = pd.DataFrame([{"Record-id": "1", "Title": "A", "Abstract": "B"}])
    file_record = {"id": 4}
    active_prompt = {"id": 8, "prompt_text": "Prompt", "criteria_snapshot_id": None}
    return state, prefix, task_id, dataframe, file_record, active_prompt


def test_pending_screening_task_success_unlocks(monkeypatch) -> None:
    state, prefix, _task_id, dataframe, file_record, active_prompt = _prepare_screening_task(monkeypatch)
    progress_events: list[tuple[int, int]] = []

    def fake_run(*args, **kwargs):
        kwargs["progress_callback"](1, 1)
        progress_events.append((1, 1))
        return {"run_id": 42}

    monkeypatch.setattr(llm_screening, "run_screening", fake_run)
    llm_screening._run_pending_screening_task(
        prefix,
        20,
        5,
        file_record,
        dataframe,
        active_prompt,
    )

    assert progress_events == [(1, 1)]
    assert state[f"{prefix}_pending_screening_task"] is None
    assert state[f"{prefix}_task_notice"][0] == "success"
    assert "#42" in state[f"{prefix}_task_notice"][1]
    assert session.is_busy() is False


def test_pending_screening_task_failure_unlocks(monkeypatch) -> None:
    state, prefix, _task_id, dataframe, file_record, active_prompt = _prepare_screening_task(
        monkeypatch,
        project_id=21,
    )

    def fail_run(*args, **kwargs):
        raise RuntimeError("controlled screening failure")

    monkeypatch.setattr(llm_screening, "run_screening", fail_run)
    llm_screening._run_pending_screening_task(
        prefix,
        21,
        5,
        file_record,
        dataframe,
        active_prompt,
    )

    assert state[f"{prefix}_pending_screening_task"] is None
    assert state[f"{prefix}_task_notice"][0] == "error"
    assert session.is_busy() is False


def test_pending_topic_task_success_unlocks_without_heavy_import(monkeypatch) -> None:
    state = _patch_session_state(monkeypatch)
    project_id = 30
    prefix = f"bertopic_{project_id}"
    bertopic_analysis._ensure_state(project_id)
    task_id = session.begin_task("bertopic", project_id, "bertopic", "starting")
    state[f"{prefix}_pending_topic_task"] = {"task_id": task_id, "phase": "run"}
    _patch_task_widgets(monkeypatch, bertopic_analysis)
    stages: list[str] = []

    def fake_topic_run(*args, **kwargs):
        kwargs["progress_callback"]("prepare_data")
        stages.append("prepare_data")
        return {"run_id": 51}

    monkeypatch.setattr(bertopic_analysis, "run_bertopic", fake_topic_run)
    dataframe = pd.DataFrame([{"Title": "A", "Abstract": "B"}] * 4)
    bertopic_analysis._run_pending_topic_task(
        prefix,
        project_id,
        5,
        dataframe,
        "upload_new_dataset",
        9,
        None,
    )

    assert stages == ["prepare_data"]
    assert state[f"{prefix}_pending_topic_task"] is None
    assert state[f"{prefix}_task_notice"][0] == "success"
    assert session.is_busy() is False


def test_pending_topic_task_failure_unlocks(monkeypatch) -> None:
    state = _patch_session_state(monkeypatch)
    project_id = 31
    prefix = f"bertopic_{project_id}"
    bertopic_analysis._ensure_state(project_id)
    task_id = session.begin_task("bertopic", project_id, "bertopic", "starting")
    state[f"{prefix}_pending_topic_task"] = {"task_id": task_id, "phase": "run"}
    _patch_task_widgets(monkeypatch, bertopic_analysis)
    monkeypatch.setattr(
        bertopic_analysis,
        "run_bertopic",
        lambda *args, **kwargs: (_ for _ in ()).throw(bertopic_analysis.BERTopicRuntimeError("failed")),
    )

    bertopic_analysis._run_pending_topic_task(
        prefix,
        project_id,
        5,
        pd.DataFrame([{"Title": "A", "Abstract": "B"}] * 4),
        "upload_new_dataset",
        9,
        None,
    )

    assert state[f"{prefix}_task_notice"][0] == "error"
    assert session.is_busy() is False


def test_pending_bertopic_ai_task_unlocks(monkeypatch) -> None:
    state = _patch_session_state(monkeypatch)
    project_id = 32
    prefix = f"bertopic_{project_id}"
    bertopic_analysis._ensure_state(project_id)
    task_id = session.begin_task("bertopic_ai", project_id, "bertopic", "starting")
    state[f"{prefix}_pending_ai_task"] = {
        "task_id": task_id,
        "phase": "run",
        "run_id": 70,
        "result_key": "topic_names",
    }
    monkeypatch.setattr(bertopic_analysis.st, "rerun", lambda: None)
    monkeypatch.setattr(bertopic_analysis.st, "button", lambda *args, **kwargs: False)
    calls: list[str] = []

    bertopic_analysis._render_ai_text_result(
        project_id,
        70,
        "topic_names",
        "topic_name_suggestions",
        "generate_topic_names",
        "",
        False,
        lambda: calls.append("generated"),
    )

    assert calls == ["generated"]
    assert state[f"{prefix}_pending_ai_task"] is None
    assert session.is_busy() is False


def test_pending_pdf_task_success_and_failure_unlock(monkeypatch) -> None:
    state = _patch_session_state(monkeypatch)
    project_id = 40
    prefix = f"pdf_{project_id}"
    pdf_extraction._ensure_state(project_id)
    _patch_task_widgets(monkeypatch, pdf_extraction)

    def start_pdf_task() -> None:
        task_id = session.begin_task("pdf_extraction", project_id, "pdf_extraction", "starting")
        state[f"{prefix}_extraction_running"] = True
        state[f"{prefix}_pending_extraction_task"] = {
            "task_id": task_id,
            "phase": "run",
            "template_id": 2,
            "columns": ["field"],
            "pdf_ids": [3],
        }

    start_pdf_task()
    monkeypatch.setattr(
        pdf_extraction,
        "run_pdf_extraction",
        lambda *args, **kwargs: {"success_count": 1, "failed_count": 0, "failures": []},
    )
    pdf_extraction._run_pending_extraction_task(prefix, project_id, 5)
    assert state[f"{prefix}_task_notice"][0] == "success"
    assert session.is_busy() is False

    start_pdf_task()
    monkeypatch.setattr(
        pdf_extraction,
        "run_pdf_extraction",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("controlled PDF failure")),
    )
    pdf_extraction._run_pending_extraction_task(prefix, project_id, 5)
    assert state[f"{prefix}_task_notice"][0] == "error"
    assert state[f"{prefix}_extraction_running"] is False
    assert session.is_busy() is False


class _ColumnStub:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        return False


def test_topic_charts_pass_project_id_and_isolate_card_failure(monkeypatch) -> None:
    columns = [_ColumnStub(), _ColumnStub(), _ColumnStub()]
    calls: list[tuple[int, str]] = []
    warnings: list[str] = []

    monkeypatch.setattr(bertopic_analysis.st, "columns", lambda count: columns)
    monkeypatch.setattr(bertopic_analysis.st, "warning", warnings.append)

    def fake_render_chart_card(column, project_id, chart_key, *args, **kwargs) -> None:
        calls.append((project_id, chart_key))
        if chart_key == "barchart":
            raise RuntimeError("controlled chart failure")

    monkeypatch.setattr(bertopic_analysis, "_render_chart_card", fake_render_chart_card)
    monkeypatch.setattr(bertopic_analysis, "t", lambda key: key)

    bertopic_analysis._render_topic_charts(
        project_id=44,
        user_id=5,
        run_id=70,
        topic_info_csv="Topic,Count\n0,3",
        topic_count=3,
        artifacts={"barchart": "a.json", "topics": "b.json", "hierarchy": "c.json"},
        diagnostics={},
        interpretations={},
    )

    assert calls == [(44, "barchart"), (44, "topics"), (44, "hierarchy")]
    assert warnings == ["chart_unavailable"]


def test_chart_card_routes_saved_interpretation_to_ai_result_panel(monkeypatch) -> None:
    captured: dict[str, object] = {}
    column = _ColumnStub()

    monkeypatch.setattr(bertopic_analysis.st, "markdown", lambda *args, **kwargs: None)
    monkeypatch.setattr(bertopic_analysis.st, "plotly_chart", lambda *args, **kwargs: None)
    monkeypatch.setattr(bertopic_analysis, "load_plotly_artifact", lambda path: {"data": [], "layout": {}})
    monkeypatch.setattr(bertopic_analysis.go, "Figure", lambda payload: payload)
    monkeypatch.setattr(bertopic_analysis, "_apply_chart_layout", lambda figure, *args: figure)
    monkeypatch.setattr(bertopic_analysis, "get_active_api_config", lambda user_id: None)

    def capture_ai_result(
        project_id,
        run_id,
        result_key,
        title_key,
        button_key,
        current_text,
        disabled,
        generate_fn,
        result_height=220,
    ) -> None:
        captured.update(
            project_id=project_id,
            run_id=run_id,
            result_key=result_key,
            current_text=current_text,
            disabled=disabled,
            result_height=result_height,
        )

    monkeypatch.setattr(bertopic_analysis, "_render_ai_text_result", capture_ai_result)

    bertopic_analysis._render_chart_card(
        column,
        44,
        "topics",
        "topics.json",
        {},
        "saved interpretation",
        70,
        "Topic,Count\n0,3",
        5,
        3,
    )

    assert captured == {
        "project_id": 44,
        "run_id": 70,
        "result_key": "interpret_topics",
        "current_text": "saved interpretation",
        "disabled": True,
        "result_height": 220,
    }

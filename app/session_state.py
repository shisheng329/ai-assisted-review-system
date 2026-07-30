from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import streamlit as st


LANGUAGE = "language"
CURRENT_MODULE = "current_module"
CURRENT_PROJECT_ID = "current_project_id"
CURRENT_USER = "current_user"
AUTH_VIEW = "auth_view"
SHOW_CREATE_PROJECT = "show_create_project"
EDITING_PROJECT_ID = "editing_project_id"
PENDING_DELETE_PROJECT_ID = "pending_delete_project_id"
PENDING_DATASET_UPLOAD = "pending_dataset_upload"
PENDING_DELETE_DATA_FILE_ID = "pending_delete_data_file_id"
PENDING_DELETE_TOPIC_RUN_ID = "pending_delete_topic_run_id"
DELETE_API_CONFIG_ID = "delete_api_config_id"
BUSY_STATE = "busy_state"


def _empty_busy_state() -> dict[str, Any]:
    return {
        "is_busy": False,
        "task_type": "",
        "task_id": "",
        "project_id": None,
        "module": "",
        "started_at": "",
        "stage": "",
    }


def project_key(project_id: int | str, name: str) -> str:
    return f"project_{project_id}_{name}"


def get(key: str, default: Any = None) -> Any:
    return st.session_state.get(key, default)


def set_value(key: str, value: Any) -> None:
    st.session_state[key] = value


def set_default(key: str, value: Any) -> Any:
    return st.session_state.setdefault(key, value)


def pop(key: str, default: Any = None) -> Any:
    return st.session_state.pop(key, default)


def get_busy_state() -> dict[str, Any]:
    state = st.session_state.get(BUSY_STATE)
    if not isinstance(state, dict):
        state = _empty_busy_state()
        st.session_state[BUSY_STATE] = state
    return {**_empty_busy_state(), **state}


def is_busy() -> bool:
    return bool(get_busy_state()["is_busy"])


def begin_task(
    task_type: str,
    project_id: int,
    module: str,
    stage: str = "",
) -> str | None:
    if is_busy():
        return None
    task_id = uuid4().hex
    st.session_state[BUSY_STATE] = {
        "is_busy": True,
        "task_type": str(task_type),
        "task_id": task_id,
        "project_id": int(project_id),
        "module": str(module),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "stage": str(stage),
    }
    return task_id


def update_task_stage(task_id: str, stage: str) -> bool:
    state = get_busy_state()
    if not state["is_busy"] or state["task_id"] != task_id:
        return False
    st.session_state[BUSY_STATE] = {**state, "stage": str(stage)}
    return True


def task_matches(
    task_id: str | None = None,
    *,
    task_type: str | None = None,
    module: str | None = None,
    project_id: int | None = None,
) -> bool:
    state = get_busy_state()
    if not state["is_busy"]:
        return False
    checks = (
        task_id is None or state["task_id"] == task_id,
        task_type is None or state["task_type"] == task_type,
        module is None or state["module"] == module,
        project_id is None or state["project_id"] == int(project_id),
    )
    return all(checks)


def end_task(task_id: str) -> bool:
    state = get_busy_state()
    if not state["is_busy"] or state["task_id"] != task_id:
        return False
    st.session_state[BUSY_STATE] = _empty_busy_state()
    return True


def clear_busy_state() -> None:
    st.session_state[BUSY_STATE] = _empty_busy_state()

from __future__ import annotations

import json
import logging
from typing import Any

import plotly.express as px
import streamlit as st

from app import session_state as ss
from app import ui
from app.services.i18n import t
from app.services.llm import get_active_api_config
from app.services.screening import (
    assemble_prompt,
    assemble_prompt_components,
    create_bilingual_review,
    delete_criteria_snapshot,
    delete_prompt_version,
    ScreeningRunInUseError,
    delete_screening_run,
    expand_criteria_with_ai,
    get_active_prompt_version,
    get_criteria_snapshot,
    get_existing_screening_runs_for_file,
    get_prompt_version,
    get_screening_results,
    list_criteria_snapshots,
    list_prompt_versions,
    list_screening_runs,
    run_screening,
    save_criteria_snapshot,
    save_prompt_version,
    set_active_prompt_version,
)
from app.services.storage import ManagedFileMissingError, get_active_data_file, load_project_dataframe, require_existing_path
from app.services.prompting import DIMENSION_FIELDS, normalize_dimensions as normalize_prompt_dimensions


logger = logging.getLogger(__name__)


def _empty_dimension() -> dict[str, str]:
    item = {field: "" for field in DIMENSION_FIELDS}
    item.update({"id": "", "name": "", "description": ""})
    return item


def _default_dimensions() -> list[dict[str, str]]:
    item = _empty_dimension()
    item["id"] = "D1"
    return [item]


def _prefix(project_id: int) -> str:
    return f"screening_{project_id}"


def _ensure_state(prefix: str) -> None:
    defaults: dict[str, Any] = {
        f"{prefix}_review_topic": "",
        f"{prefix}_review_type": "",
        f"{prefix}_review_objective": "",
        f"{prefix}_target_literature_type": "",
        f"{prefix}_key_points": "",
        f"{prefix}_inclusion": "",
        f"{prefix}_exclusion": "",
        f"{prefix}_dimensions": _default_dimensions(),
        f"{prefix}_ai_expanded": None,
        f"{prefix}_expanded_topic": "",
        f"{prefix}_expanded_type": "",
        f"{prefix}_expanded_objective": "",
        f"{prefix}_expanded_target_type": "",
        f"{prefix}_expanded_include": "",
        f"{prefix}_expanded_exclude": "",
        f"{prefix}_expanded_dims": "",
        f"{prefix}_prompt": "",
        f"{prefix}_prompt_editor": "",
        f"{prefix}_assembled_prompt_text": "",
        f"{prefix}_prompt_components": None,
        f"{prefix}_bilingual": None,
        f"{prefix}_workflow_mode": "use_ai",
        f"{prefix}_batch_size": 10,
        f"{prefix}_rate_limit": 60,
        f"{prefix}_temperature": 0.2,
        f"{prefix}_last_saved_criteria_signature": "",
        f"{prefix}_last_saved_criteria_id": None,
        f"{prefix}_pending_dimension_action": None,
        f"{prefix}_pending_load_criteria_id": None,
        f"{prefix}_pending_load_prompt_id": None,
        f"{prefix}_pending_delete_criteria_id": None,
        f"{prefix}_pending_delete_prompt_id": None,
        f"{prefix}_pending_delete_screening_run_id": None,
        f"{prefix}_criteria_library_open_ids": set(),
        f"{prefix}_prompt_library_open_ids": set(),
        f"{prefix}_show_save_criteria_dialog": False,
        f"{prefix}_confirm_start_screening": False,
        f"{prefix}_draft_source_kind": "new",
        f"{prefix}_draft_source_id": None,
        f"{prefix}_draft_source_name": "",
        f"{prefix}_draft_baseline_signature": "",
        f"{prefix}_prompt_baseline_text": "",
        f"{prefix}_bilingual_baseline_json": "null",
        f"{prefix}_show_new_draft_dialog": False,
        f"{prefix}_pending_draft_reset": False,
        f"{prefix}_pending_settings_task": None,
        f"{prefix}_pending_screening_task": None,
        f"{prefix}_task_notice": None,
        f"{prefix}_last_saved_prompt_id": None,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def _normalize_dimensions(dimensions: list[dict[str, str]]) -> list[dict[str, str]]:
    normalized = normalize_prompt_dimensions(dimensions or _default_dimensions())
    return normalized or _default_dimensions()


def _dimension_is_complete(dimension: dict[str, str]) -> bool:
    return bool(str(dimension.get("field_name", "")).strip() and str(dimension.get("definition", "")).strip())


def _completed_dimension_count(dimensions: list[dict[str, str]]) -> int:
    return sum(1 for dimension in dimensions if _dimension_is_complete(dimension))


def _clear_dimension_widget_state(prefix: str) -> None:
    widget_prefix = f"{prefix}_dim_"
    for key in list(st.session_state):
        if key.startswith(widget_prefix):
            st.session_state.pop(key, None)


def _set_draft_source(prefix: str, kind: str, item_id: int | None = None, name: str = "") -> None:
    st.session_state[f"{prefix}_draft_source_kind"] = kind
    st.session_state[f"{prefix}_draft_source_id"] = item_id
    st.session_state[f"{prefix}_draft_source_name"] = name


def _bilingual_signature(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _draft_is_dirty(prefix: str, dimensions: list[dict[str, str]]) -> bool:
    criteria_dirty = _criteria_signature(prefix, dimensions) != st.session_state.get(
        f"{prefix}_draft_baseline_signature", ""
    )
    prompt_dirty = str(st.session_state.get(f"{prefix}_prompt_editor", "")) != str(
        st.session_state.get(f"{prefix}_prompt_baseline_text", "")
    )
    bilingual_dirty = _bilingual_signature(st.session_state.get(f"{prefix}_bilingual")) != st.session_state.get(
        f"{prefix}_bilingual_baseline_json", "null"
    )
    return criteria_dirty or prompt_dirty or bilingual_dirty


def _reset_draft_state(prefix: str) -> None:
    _clear_dimension_widget_state(prefix)
    st.session_state[f"{prefix}_active_rule"] = 0
    st.session_state.pop(f"{prefix}_validate_rule", None)
    for suffix in (
        "review_topic",
        "review_type",
        "review_objective",
        "target_literature_type",
        "key_points",
        "inclusion",
        "exclusion",
        "expanded_topic",
        "expanded_type",
        "expanded_objective",
        "expanded_target_type",
        "expanded_include",
        "expanded_exclude",
        "expanded_dims",
        "prompt",
        "prompt_editor",
        "assembled_prompt_text",
        "save_prompt_name",
    ):
        st.session_state[f"{prefix}_{suffix}"] = ""
    dimensions = _default_dimensions()
    st.session_state[f"{prefix}_dimensions"] = dimensions
    st.session_state[f"{prefix}_ai_expanded"] = None
    st.session_state[f"{prefix}_prompt_components"] = None
    st.session_state[f"{prefix}_bilingual"] = None
    st.session_state[f"{prefix}_workflow_mode"] = "use_ai"
    st.session_state[f"{prefix}_last_saved_criteria_id"] = None
    st.session_state[f"{prefix}_last_saved_criteria_signature"] = ""
    st.session_state[f"{prefix}_prompt_baseline_text"] = ""
    st.session_state[f"{prefix}_bilingual_baseline_json"] = "null"
    _set_draft_source(prefix, "new")
    _sync_dimension_widget_state(prefix, dimensions)
    st.session_state[f"{prefix}_draft_baseline_signature"] = _criteria_signature(prefix, dimensions)


def _apply_pending_draft_reset(prefix: str) -> None:
    if st.session_state.pop(f"{prefix}_pending_draft_reset", False):
        _reset_draft_state(prefix)
        st.session_state[f"{prefix}_step"] = 0
        st.toast(t("blank_criteria_created"))


def _ensure_draft_baseline(prefix: str, dimensions: list[dict[str, str]]) -> None:
    if not st.session_state.get(f"{prefix}_draft_baseline_signature"):
        st.session_state[f"{prefix}_draft_baseline_signature"] = _criteria_signature(prefix, dimensions)


def _dimension_field_label(field: str) -> str:
    return t(f"dimension_{field}")


def _dimension_field_placeholder(field: str) -> str:
    return t(f"dimension_{field}_placeholder")


def _sync_dimension_widget_state(prefix: str, dimensions: list[dict[str, str]]) -> None:
    for idx, dim in enumerate(_normalize_dimensions(dimensions)):
        for field in DIMENSION_FIELDS:
            st.session_state[f"{prefix}_dim_{field}_{idx}"] = dim.get(field, "")


def _collect_dimensions_from_widgets(prefix: str) -> list[dict[str, str]]:
    dimensions = _normalize_dimensions(st.session_state.get(f"{prefix}_dimensions", _default_dimensions()))
    collected: list[dict[str, str]] = []
    for idx, dim in enumerate(dimensions):
        item = {"id": f"D{idx + 1}"}
        for field in DIMENSION_FIELDS:
            item[field] = str(st.session_state.get(f"{prefix}_dim_{field}_{idx}", dim.get(field, "")) or "")
        item["name"] = item["field_name"]
        item["description"] = item["definition"]
        collected.append(item)
    return collected or _default_dimensions()


def _apply_pending_dimension_action(prefix: str) -> None:
    action = st.session_state.pop(f"{prefix}_pending_dimension_action", None)
    dimensions = _collect_dimensions_from_widgets(prefix)
    if action:
        kind, index = action
        index = int(index)
        if kind == "add":
            dimensions.insert(index + 1, _empty_dimension())
        elif kind == "remove" and len(dimensions) > 1:
            dimensions.pop(index)
    dimensions = _normalize_dimensions(dimensions)
    _clear_dimension_widget_state(prefix)
    st.session_state[f"{prefix}_dimensions"] = dimensions
    _sync_dimension_widget_state(prefix, dimensions)


def _json_dump_dimensions(dimensions: list[dict[str, str]]) -> str:
    return json.dumps(_normalize_dimensions(dimensions), ensure_ascii=False, indent=2)


def _json_load_dimensions(raw: str, fallback: list[dict[str, str]]) -> list[dict[str, str]]:
    try:
        parsed = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return _normalize_dimensions(fallback)
    return _normalize_dimensions(parsed if isinstance(parsed, list) else fallback)


def _set_ai_expanded_state(prefix: str, ai_expanded: dict[str, Any] | None) -> None:
    st.session_state[f"{prefix}_ai_expanded"] = ai_expanded
    if not ai_expanded:
        st.session_state[f"{prefix}_expanded_topic"] = ""
        st.session_state[f"{prefix}_expanded_type"] = ""
        st.session_state[f"{prefix}_expanded_objective"] = ""
        st.session_state[f"{prefix}_expanded_target_type"] = ""
        st.session_state[f"{prefix}_expanded_include"] = ""
        st.session_state[f"{prefix}_expanded_exclude"] = ""
        st.session_state[f"{prefix}_expanded_dims"] = ""
        return
    payload = ai_expanded
    dimensions = _normalize_dimensions(payload.get("dimensions") or st.session_state.get(f"{prefix}_dimensions", _default_dimensions()))
    st.session_state[f"{prefix}_expanded_topic"] = payload.get("review_topic", "")
    st.session_state[f"{prefix}_expanded_type"] = payload.get("review_type", "")
    st.session_state[f"{prefix}_expanded_objective"] = payload.get("review_objective", "")
    st.session_state[f"{prefix}_expanded_target_type"] = payload.get("target_literature_type", "")
    st.session_state[f"{prefix}_expanded_include"] = payload.get("inclusion_criteria", "")
    st.session_state[f"{prefix}_expanded_exclude"] = payload.get("exclusion_criteria", "")
    st.session_state[f"{prefix}_expanded_dims"] = _json_dump_dimensions(dimensions)


def _current_ai_expanded(prefix: str) -> dict[str, Any] | None:
    keys = (
        f"{prefix}_expanded_topic",
        f"{prefix}_expanded_type",
        f"{prefix}_expanded_objective",
        f"{prefix}_expanded_target_type",
        f"{prefix}_expanded_include",
        f"{prefix}_expanded_exclude",
        f"{prefix}_expanded_dims",
    )
    if not st.session_state.get(f"{prefix}_ai_expanded") and not any(st.session_state.get(key) for key in keys):
        return None
    fallback = st.session_state.get(f"{prefix}_dimensions", _default_dimensions())
    return {
        "review_topic": st.session_state.get(f"{prefix}_expanded_topic", "").strip(),
        "review_type": st.session_state.get(f"{prefix}_expanded_type", "").strip(),
        "review_objective": st.session_state.get(f"{prefix}_expanded_objective", "").strip(),
        "target_literature_type": st.session_state.get(f"{prefix}_expanded_target_type", "").strip(),
        "inclusion_criteria": st.session_state.get(f"{prefix}_expanded_include", "").strip(),
        "exclusion_criteria": st.session_state.get(f"{prefix}_expanded_exclude", "").strip(),
        "dimensions": _json_load_dimensions(st.session_state.get(f"{prefix}_expanded_dims", ""), fallback),
    }


def _set_prompt_text(prefix: str, prompt: str, components: dict[str, object] | None = None) -> str:
    st.session_state[f"{prefix}_prompt"] = prompt
    st.session_state[f"{prefix}_prompt_editor"] = prompt
    st.session_state[f"{prefix}_assembled_prompt_text"] = prompt
    st.session_state[f"{prefix}_editor_snapshot_id"] = st.session_state.get(f"{prefix}_last_saved_criteria_id")
    st.session_state[f"{prefix}_prompt_components"] = components
    st.session_state[f"{prefix}_bilingual"] = None
    return prompt


def _criteria_signature(prefix: str, dimensions: list[dict[str, str]]) -> str:
    payload = {
        "review_topic": st.session_state.get(f"{prefix}_review_topic", ""),
        "review_type": st.session_state.get(f"{prefix}_review_type", ""),
        "review_objective": st.session_state.get(f"{prefix}_review_objective", ""),
        "target_literature_type": st.session_state.get(f"{prefix}_target_literature_type", ""),
        "key_points": st.session_state.get(f"{prefix}_key_points", ""),
        "inclusion": st.session_state.get(f"{prefix}_inclusion", ""),
        "exclusion": st.session_state.get(f"{prefix}_exclusion", ""),
        "dimensions": _normalize_dimensions(dimensions),
        "workflow_mode": st.session_state.get(f"{prefix}_workflow_mode", "use_ai"),
        "ai_expanded": _current_ai_expanded(prefix),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _criteria_saved(prefix: str, dimensions: list[dict[str, str]]) -> bool:
    return bool(st.session_state.get(f"{prefix}_last_saved_criteria_id")) and st.session_state.get(f"{prefix}_last_saved_criteria_signature") == _criteria_signature(prefix, dimensions)


def _criteria_has_content(prefix: str, dimensions: list[dict[str, str]]) -> bool:
    text_values = [
        st.session_state.get(f"{prefix}_review_topic", ""),
        st.session_state.get(f"{prefix}_review_type", ""),
        st.session_state.get(f"{prefix}_review_objective", ""),
        st.session_state.get(f"{prefix}_target_literature_type", ""),
        st.session_state.get(f"{prefix}_inclusion", ""),
        st.session_state.get(f"{prefix}_exclusion", ""),
    ]
    dim_values = [" ".join(str(dim.get(field, "")) for field in DIMENSION_FIELDS) for dim in dimensions]
    return any(str(value).strip() for value in [*text_values, *dim_values])


def _mark_criteria_saved(prefix: str, snapshot_id: int, dimensions: list[dict[str, str]]) -> None:
    st.session_state[f"{prefix}_last_saved_criteria_id"] = snapshot_id
    st.session_state[f"{prefix}_last_saved_criteria_signature"] = _criteria_signature(prefix, dimensions)
    st.session_state[f"{prefix}_draft_baseline_signature"] = _criteria_signature(prefix, dimensions)


def _save_snapshot(prefix: str, project_id: int, user_id: int, dimensions: list[dict[str, str]], name: str, include_ai_expanded: bool = True) -> int:
    ai_expanded = _current_ai_expanded(prefix) if include_ai_expanded else None
    st.session_state[f"{prefix}_ai_expanded"] = ai_expanded
    snapshot_id = save_criteria_snapshot(
        project_id,
        user_id,
        st.session_state[f"{prefix}_review_topic"],
        st.session_state[f"{prefix}_review_type"],
        st.session_state[f"{prefix}_review_objective"],
        st.session_state[f"{prefix}_target_literature_type"],
        st.session_state.get(f"{prefix}_key_points", ""),
        st.session_state[f"{prefix}_inclusion"],
        st.session_state[f"{prefix}_exclusion"],
        _normalize_dimensions(dimensions),
        ai_expanded,
        name=name,
    )
    _mark_criteria_saved(prefix, snapshot_id, dimensions)
    _set_draft_source(prefix, "saved", snapshot_id, name)
    return snapshot_id


def _assemble_from_state(prefix: str, dimensions: list[dict[str, str]]) -> str:
    workflow_mode = st.session_state.get(f"{prefix}_workflow_mode", "use_ai")
    if workflow_mode == "use_ai":
        expanded = _current_ai_expanded(prefix)
        if expanded:
            prompt = assemble_prompt(
                expanded.get("review_topic", ""),
                expanded.get("review_type", ""),
                expanded.get("review_objective", ""),
                expanded.get("target_literature_type", ""),
                expanded.get("inclusion_criteria", ""),
                expanded.get("exclusion_criteria", ""),
                expanded.get("dimensions", dimensions),
            )
            components = assemble_prompt_components(
                expanded.get("review_topic", ""),
                expanded.get("review_type", ""),
                expanded.get("review_objective", ""),
                expanded.get("target_literature_type", ""),
                expanded.get("inclusion_criteria", ""),
                expanded.get("exclusion_criteria", ""),
                expanded.get("dimensions", dimensions),
            )
            return _set_prompt_text(prefix, prompt, components)

    prompt = assemble_prompt(
        st.session_state[f"{prefix}_review_topic"],
        st.session_state[f"{prefix}_review_type"],
        st.session_state[f"{prefix}_review_objective"],
        st.session_state[f"{prefix}_target_literature_type"],
        st.session_state[f"{prefix}_inclusion"],
        st.session_state[f"{prefix}_exclusion"],
        dimensions,
    )
    components = assemble_prompt_components(
        st.session_state[f"{prefix}_review_topic"],
        st.session_state[f"{prefix}_review_type"],
        st.session_state[f"{prefix}_review_objective"],
        st.session_state[f"{prefix}_target_literature_type"],
        st.session_state[f"{prefix}_inclusion"],
        st.session_state[f"{prefix}_exclusion"],
        dimensions,
    )
    return _set_prompt_text(prefix, prompt, components)


def _load_snapshot_into_state(prefix: str, snapshot: dict[str, Any]) -> None:
    dimensions = _normalize_dimensions(snapshot.get("dimensions") or _default_dimensions())
    st.session_state[f"{prefix}_review_topic"] = snapshot.get("review_topic", "")
    st.session_state[f"{prefix}_review_type"] = snapshot.get("review_type", "")
    st.session_state[f"{prefix}_review_objective"] = snapshot.get("review_objective", "")
    st.session_state[f"{prefix}_target_literature_type"] = snapshot.get("target_literature_type", "")
    st.session_state[f"{prefix}_key_points"] = snapshot.get("key_points", "")
    st.session_state[f"{prefix}_inclusion"] = snapshot.get("inclusion_draft", "")
    st.session_state[f"{prefix}_exclusion"] = snapshot.get("exclusion_draft", "")
    _set_draft_source(prefix, "loaded", int(snapshot["id"]), str(snapshot.get("name") or snapshot["id"]))
    st.session_state[f"{prefix}_dimensions"] = dimensions
    _sync_dimension_widget_state(prefix, dimensions)
    _set_ai_expanded_state(prefix, snapshot.get("ai_expanded"))
    st.session_state[f"{prefix}_workflow_mode"] = "use_ai" if snapshot.get("ai_expanded") else "skip_ai"
    _mark_criteria_saved(prefix, int(snapshot["id"]), dimensions)


def _load_prompt_into_state(prefix: str, version: dict[str, Any]) -> None:
    prompt_text = version.get("prompt_text", "")
    st.session_state[f"{prefix}_prompt"] = prompt_text
    st.session_state[f"{prefix}_prompt_editor"] = prompt_text
    st.session_state[f"{prefix}_assembled_prompt_text"] = prompt_text
    st.session_state[f"{prefix}_editor_snapshot_id"] = version.get("criteria_snapshot_id")
    bilingual = version.get("bilingual")
    st.session_state[f"{prefix}_bilingual"] = bilingual
    st.session_state[f"{prefix}_prompt_baseline_text"] = prompt_text
    st.session_state[f"{prefix}_bilingual_baseline_json"] = _bilingual_signature(bilingual)
    st.session_state[f"{prefix}_last_saved_prompt_id"] = int(version["id"])
    st.session_state[f"{prefix}_prompt_components"] = (bilingual or {}).get("components") if isinstance(bilingual, dict) else None


def _apply_pending_loads(prefix: str, project_id: int, user_id: int) -> None:
    pending_criteria_id = st.session_state.pop(f"{prefix}_pending_load_criteria_id", None)
    if pending_criteria_id:
        snapshot = get_criteria_snapshot(project_id, user_id, int(pending_criteria_id))
        if snapshot:
            _load_snapshot_into_state(prefix, snapshot)
            st.session_state[f"{prefix}_step"] = 0
            st.toast(t("criteria_loaded"))

    pending_prompt_id = st.session_state.pop(f"{prefix}_pending_load_prompt_id", None)
    if pending_prompt_id:
        version = get_prompt_version(project_id, user_id, int(pending_prompt_id))
        if version:
            _load_prompt_into_state(prefix, version)
            st.session_state[f"{prefix}_step"] = 3
            st.toast(t("prompt_loaded"))


def _toggle_open(prefix: str, group: str, item_id: int) -> None:
    key = f"{prefix}_{group}_open_ids"
    open_ids = set(st.session_state.get(key, set()))
    if item_id in open_ids:
        open_ids.remove(item_id)
    else:
        open_ids.add(item_id)
    st.session_state[key] = open_ids


def _criteria_preview_text(item: dict[str, Any]) -> str:
    parts = [
        f"{t('review_topic')}\n{item.get('review_topic', '')}",
        f"{t('review_type')}\n{item.get('review_type', '')}",
        f"{t('review_objective')}\n{item.get('review_objective', '')}",
        f"{t('target_literature_type')}\n{item.get('target_literature_type', '')}",
        f"{t('inclusion_criteria')}\n{item.get('inclusion_draft', '')}",
        f"{t('exclusion_criteria')}\n{item.get('exclusion_draft', '')}",
        f"{t('dimensions')}\n{json.dumps(_normalize_dimensions(item.get('dimensions') or []), ensure_ascii=False, indent=2)}",
    ]
    return "\n\n".join(parts)


def _render_bilingual_review(prefix: str, bilingual: dict[str, Any]) -> None:
    left, right = st.columns(2)
    with left:
        ui.ai_result_panel(t("english_version"), str(bilingual.get("english", "") or ""), height=360)
    with right:
        ui.ai_result_panel(t("chinese_version"), str(bilingual.get("chinese", "") or ""), height=360)


def _render_dimensions(prefix: str, disabled: bool = False) -> list[dict[str, str]]:
    dimensions = _collect_dimensions_from_widgets(prefix)
    complete = _completed_dimension_count(dimensions)
    active_key = f"{prefix}_active_rule"
    idx = min(int(st.session_state.get(active_key, 0)), len(dimensions) - 1)
    with st.container(key="rule_editor"):
        with st.container(key="rule_toolbar"):
            title, add, remove = st.columns([6, 3, 3], vertical_alignment="center")
        if len(dimensions) == 1:
            with title:
                ui.section_title(t("rule_question"), t("rule_count").format(done=complete, count=len(dimensions)))
        else:
            idx = title.selectbox(
                t("rule_current"), range(len(dimensions)), index=idx, label_visibility="collapsed",
                format_func=lambda i: t("dim_status").format(
                    position=i + 1, name=dimensions[i]["field_name"] or t("unnamed_dimension")
                ),
                key=f"{prefix}_choose_rule_{len(dimensions)}", disabled=disabled,
            )
            st.session_state[active_key] = idx
        if add.button(t("rule_add"), key=f"{prefix}_add_dim_{idx}", use_container_width=True, disabled=disabled):
            st.session_state[f"{prefix}_pending_dimension_action"] = ("add", idx)
            st.session_state[active_key] = idx + 1
            ui.focus_field(f"{prefix}_dim_field_name_{idx + 1}")
            st.rerun()
        if remove.button(t("remove"), key=f"{prefix}_remove_dim_{idx}", help=t("remove_dimension"),
                         use_container_width=True, disabled=disabled or len(dimensions) == 1):
            st.session_state[f"{prefix}_pending_dimension_action"] = ("remove", idx)
            st.session_state[active_key] = min(idx, len(dimensions) - 2)
            st.rerun()
        st.caption(t("rule_purpose") if len(dimensions) == 1 else t("rule_count").format(
            done=complete, count=len(dimensions)
        ))
        name, definition = ui.grid_row("rule_fields", 4, align="top")
        name.text_input(
            t("rule_name"), key=f"{prefix}_dim_field_name_{idx}",
            placeholder=t("rule_sample_name"), disabled=disabled,
        )
        definition.text_area(
            t("rule_definition"), key=f"{prefix}_dim_definition_{idx}", height=76,
            placeholder=t("rule_sample_detail"), disabled=disabled,
        )
        if st.session_state.get(f"{prefix}_validate_rule") and not complete:
            if not dimensions[idx]["field_name"].strip():
                name.error(t("rule_invalid_name"))
            else:
                definition.error(t("rule_invalid_detail"))
        elif complete:
            st.session_state.pop(f"{prefix}_validate_rule", None)
        with st.expander(t("rule_more")):
            signal_cols = ui.grid_row("rule_signals", 6, align="top")
            signal_cols[0].text_area(
                _dimension_field_label("direct_positive_signals"),
                key=f"{prefix}_dim_direct_positive_signals_{idx}",
                height=96,
                placeholder=_dimension_field_placeholder("direct_positive_signals"),
                disabled=disabled,
            )
            signal_cols[1].text_area(
                _dimension_field_label("indirect_or_proxy_signals"),
                key=f"{prefix}_dim_indirect_or_proxy_signals_{idx}",
                height=96,
                placeholder=_dimension_field_placeholder("indirect_or_proxy_signals"),
                disabled=disabled,
            )
            rule_cols = st.columns(3)
            rule_cols[0].text_area(
                _dimension_field_label("yes_rule"),
                key=f"{prefix}_dim_yes_rule_{idx}",
                height=106,
                placeholder=_dimension_field_placeholder("yes_rule"),
                disabled=disabled,
            )
            rule_cols[1].text_area(
                _dimension_field_label("unclear_rule"),
                key=f"{prefix}_dim_unclear_rule_{idx}",
                height=106,
                placeholder=_dimension_field_placeholder("unclear_rule"),
                disabled=disabled,
            )
            rule_cols[2].text_area(
                _dimension_field_label("no_rule"),
                key=f"{prefix}_dim_no_rule_{idx}",
                height=106,
                placeholder=_dimension_field_placeholder("no_rule"),
                disabled=disabled,
            )
            case_cols = ui.grid_row("rule_cases", 6, align="top")
            case_cols[0].text_area(
                _dimension_field_label("do_not_exclude_cases"),
                key=f"{prefix}_dim_do_not_exclude_cases_{idx}",
                height=96,
                placeholder=_dimension_field_placeholder("do_not_exclude_cases"),
                disabled=disabled,
            )
            case_cols[1].text_area(
                _dimension_field_label("fatal_mismatch_cases"),
                key=f"{prefix}_dim_fatal_mismatch_cases_{idx}",
                height=96,
                placeholder=_dimension_field_placeholder("fatal_mismatch_cases"),
                disabled=disabled,
            )

    dimensions = _collect_dimensions_from_widgets(prefix)
    st.session_state[f"{prefix}_dimensions"] = dimensions
    return dimensions


@st.dialog(t("save_standard_name_title"))
def _render_save_criteria_dialog(prefix: str, project_id: int, user_id: int, dimensions: list[dict[str, str]]) -> None:
    st.write(t("save_standard_name_body"))
    name = st.text_input(t("criteria_name"), key=f"{prefix}_save_criteria_name_dialog")
    cancel_col, confirm_col = st.columns(2)
    if cancel_col.button(t("cancel"), key=f"{prefix}_cancel_save_criteria", use_container_width=True):
        st.session_state[f"{prefix}_show_save_criteria_dialog"] = False
        st.rerun()
    if confirm_col.button(t("save_standard"), key=f"{prefix}_confirm_save_criteria", type="primary", use_container_width=True):
        cleaned_name = name.strip()
        if not cleaned_name:
            st.error(t("criteria_name_required"))
            return
        if not _criteria_has_content(prefix, dimensions):
            st.error(t("criteria_content_required"))
            return
        if _completed_dimension_count(dimensions) < 1:
            st.error(t("dimension_required_error"))
            return
        _save_snapshot(prefix, project_id, user_id, dimensions, cleaned_name)
        st.session_state[f"{prefix}_show_save_criteria_dialog"] = False
        st.session_state[f"{prefix}_step"] = 3
        st.toast(t("criteria_saved"))
        st.rerun()


@st.dialog(t("new_blank_criteria"))
def _render_new_draft_dialog(prefix: str) -> None:
    st.write(t("new_blank_criteria_confirm"))
    cancel_col, confirm_col = st.columns(2)
    if cancel_col.button(t("cancel"), key=f"{prefix}_cancel_new_draft", use_container_width=True):
        st.session_state[f"{prefix}_show_new_draft_dialog"] = False
        st.rerun()
    if confirm_col.button(t("confirm_new_blank"), key=f"{prefix}_confirm_new_draft", type="primary", use_container_width=True):
        st.session_state[f"{prefix}_show_new_draft_dialog"] = False
        st.session_state[f"{prefix}_pending_draft_reset"] = True
        st.rerun()


def _draft_source_text(prefix: str) -> str:
    kind = str(st.session_state.get(f"{prefix}_draft_source_kind", "new"))
    name = str(st.session_state.get(f"{prefix}_draft_source_name", "") or "")
    if kind == "loaded":
        return t("draft_source_loaded").format(name=name)
    if kind == "saved":
        return t("draft_source_saved").format(name=name)
    return t("draft_source_new")


def _show_task_notice(prefix: str) -> None:
    notice = st.session_state.pop(f"{prefix}_task_notice", None)
    if not notice:
        return
    level, message = notice
    if level == "success":
        st.success(message)
    else:
        st.error(message)


def _apply_pending_settings_result(prefix: str) -> None:
    pending = st.session_state.get(f"{prefix}_pending_settings_task")
    if not isinstance(pending, dict) or pending.get("phase") != "apply":
        return
    task_id = str(pending.get("task_id") or "")
    kind = pending.get("kind")
    if kind == "criteria_expansion":
        _set_ai_expanded_state(prefix, pending.get("result"))
        st.session_state[f"{prefix}_last_saved_criteria_id"] = None
        st.session_state[f"{prefix}_task_notice"] = ("success", t("ai_expansion_complete"))
    elif kind == "bilingual_review":
        st.session_state[f"{prefix}_bilingual"] = pending.get("result")
        st.session_state[f"{prefix}_task_notice"] = ("success", t("bilingual_complete"))
    st.session_state[f"{prefix}_pending_settings_task"] = None
    ss.end_task(task_id)


def _run_pending_settings_task(
    prefix: str,
    project_id: int,
    user_id: int,
    dimensions: list[dict[str, str]],
) -> None:
    pending = st.session_state.get(f"{prefix}_pending_settings_task")
    if not isinstance(pending, dict) or pending.get("phase") != "run":
        return
    task_id = str(pending.get("task_id") or "")
    if not ss.task_matches(task_id, module="screening_settings", project_id=project_id):
        return
    try:
        kind = pending.get("kind")
        if kind == "criteria_expansion":
            ss.update_task_stage(task_id, t("ai_stage_calling"))
            result = expand_criteria_with_ai(
                user_id,
                st.session_state[f"{prefix}_review_topic"],
                st.session_state[f"{prefix}_review_type"],
                st.session_state[f"{prefix}_review_objective"],
                st.session_state[f"{prefix}_target_literature_type"],
                st.session_state[f"{prefix}_inclusion"],
                st.session_state[f"{prefix}_exclusion"],
                dimensions,
            )
        else:
            ss.update_task_stage(task_id, t("bilingual_stage_translate"))
            result = create_bilingual_review(
                user_id,
                str(st.session_state.get(f"{prefix}_prompt_editor", "")),
                st.session_state.get(f"{prefix}_prompt_components"),
            )
        pending["result"] = result
        pending["phase"] = "apply"
        st.session_state[f"{prefix}_pending_settings_task"] = pending
    except Exception:
        logger.exception("Screening settings AI task failed for project_id=%s user_id=%s", project_id, user_id)
        st.session_state[f"{prefix}_task_notice"] = ("error", t("api_connection_failed"))
        st.session_state[f"{prefix}_pending_settings_task"] = None
        ss.end_task(task_id)
    st.rerun()


def _render_criteria_library(prefix: str, project_id: int, user_id: int, disabled: bool = False) -> None:
    pending_delete_id = st.session_state.get(f"{prefix}_pending_delete_criteria_id")
    if pending_delete_id:
        ui.confirm_dialog(
            t("confirm_delete_title"),
            t("delete_criteria_confirm"),
            t("confirm_delete"),
            t("cancel"),
            lambda: delete_criteria_snapshot(project_id, user_id, int(pending_delete_id)),
            f"{prefix}_pending_delete_criteria_id",
        )

    ui.section_title(t("criteria_library"))
    snapshots = list_criteria_snapshots(project_id, user_id)
    if not snapshots:
        ui.empty_state(t("no_criteria_saved"))
        return

    with st.container(key="saved_criteria"):
        open_ids = set(st.session_state.get(f"{prefix}_criteria_library_open_ids", set()))
        for item in snapshots:
            item_id = int(item["id"])
            cols = st.columns([6, 2, 2, 2], vertical_alignment="center")
            cols[0].markdown(f"**{item.get('name') or item_id}**  ")
            cols[0].caption(item.get("created_at", ""))
            view_label = t("collapse") if item_id in open_ids else t("view")
            if cols[1].button(view_label, key=f"{prefix}_view_criteria_{item_id}", use_container_width=True):
                _toggle_open(prefix, "criteria_library", item_id)
                st.rerun()
            if cols[2].button(t("load"), key=f"{prefix}_load_criteria_{item_id}", use_container_width=True, disabled=disabled):
                st.session_state[f"{prefix}_pending_load_criteria_id"] = item_id
                st.rerun()
            with cols[3].popover(t("grid_actions"), use_container_width=True):
                remove = st.button(t("delete"), key=f"{prefix}_delete_criteria_{item_id}", disabled=disabled)
            if remove:
                st.session_state[f"{prefix}_pending_delete_criteria_id"] = item_id
                st.rerun()
            if item_id in open_ids:
                ui.ai_result_panel(t("criteria_library"), _criteria_preview_text(item), height=260)
            st.divider()


def _render_prompt_library(prefix: str, project_id: int, user_id: int, disabled: bool = False) -> None:
    pending_delete_id = st.session_state.get(f"{prefix}_pending_delete_prompt_id")
    if pending_delete_id:
        ui.confirm_dialog(
            t("confirm_delete_title"),
            t("delete_prompt_confirm"),
            t("confirm_delete"),
            t("cancel"),
            lambda: delete_prompt_version(project_id, user_id, int(pending_delete_id)),
            f"{prefix}_pending_delete_prompt_id",
        )

    ui.section_title(t("prompt_versions"))
    versions = list_prompt_versions(project_id, user_id)
    if not versions:
        ui.empty_state(t("no_prompt_saved"))
        return

    with st.container(key="saved_versions"):
        open_ids = set(st.session_state.get(f"{prefix}_prompt_library_open_ids", set()))
        for item in versions:
            item_id = int(item["id"])
            is_active = bool(item.get("is_active"))
            cols = st.columns([4, 2, 2, 2, 2], vertical_alignment="center")
            cols[0].markdown(f"**{item.get('name') or item_id}**")
            if is_active:
                cols[0].markdown(ui.status_pill(t("current_prompt_active"), variant="success"), unsafe_allow_html=True)
            cols[0].caption(item.get("created_at", ""))
            view_label = t("collapse") if item_id in open_ids else t("view")
            if cols[1].button(view_label, key=f"{prefix}_view_prompt_{item_id}", use_container_width=True):
                _toggle_open(prefix, "prompt_library", item_id)
                st.rerun()
            if cols[2].button(t("load"), key=f"{prefix}_load_prompt_{item_id}", use_container_width=True, disabled=disabled):
                st.session_state[f"{prefix}_pending_load_prompt_id"] = item_id
                st.rerun()
            if cols[3].button(
                t("set_current_prompt"),
                key=f"{prefix}_activate_prompt_{item_id}",
                use_container_width=True,
                disabled=disabled or is_active,
            ):
                set_active_prompt_version(project_id, user_id, item_id)
                st.toast(t("current_prompt_updated"))
                st.rerun()
            with cols[4].popover(t("grid_actions"), use_container_width=True):
                remove = st.button(t("delete"), key=f"{prefix}_delete_prompt_{item_id}", disabled=disabled)
            if remove:
                st.session_state[f"{prefix}_pending_delete_prompt_id"] = item_id
                st.rerun()
            if item_id in open_ids:
                ui.ai_result_panel(t("prompt_text"), item.get("prompt_text", ""), height=260)
            st.divider()


def _render_results(prefix: str, project_id: int, user_id: int, disabled: bool = False) -> None:
    runs = list_screening_runs(project_id, user_id)
    if not runs:
        ui.empty_state(t("work_empty"), t("work_empty_help"))
        return

    ui.section_title(t("screening_results"))
    st.caption(t("ai_not_final"))
    selected_run = st.selectbox(
        t("screening_run"),
        runs,
        format_func=lambda item: t("review_run_label").format(
            id=item["id"], date=ui.display_time(item["created_at"]),
            status=t("run_" + item["status"]) if item["status"] in {"completed", "failed", "running"} else item["status"],
        ),
        disabled=disabled,
    )
    st.caption(t("screening_source_identity").format(
        file=selected_run["data_file_id"],
        prompt=f"#{selected_run['prompt_version_id']}" if selected_run.get("prompt_version_id") else "—",
    ))
    result_df = get_screening_results(int(selected_run["id"]))
    if not result_df.empty:
        if selected_run["status"] == "completed":
            ui.go_button("screening_tab_human", t("go_to_review"), "screen_to_review",
                         context={f"start_review_{project_id}": True, f"human_review_source_run_{project_id}": selected_run["id"]})
        st.caption(t("review_results_hint"))
        with st.expander(t("show_ai_records")):
            if selected_run.get("export_path"):
                try:
                    export_path = require_existing_path(selected_run["export_path"])
                    with export_path.open("rb") as fh:
                        st.download_button(t("ai_export"), data=fh.read(), file_name=export_path.name, mime="text/csv")
                except ManagedFileMissingError:
                    logger.exception("Screening export file is missing for run_id=%s", selected_run["id"])
                    st.warning(t("result_file_missing"))
            dist = result_df["decision"].value_counts().reset_index()
            dist.columns = ["decision", "count"]
            fig = px.bar(dist, x="decision", y="count", color="decision", color_discrete_map={"include": "#286956", "maybe": "#ba833c", "exclude": "#a45842"})
            fig.update_layout(height=260, margin=dict(l=12, r=12, t=32, b=24))
            st.plotly_chart(fig, use_container_width=True)
            st.dataframe(
                result_df,
                use_container_width=True,
                column_config=ui.dataframe_column_config(result_df.columns),
            )
    else:
        st.info(t("no_data"))

    pending_delete_id = st.session_state.get(f"{prefix}_pending_delete_screening_run_id")

    def delete_pending_run() -> bool:
        try:
            delete_screening_run(project_id, user_id, int(pending_delete_id))
        except ScreeningRunInUseError:
            st.error(t("screening_review_dependency_delete_blocked"))
            return False
        return True

    if pending_delete_id and not disabled:
        ui.confirm_dialog(
            t("confirm_delete_title"),
            t("delete_screening_result_confirm"),
            t("confirm_delete"),
            t("cancel"),
            delete_pending_run,
            f"{prefix}_pending_delete_screening_run_id",
        )
    with st.popover(t("run_delete_menu"), disabled=disabled):
        if st.button(
            t("delete_screening_result"),
            key=f"delete_screening_run_{selected_run['id']}",
            use_container_width=True,
            disabled=disabled,
        ):
            st.session_state[f"{prefix}_pending_delete_screening_run_id"] = int(selected_run["id"])
            st.rerun()


_STEPS = ("criteria_problem", "criteria_rules", "criteria_snapshot_step", "criteria_version")


def preserve_settings_draft(project_id: int) -> None:
    # Streamlit removes keys of unmounted widgets. Keep only this project's draft inputs.
    prefix = _prefix(project_id) + "_"
    fields = {
        "review_topic", "review_type", "review_objective", "target_literature_type",
        "inclusion", "exclusion", "workflow_mode", "prompt_editor", "save_prompt_name",
    }
    for key in list(st.session_state):
        if key.startswith(prefix):
            field = key[len(prefix):]
            if field in fields or field.startswith(("dim_", "expanded_")):
                st.session_state[key] = st.session_state[key]


def _change_step(prefix: str, step: int) -> None:
    if step == 2:
        dimensions = _collect_dimensions_from_widgets(prefix)
        if not _completed_dimension_count(dimensions):
            idx = min(st.session_state.get(f"{prefix}_active_rule", 0), len(dimensions) - 1)
            st.session_state[f"{prefix}_validate_rule"] = True
            field = "definition" if dimensions[idx]["field_name"].strip() else "field_name"
            ui.focus_field(f"{prefix}_dim_{field}_{idx}")
            step = 1
    if step == len(_STEPS):
        st.session_state[f"{prefix}_resume_step"] = st.session_state.get(f"{prefix}_step", 0)
    st.session_state[f"{prefix}_step"] = step


def _step_button(prefix: str, step: int, label: str, *, primary: bool = False) -> None:
    st.button(
        label, key=f"{prefix}_to_{step}", type="primary" if primary else "secondary",
        use_container_width=True, disabled=ss.is_busy(),
        on_click=_change_step, args=(prefix, step),
    )


def _render_problem(prefix: str, busy: bool) -> None:
    st.caption(t("criteria_problem_hint"))
    st.text_area(
        t("review_topic"),
        key=f"{prefix}_review_topic",
        height=88,
        placeholder=t("review_topic_placeholder"),
        disabled=busy,
    )
    with st.expander(t("rule_study"), expanded=any(
        st.session_state.get(f"{prefix}_{key}") for key in ("review_type", "target_literature_type", "review_objective")
    )):
        meta_cols = ui.grid_row("criteria_meta", 6, align="top")
        meta_cols[0].text_input(
            t("review_type"),
            key=f"{prefix}_review_type",
            placeholder=t("review_type_example"),
            disabled=busy,
        )
        meta_cols[1].text_input(
            t("target_literature_type"),
            key=f"{prefix}_target_literature_type",
            placeholder=t("study_example"),
            disabled=busy,
        )
        st.text_area(
            t("review_objective"),
            key=f"{prefix}_review_objective",
            height=96,
            placeholder=t("review_objective_placeholder"),
            disabled=busy,
        )
    with ui.action_bar():
        _, forward = st.columns([7, 5])
        with forward:
            _step_button(prefix, 1, t("next_rules"), primary=True)


def _render_rules(prefix: str, busy: bool) -> None:
    with st.container(key="criteria_basics"):
        include, exclude = st.columns(2)
        include.text_area(t("rule_inclusion"), key=f"{prefix}_inclusion", height=95,
                          placeholder=t("inclusion_criteria_placeholder"), disabled=busy)
        exclude.text_area(t("rule_exclusion"), key=f"{prefix}_exclusion", height=95,
                          placeholder=t("exclusion_criteria_placeholder"), disabled=busy)
    _render_dimensions(prefix, disabled=busy)
    with ui.action_bar():
        back, forward = st.columns([7, 5])
        with back:
            _step_button(prefix, 0, t("previous_step"))
        with forward:
            _step_button(prefix, 2, t("next_save"), primary=True)


def _render_snapshot(prefix: str, project_id: int, user_id: int, dimensions: list[dict], busy: bool) -> None:
    api_ready = get_active_api_config(user_id) is not None
    ui.section_title(t("check_snapshot"), t("dimension_completed_count").format(count=_completed_dimension_count(dimensions)))
    with st.container(border=True):
        for label, field in (("review_topic", "review_topic"), ("inclusion_criteria", "inclusion"),
                             ("exclusion_criteria", "exclusion")):
            st.caption(t(label))
            st.text(st.session_state[f"{prefix}_{field}"].strip() or t("unspecified"))
        for item in dimensions:
            if _dimension_is_complete(item):
                st.text(f"{item['field_name']} · {item['definition']}")
    incomplete = [
        str(index) for index, item in enumerate(dimensions, start=1)
        if not _dimension_is_complete(item) and any(str(item.get(field, "")).strip() for field in DIMENSION_FIELDS)
    ]
    if not _completed_dimension_count(dimensions):
        st.warning(t("step_missing_rule"))
    elif incomplete:
        st.warning(t("work_incomplete_rules").format(items=", ".join(incomplete)))
    if st.session_state[f"{prefix}_workflow_mode"] == "use_ai" and _current_ai_expanded(prefix):
        st.info(t("expanded_note"))
    with st.expander(t("optional_expansion"), expanded=bool(_current_ai_expanded(prefix))):
        if not api_ready:
            st.caption(t("no_expansion"))
        st.radio(
            t("workflow_mode"),
            ["use_ai", "skip_ai"],
            format_func=lambda value: t("use_ai_expansion") if value == "use_ai" else t("skip_ai_expansion"),
            key=f"{prefix}_workflow_mode",
            horizontal=True,
            disabled=busy,
        )

        if st.session_state[f"{prefix}_workflow_mode"] == "use_ai":
            if st.button(t("expand_with_ai"), use_container_width=True, disabled=busy or not api_ready):
                task_id = ss.begin_task("criteria_expansion", project_id, "screening_settings", t("ai_expansion_running"))
                if task_id:
                    st.session_state[f"{prefix}_pending_settings_task"] = {
                        "task_id": task_id,
                        "kind": "criteria_expansion",
                        "phase": "run",
                    }
                    st.rerun()

            if _current_ai_expanded(prefix):
                st.text_area(t("expanded_review_topic"), key=f"{prefix}_expanded_topic", height=88, disabled=busy)
                expanded_meta_cols = ui.grid_row("criteria_saved_meta", 6, align="top")
                expanded_meta_cols[0].text_input(t("expanded_review_type"), key=f"{prefix}_expanded_type", disabled=busy)
                expanded_meta_cols[1].text_input(t("expanded_target_literature_type"), key=f"{prefix}_expanded_target_type", disabled=busy)
                st.text_area(t("expanded_review_objective"), key=f"{prefix}_expanded_objective", height=96, disabled=busy)
                st.text_area(t("expanded_inclusion_criteria"), key=f"{prefix}_expanded_include", height=120, disabled=busy)
                st.text_area(t("expanded_exclusion_criteria"), key=f"{prefix}_expanded_exclude", height=120, disabled=busy)
                st.text_area(
                    t("expanded_dimension_rules"),
                    key=f"{prefix}_expanded_dims",
                    height=220,
                    help=t("expanded_dimension_rules_help"),
                    disabled=busy,
                )

    with ui.action_bar():
        saved = _criteria_saved(prefix, dimensions)
        back, forward, *more = st.columns([1, 1.2, 1.6] if saved else [1, 2])
        with back:
            _step_button(prefix, 1, t("previous_step"))
        if forward.button(t("save_standard"), key=f"{prefix}_open_save_criteria",
                          type="secondary" if saved else "primary", use_container_width=True, disabled=busy):
            st.session_state[f"{prefix}_show_save_criteria_dialog"] = True
        if saved:
            with more[0]:
                _step_button(prefix, 3, t("confirm_criteria_next"), primary=True)
    if st.session_state.pop(f"{prefix}_show_save_criteria_dialog", False):
        _render_save_criteria_dialog(prefix, project_id, user_id, dimensions)


def _render_version(prefix: str, project_id: int, user_id: int, dimensions: list[dict], busy: bool) -> None:
    api_ready = get_active_api_config(user_id) is not None
    can_assemble = _criteria_saved(prefix, dimensions)
    has_text = bool(st.session_state[f"{prefix}_prompt_editor"].strip())
    changed_source = st.session_state.get(f"{prefix}_editor_snapshot_id") != st.session_state.get(
        f"{prefix}_last_saved_criteria_id"
    )
    if not has_text:
        st.caption(t("version_help"))
    elif changed_source:
        st.warning(t("prompt_outdated"))
    if can_assemble:
        if st.button(t("rebuild_prompt" if has_text else "assemble_prompt"), key=f"{prefix}_assemble",
                     use_container_width=True, type="secondary" if has_text else "primary",
                     help=t("draft_warning") if has_text else None, disabled=busy):
            _assemble_from_state(prefix, dimensions)
            st.rerun()
    elif not has_text:
        st.info(t("criteria_unsaved_before_prompt"))
        _step_button(prefix, 2, t("previous_step"))
    if has_text:
        st.caption(t("prompt_ready").format(length=len(st.session_state[f"{prefix}_prompt_editor"])))
    with st.expander(t("edit_prompt" if has_text else "manual_prompt"),
                     expanded=bool(st.session_state.get(f"{prefix}_bilingual"))):
        if not api_ready:
            st.caption(t("instructions_optional"))
        prompt_text = st.text_area(t("prompt_text"), key=f"{prefix}_prompt_editor", height=300, disabled=busy)
        st.session_state[f"{prefix}_prompt"] = prompt_text

        if st.button(
            t("bilingual_compare"),
            key=f"{prefix}_review_prompt_button",
            use_container_width=True,
            disabled=busy or not api_ready or not prompt_text.strip(),
        ):
            task_id = ss.begin_task("bilingual_review", project_id, "screening_settings", t("bilingual_running"))
            if task_id:
                st.session_state[f"{prefix}_pending_settings_task"] = {
                    "task_id": task_id,
                    "kind": "bilingual_review",
                    "phase": "run",
                }
                st.rerun()

        bilingual = st.session_state.get(f"{prefix}_bilingual")
        if bilingual:
            ui.section_title(t("bilingual_compare"))
            _render_bilingual_review(prefix, bilingual)

    with ui.action_bar():
        prompt_name_col, save_prompt_col = st.columns([2.4, 1], vertical_alignment="bottom")
    prompt_name = prompt_name_col.text_input(
        t("prompt_name"), label_visibility="collapsed",
        key=f"{prefix}_save_prompt_name",
        placeholder=t("activate_name") + " · " + t("version_example"),
        disabled=busy,
    )
    if save_prompt_col.button(
        t("save_prompt"), type="primary",
        use_container_width=True,
        disabled=busy or not prompt_text.strip(),
    ):
        cleaned_prompt_name = prompt_name.strip()
        if not cleaned_prompt_name:
            prompt_name_col.error(t("prompt_name_required"))
            ui.focus_field(f"{prefix}_save_prompt_name")
        else:
            version_id = save_prompt_version(
                project_id,
                user_id,
                prompt_text,
                st.session_state.get(f"{prefix}_bilingual"),
                name=cleaned_prompt_name,
                criteria_snapshot_id=st.session_state.get(f"{prefix}_last_saved_criteria_id"),
                make_active=True,
            )
            st.session_state[f"{prefix}_prompt_baseline_text"] = prompt_text
            st.session_state[f"{prefix}_bilingual_baseline_json"] = _bilingual_signature(
                st.session_state.get(f"{prefix}_bilingual")
            )
            st.session_state[f"{prefix}_last_saved_prompt_id"] = version_id
            st.session_state[f"{prefix}_just_activated"] = version_id
            st.toast(f"{t('prompt_saved')} #{version_id}")
            st.rerun()


def render_settings(project: dict[str, object], user: dict[str, object]) -> None:
    project_id = int(project["id"])
    user_id = int(user["id"])
    prefix = _prefix(project_id)
    _ensure_state(prefix)
    _apply_pending_draft_reset(prefix)
    _apply_pending_settings_result(prefix)

    _apply_pending_loads(prefix, project_id, user_id)
    _apply_pending_dimension_action(prefix)
    dimensions = _collect_dimensions_from_widgets(prefix)
    _ensure_draft_baseline(prefix, dimensions)
    busy = ss.is_busy()
    _show_task_notice(prefix)

    step = int(st.session_state.get(f"{prefix}_step", 0))
    history = step == len(_STEPS)
    ui.reading_context("criteria", step)
    with st.container(key="draft_source"):
        source_cols = st.columns([6, 3, 3], vertical_alignment="center")
    source_cols[2].button(
        t("resume_draft" if history else "criteria_history"),
        key=f"{prefix}_history", use_container_width=True, disabled=busy,
        icon=":material/arrow_back:" if history else ":material/history:",
        on_click=_change_step, args=(prefix, st.session_state.get(f"{prefix}_resume_step", 0) if history else len(_STEPS)),
    )
    source_cols[0].markdown(f"**{_draft_source_text(prefix)}**")
    if _draft_is_dirty(prefix, dimensions):
        source_cols[0].caption(t("draft_has_unsaved_changes"))
    if source_cols[1].button(t("new_blank_criteria"), key=f"{prefix}_new_blank_criteria", use_container_width=True, disabled=busy):
        if _draft_is_dirty(prefix, dimensions):
            st.session_state[f"{prefix}_show_new_draft_dialog"] = True
        else:
            st.session_state[f"{prefix}_pending_draft_reset"] = True
        st.rerun()
    if st.session_state.get(f"{prefix}_show_new_draft_dialog"):
        _render_new_draft_dialog(prefix)

    if not history:
        with st.container(key="criteria_steps"):
            for index, (column, label) in enumerate(zip(st.columns(len(_STEPS)), _STEPS, strict=True)):
                column.button(
                    f"{index + 1}  {t(label)}", key=f"{prefix}_step_{index}", use_container_width=True,
                    type="primary" if index == step else "secondary", disabled=busy,
                    on_click=_change_step, args=(prefix, index),
                )
        with st.container(key="compact_steps"):
            select_key = f"{prefix}_step_picker_{step}"

            def select_step() -> None:
                _change_step(prefix, st.session_state[select_key])
                st.session_state[select_key] = st.session_state[f"{prefix}_step"]

            st.selectbox(
                t("screening_settings"), range(len(_STEPS)), index=step, key=select_key,
                format_func=lambda i: t("phase_step").format(number=i + 1, name=t(_STEPS[i])),
                disabled=busy, on_change=select_step, label_visibility="collapsed",
            )
    active = get_active_prompt_version(project_id, user_id)
    just_activated = False
    if active:
        info, action = ui.grid_row("criteria_active", 9)
        just_activated = st.session_state.pop(f"{prefix}_just_activated", None) == active["id"]
        if just_activated:
            info.success(t("version_saved_go").format(name=active["name"]))
        else:
            info.caption(t("active_version").format(**active) + " · " + t("active_version_draft"))
        with action:
            ui.go_button("screening", t("ready_screen"), "settings_run", primary=just_activated)

    if step == 0:
        _render_problem(prefix, busy)
    elif step == 1:
        _render_rules(prefix, busy)
    elif step == 2:
        _render_snapshot(prefix, project_id, user_id, dimensions, busy)
    elif step == 3:
        if just_activated:
            ui.reading_context("criteria", step, "activated")
            st.button(t("work_edit_version"), key=f"{prefix}_continue_editing", disabled=busy)
        else:
            _render_version(prefix, project_id, user_id, dimensions, busy)
    else:
        st.caption(t("version_library_notice"))
        criteria, versions = st.tabs([t("criteria_shelf"), t("versions_shelf")])
        with criteria:
            _render_criteria_library(prefix, project_id, user_id, disabled=busy)
        with versions:
            _render_prompt_library(prefix, project_id, user_id, disabled=busy)

    _run_pending_settings_task(prefix, project_id, user_id, dimensions)


def _run_pending_screening_task(
    prefix: str,
    project_id: int,
    user_id: int,
    file_record: dict[str, Any] | None,
    dataframe: Any,
    active_prompt: dict[str, Any] | None,
) -> None:
    pending = st.session_state.get(f"{prefix}_pending_screening_task")
    if not isinstance(pending, dict) or pending.get("phase") != "run":
        return
    task_id = str(pending.get("task_id") or "")
    if not ss.task_matches(task_id, module="screening", project_id=project_id):
        return

    try:
        if file_record is None or dataframe is None or dataframe.empty or active_prompt is None:
            raise ValueError("Screening inputs are no longer available")
        ss.update_task_stage(task_id, t("screening_running"))
        progress_bar = st.progress(0)
        progress_text = st.empty()

        def _progress(done: int, total: int) -> None:
            ratio = 0 if total <= 0 else min(1.0, done / total)
            progress_bar.progress(ratio)
            progress_text.caption(t("screening_progress_text").format(done=done, total=total))

        dimensions = _normalize_dimensions(st.session_state.get(f"{prefix}_dimensions", _default_dimensions()))
        criteria_id = active_prompt.get("criteria_snapshot_id")
        if criteria_id:
            snapshot = get_criteria_snapshot(project_id, user_id, int(criteria_id))
            if snapshot:
                dimensions = _normalize_dimensions(snapshot.get("dimensions") or dimensions)

        result = run_screening(
            project_id,
            user_id,
            int(file_record["id"]),
            dataframe,
            str(active_prompt["prompt_text"]),
            dimensions,
            int(st.session_state[f"{prefix}_batch_size"]),
            int(st.session_state[f"{prefix}_rate_limit"]),
            float(st.session_state[f"{prefix}_temperature"]),
            int(active_prompt["id"]),
            progress_callback=_progress,
        )
        st.session_state[f"{prefix}_open_section"] = "history"
        st.session_state[f"{prefix}_task_notice"] = (
            "success",
            f"{t('run_complete')} #{result['run_id']}",
        )
    except ManagedFileMissingError:
        logger.exception("Screening source file is missing for project_id=%s user_id=%s", project_id, user_id)
        st.session_state[f"{prefix}_task_notice"] = ("error", t("managed_file_missing"))
    except Exception:
        logger.exception("Screening run failed for project_id=%s user_id=%s", project_id, user_id)
        st.session_state[f"{prefix}_task_notice"] = ("error", t("screening_run_failed"))
    finally:
        st.session_state[f"{prefix}_pending_screening_task"] = None
        ss.end_task(task_id)
    st.rerun()


def _render_ai_prescreening(project: dict[str, object], user: dict[str, object]) -> None:
    project_id = int(project["id"])
    user_id = int(user["id"])
    prefix = _prefix(project_id)
    _ensure_state(prefix)
    busy = ss.is_busy()
    _show_task_notice(prefix)

    section = ui.switch_view(prefix, t("task_views"), {
        "run": t("work_screening"), "history": t("work_prescreened"),
    }, disabled=busy)
    if section == "history":
        for field in ("batch_size", "rate_limit", "temperature"):
            key = f"{prefix}_{field}"
            st.session_state[key] = st.session_state[key]
        _render_results(prefix, project_id, user_id, disabled=busy)
        return

    api_config = get_active_api_config(user_id)
    file_record = get_active_data_file(project_id, user_id)
    active_prompt = get_active_prompt_version(project_id, user_id)
    df = None
    if file_record:
        try:
            _, df = load_project_dataframe(project_id, user_id, int(file_record["id"]))
        except ManagedFileMissingError:
            logger.exception("Active data source is missing for project_id=%s user_id=%s", project_id, user_id)
            st.error(t("managed_file_missing"))
        except Exception:
            logger.exception("Active data source loading failed for project_id=%s user_id=%s", project_id, user_id)
            st.error(t("data_preview_failed"))

    has_data = df is not None and not df.empty
    configured = bool(api_config and has_data and active_prompt)
    ui.section_title(t("screen_check"), t("preflight_complete" if configured else "screen_unready"))
    checks = (
        ("screen_data", "data_input", "go_import", t("screen_source_count").format(
            name=file_record["filename"], count=len(df)) if has_data else ""),
        ("screen_prompt", "screening_settings", "go_settings",
         f"{active_prompt['name']} · #{active_prompt['id']}" if active_prompt else ""),
        ("screen_model", "profile", "go_api",
         f"{api_config['provider_name']} · {api_config['model_name']}" if api_config else ""),
    )
    with st.container(border=True, key="preflight"):
        for title, module, setup, detail in checks:
            label, status, action = st.columns([1, 2.6, 1.35], vertical_alignment="center")
            label.markdown(f"**{t(title)}**")
            if detail:
                status.text(detail)
            else:
                status.markdown(ui.status_pill(t("screen_missing"), variant="warning"), unsafe_allow_html=True)
            with action:
                ui.go_button(module, t("go_change" if detail else setup), f"setup_{module}", primary=False)

    if active_prompt:
        with st.expander(t("view_current_prompt")):
            st.caption(f"{t('created_at')} · {active_prompt['created_at']}   |   "
                       f"{t('criteria_snapshot')} #{active_prompt.get('criteria_snapshot_id') or '—'}")
            ui.readonly_panel(t("prompt_text"), str(active_prompt.get("prompt_text", "")), height=300)

    completed_existing_runs = (
        get_existing_screening_runs_for_file(project_id, user_id, int(file_record["id"]))
        if file_record
        else []
    )
    if completed_existing_runs:
        st.warning(t("existing_screening_result_hint"))

    with st.expander(t("screen_params")):
        control_cols = st.columns(3)
        control_cols[0].number_input(
            t("batch_size"),
            min_value=1,
            max_value=100,
            step=1,
            key=f"{prefix}_batch_size",
            help=t("batch_size_help"),
            disabled=busy,
        )
        control_cols[1].number_input(
            t("rate_limit_per_min"),
            min_value=1,
            max_value=600,
            step=1,
            key=f"{prefix}_rate_limit",
            help=t("rate_limit_help"),
            disabled=busy,
        )
        control_cols[2].number_input(
            t("temperature"),
            min_value=0.0,
            max_value=1.0,
            step=0.1,
            key=f"{prefix}_temperature",
            help=t("temperature_help"),
            disabled=busy,
        )

    with ui.action_bar():
        consent, start = st.columns([3, 1.15], vertical_alignment="center")
        confirmed = consent.checkbox(
            t("screen_consent"), key=f"{prefix}_confirm_start_screening", disabled=busy or not configured,
        )
        if start.button(t("run_screening"), type="primary", use_container_width=True,
                     disabled=busy or not configured or not confirmed):
            task_id = ss.begin_task("screening", project_id, "screening", t("screening_running"))
            if task_id:
                st.session_state[f"{prefix}_pending_screening_task"] = {
                    "task_id": task_id,
                    "phase": "run",
                }
                st.rerun()

    _run_pending_screening_task(prefix, project_id, user_id, file_record, df, active_prompt)


def render(project: dict[str, object], user: dict[str, object]) -> None:
    from app.modules import human_review
    from app.services.human_review import list_human_review_runs

    project_id = int(project["id"])
    user_id = int(user["id"])
    current = ss.get(ss.CURRENT_MODULE, "screening")
    in_progress_reviews = [
        run for run in list_human_review_runs(project_id, user_id)
        if run["status"] == "in_progress"
    ]
    if current == "screening_tab_human":
        human_review.render_human_review(project_id, user_id)
    elif in_progress_reviews:
        st.info(t("ai_hidden_during_blind_review"))
        ui.go_button("screening_tab_human", t("go_resume"), "resume_blind_review")
    elif current == "screening_tab_adjudication":
        human_review.render_adjudication(project_id, user_id)
    elif current == "screening_tab_final":
        human_review.render_final_results(project_id, user_id)
    else:
        _render_ai_prescreening(project, user)

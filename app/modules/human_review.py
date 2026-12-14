from __future__ import annotations

import logging
from typing import Any

import streamlit as st

from app import ui
from app.services.human_review import (
    HumanReviewError,
    complete_human_review_run,
    create_human_review_run,
    export_title_abstract_results,
    get_adjudications,
    get_ai_human_comparison,
    get_blind_review_records,
    get_conflicts_for_adjudication,
    get_human_review_run,
    get_human_reviews,
    get_title_abstract_final_results,
    list_completed_screening_runs,
    list_human_review_runs,
    save_adjudication,
    save_human_review,
    summarize_ai_human_comparison,
    update_review_position,
)
from app.services.i18n import t
from app.services.screening import get_prompt_version


logger = logging.getLogger(__name__)

HUMAN_DECISIONS = ("include", "maybe", "exclude")


def _normalize_human_decision(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    return normalized if normalized in HUMAN_DECISIONS else None


def _run_label(run: dict[str, Any]) -> str:
    return (
        f"{run.get('source_filename') or t('unknown_source')} | "
        f"{t('screening')} #{run['id']} · {ui.display_time(run.get('created_at', ''))}"
    )


def _review_label(run: dict[str, Any]) -> str:
    return (
        f"{run.get('source_filename') or t('unknown_source')} · "
        f"{t('human_review_batch')} #{run['id']} · {t('run_' + run['status'])}"
    )


def _decision_label(value: str | None) -> str:
    return t(f"decision_{value}") if value in HUMAN_DECISIONS else str(value or "—")


def _confidence_label(value: str | None) -> str:
    return t(f"work_confidence_{value}") if value in ("high", "medium", "low") else str(value or "—")


def _reason_label(code: str | None) -> str:
    labels = {"NA": "work_code_na", "E_SCOPE": "work_code_scope", "M_MULTIPLE": "work_code_multiple"}
    if code in labels:
        label = t(labels[code])
    elif code and code.startswith(("E_D", "M_D")) and code[3:].isdigit():
        key = "work_code_exclude" if code.startswith("E_") else "work_code_maybe"
        label = t(key).format(index=code[3:])
    else:
        return str(code or "—")
    return f"{label} ({code})"


def _record_widget_key(run_id: int, record_key: str, field: str) -> str:
    return f"human_review_{run_id}_{record_key}_{field}"


def _initialize_record_widgets(run_id: int, record: dict[str, Any], saved: dict[str, Any] | None) -> None:
    record_key = str(record["record_key"])
    decision_key = _record_widget_key(run_id, record_key, "decision")
    saved_decision = _normalize_human_decision((saved or {}).get("decision"))
    current_decision = _normalize_human_decision(st.session_state.get(decision_key))
    st.session_state[decision_key] = current_decision or saved_decision

    defaults = {
        "exclusion_reason": (saved or {}).get("exclusion_reason", ""),
        "tags": ", ".join((saved or {}).get("tags", [])),
        "comment": (saved or {}).get("comment", ""),
    }
    for field, value in defaults.items():
        st.session_state.setdefault(_record_widget_key(run_id, record_key, field), value)


def _autosave_record(
    run_id: int,
    project_id: int,
    user_id: int,
    record: dict[str, Any],
    saved: dict[str, Any] | None,
) -> None:
    record_key = str(record["record_key"])
    decision = _normalize_human_decision(
        st.session_state.get(_record_widget_key(run_id, record_key, "decision"))
    )
    exclusion_reason = str(
        st.session_state.get(_record_widget_key(run_id, record_key, "exclusion_reason"), "")
    ).strip()
    tags = [
        item.strip()
        for item in str(st.session_state.get(_record_widget_key(run_id, record_key, "tags"), "")).split(",")
        if item.strip()
    ]
    comment = str(st.session_state.get(_record_widget_key(run_id, record_key, "comment"), "")).strip()
    if not decision or (decision == "exclude" and not exclusion_reason):
        return
    if decision != "exclude":
        exclusion_reason = ""
    previous = saved or {}
    if (
        decision == _normalize_human_decision(previous.get("decision"))
        and exclusion_reason == str(previous.get("exclusion_reason") or "")
        and sorted(set(tags)) == list(previous.get("tags") or [])
        and comment == str(previous.get("comment") or "")
    ):
        return
    save_human_review(
        run_id,
        project_id,
        user_id,
        record_key,
        decision,
        exclusion_reason,
        tags,
        comment,
    )


def _render_citation(record: dict[str, Any]) -> None:
    metadata = "  ·  ".join(str(record[field]) for field in (
        "record_id", "author", "publication_year", "journal", "item_type"
    ) if record.get(field))
    ui.section_title(str(record.get("title") or t("untitled_record")))
    if metadata:
        st.caption(metadata)


def _render_source(record: dict[str, Any]) -> None:
    _render_citation(record)
    ui.readonly_panel(t("abstract"), str(record.get("abstract") or t("abstract_missing")), height=255)


def _focus_exclusion(decision_key: str, reason_key: str) -> None:
    if st.session_state.get(decision_key) == "exclude":
        ui.focus_field(reason_key)


def _render_blind_record(
    run: dict[str, Any],
    project_id: int,
    user_id: int,
    records: list[dict[str, Any]],
    reviews: dict[str, dict[str, Any]],
    source_run: dict[str, Any],
) -> None:
    run_id = int(run["id"])
    prefix = f"human_review_{run_id}"
    position_key = f"{prefix}_position"
    with st.container(key="reading_progress"):
        progress, options = st.columns([7, 5], vertical_alignment="center")
        filters, keys = options.columns(2)
    shortcuts = keys.checkbox(t("keys_enable"), key=f"{prefix}_shortcuts", help=t("keys_help"))
    only_pending = filters.checkbox(t("show_unreviewed_only"), key=f"{prefix}_unreviewed")
    pending = [i for i, row in enumerate(records) if str(row["record_key"]) not in reviews]
    position = int(st.session_state.get(position_key, run.get("current_position") or 0))
    # Keep a just-saved record in place until the reader explicitly navigates.
    if only_pending and not st.session_state.get(f"{prefix}_filter_active") and pending:
        position = position if position in pending else pending[0]
    st.session_state[f"{prefix}_filter_active"] = only_pending
    if not records:
        st.info(t("no_data"))
        return
    position = position if 0 <= position < len(records) else 0
    st.session_state[position_key] = position
    record = records[position]
    record_key = str(record["record_key"])
    ui.reading_context("blind", run_id, position, shortcuts=shortcuts)
    saved = reviews.get(record_key)
    _initialize_record_widgets(run_id, record, saved)
    decision_key = _record_widget_key(run_id, record_key, "decision")
    reason_key = _record_widget_key(run_id, record_key, "exclusion_reason")
    tags_key = _record_widget_key(run_id, record_key, "tags")
    comment_key = _record_widget_key(run_id, record_key, "comment")

    with st.container(key="review_desk"):
        reading, choice = st.columns([7, 5])
        with reading:
            _render_source(record)
            with st.expander(t("review_guideline")):
                prompt_id = source_run.get("prompt_version_id")
                prompt = get_prompt_version(project_id, user_id, int(prompt_id)) if prompt_id else None
                if prompt:
                    ui.readonly_panel(f"{prompt['name']} · #{prompt_id}", str(prompt["prompt_text"]))
                else:
                    st.caption(t("no_original_prompt"))
        with choice:
            ui.section_title(t("human_decision"), t("review_blind_short"))
            decision = st.radio(
                t("human_decision"), list(HUMAN_DECISIONS), index=None,
                format_func=lambda value: t(f"decision_{value}"), horizontal=True, key=decision_key, label_visibility="collapsed",
                on_change=_focus_exclusion, args=(decision_key, reason_key),
            )
            if decision == "exclude":
                st.text_input(t("exclusion_reason"), key=reason_key, help=t("exclusion_reason_required"))
            with st.expander(t("review_notes"), expanded=bool(st.session_state[tags_key] or st.session_state[comment_key])):
                st.text_input(t("review_tags"), key=tags_key, placeholder=t("review_tags_placeholder"))
                st.text_area(t("review_comment"), key=comment_key, height=88)
            valid = True
            status = t("review_idle")
            if shortcuts:
                st.caption(t("keys_help"))
            if decision == "exclude" and not st.session_state.get(reason_key, "").strip():
                valid = False
                status = t("review_incomplete")
                st.caption(t("reason_pending"))
            elif not decision:
                valid = not (st.session_state[tags_key].strip() or st.session_state[comment_key].strip())
                st.caption(t("review_progress_hint" if valid else "comments_pending"))
            else:
                try:
                    _autosave_record(run_id, project_id, user_id, record, saved)
                    status = t("review_saved_status").format(decision=t(f"decision_{decision}"))
                except HumanReviewError as exc:
                    valid = False
                    logger.warning("Human review autosave rejected: %s", exc)
                    st.warning(str(exc))
                except Exception:
                    valid = False
                    logger.exception("Human review autosave failed for run_id=%s", run_id)
                    st.error(t("human_review_save_failed"))

            if valid and decision and position in pending:
                pending.remove(position)
            total = len(records)
            reviewed = total - len(pending)
            progress.progress(reviewed / total, text=t("human_review_progress").format(
                reviewed=reviewed, total=total, position=position + 1
            ))

    available = sorted(set(pending + [position])) if only_pending else list(range(total))
    idx = available.index(position)
    refreshed = get_human_review_run(run_id, project_id, user_id)
    completed = valid and int(refreshed["reviewed_records"]) == int(refreshed["total_records"])
    wrap = bool(pending and idx + 1 == len(available) and pending[0] < position)
    with ui.action_bar():
        info, navigation = st.columns([7, 5], vertical_alignment="center")
        status_area, submit = info.columns([1.45, 1], vertical_alignment="center")
        previous, following = navigation.columns(2)
        with status_area:
            ui.inline_status(status, "success" if valid and decision else "neutral" if valid else "warning")
            if not decision or (decision == "exclude" and not st.session_state[reason_key].strip()):
                if st.button(
                    t("locate_reason" if decision else "locate_review"), key="locate_review",
                    icon=":material/edit_note:", use_container_width=True,
                ):
                    ui.focus_field(reason_key if decision else decision_key)
        target = None
        if previous.button(t("previous_record"), key="review_previous", help="K" if shortcuts else None,
                           disabled=not valid or idx == 0, use_container_width=True):
            target = available[idx - 1]
        if following.button(
            t("review_unresolved" if wrap else "next_record"), key="review_next",
            type="secondary" if completed else "primary", help="J" if shortcuts else None,
            disabled=not valid or (not wrap and idx + 1 >= len(available)), use_container_width=True,
        ):
            target = pending[0] if wrap else available[idx + 1]
        if completed and submit.button(
            t("review_submit_short"), type="primary", key="review_submit",
            help=t("review_submit_hint"), use_container_width=True,
        ):
            _confirm_review(run_id, project_id, user_id, total)
        if target is not None:
            update_review_position(run_id, project_id, user_id, target)
            st.session_state[position_key] = target
            st.rerun()


def _go_final(project_id: int, run_id: int) -> None:
    ui.go_button("screening_tab_final", t("go_final"), "review_final",
                 context={f"final_review_run_{project_id}": run_id})


def _go_resolve(project_id: int, run_id: int) -> None:
    ui.go_button("screening_tab_adjudication", t("go_resolve"), "review_resolve",
                 context={f"adjudication_review_run_{project_id}": run_id})


def _render_ai_human_comparison(run_id: int, project_id: int, user_id: int) -> None:
    rows = get_ai_human_comparison(run_id, project_id, user_id)
    summary = summarize_ai_human_comparison(rows)
    metric_columns = st.columns(4)
    for column, status in zip(
        metric_columns,
        ("agreement", "hard_conflict", "soft_conflict", "pending"),
        strict=True,
    ):
        column.metric(t(f"comparison_{status}"), summary[status])
    display_rows = [
        {
            t("record_id"): row["record_id"],
            t("title"): row["title"],
            t("ai_decision"): _decision_label(row["ai_decision"]),
            t("human_decision"): _decision_label(row["human_decision"]),
            t("comparison_status"): t(f"comparison_{row['comparison_status']}"),
            t("ai_confidence"): _confidence_label(row["ai_confidence"]),
            t("ai_reason"): _reason_label(row["ai_reason_code"]),
            t("human_exclusion_reason"): row["human_exclusion_reason"],
        }
        for row in rows
    ]
    st.dataframe(display_rows, use_container_width=True, hide_index=True, height=min(360, 38 + 35 * len(rows)))
    selected_keys = [
        row["record_key"]
        for row in rows
        if row["comparison_status"] in {"hard_conflict", "soft_conflict"}
    ]
    with ui.action_bar():
        status, next_step = st.columns([2.5, 1.3], vertical_alignment="center")
    if selected_keys:
        resolved = get_adjudications(run_id, project_id, user_id)
        if any(str(key) not in resolved for key in selected_keys):
            status.caption(t("comparison_guide"))
            with next_step:
                _go_resolve(project_id, run_id)
            return
        status.caption(t("resolved_all"))
    else:
        status.caption(t("comparison_no_conflicts"))
    with next_step:
        _go_final(project_id, run_id)


def _confirm_review(run_id: int, project_id: int, user_id: int, count: int) -> None:
    @st.dialog(t("complete_human_review"))
    def dialog() -> None:
        st.write(t("confirm_lock_help").format(count=count))
        cancel, confirm = st.columns(2)
        if cancel.button(t("cancel"), use_container_width=True):
            st.rerun()
        if confirm.button(t("confirm_lock"), type="primary", use_container_width=True):
            try:
                complete_human_review_run(run_id, project_id, user_id)
                st.rerun()
            except HumanReviewError as exc:
                st.warning(str(exc))
            except Exception:
                logger.exception("Completing human review batch failed")
                st.error(t("human_review_complete_failed"))

    dialog()


def _create_review(project_id: int, user_id: int, run_map: dict[int, dict]) -> None:
    st.caption(t("human_review_blind_notice"))
    source_run_id = st.selectbox(
        t("choose_ai_run"), list(run_map),
        format_func=lambda item_id: _run_label(run_map[item_id]),
        key=f"human_review_source_run_{project_id}",
    )
    source = run_map[source_run_id]
    st.caption(t("batch_records").format(
        name=source["source_filename"], count=source["result_count"],
        version=f"#{source['prompt_version_id']}" if source.get("prompt_version_id") else "—",
    ))
    if st.button(t("create_human_review_batch"), key=f"create_human_review_{project_id}",
                 type="primary", use_container_width=True):
        try:
            created_id = create_human_review_run(project_id, user_id, int(source_run_id))
            st.session_state.pop(f"start_review_{project_id}", None)
            st.session_state[f"selected_human_review_{project_id}"] = created_id
            st.rerun()
        except HumanReviewError as exc:
            st.warning(str(exc))
        except Exception:
            logger.exception("Creating human review batch failed")
            st.error(t("human_review_create_failed"))


def render_human_review(project_id: int, user_id: int) -> None:
    completed_runs = list_completed_screening_runs(project_id, user_id)
    if not completed_runs:
        ui.empty_state(t("no_completed_ai_run"), t("no_completed_ai_run_hint"))
        ui.go_button("screening", t("ready_screen"), "review_screen")
        return
    sources = {int(run["id"]): run for run in completed_runs}
    runs = list_human_review_runs(project_id, user_id)
    start_key = f"start_review_{project_id}"
    if not runs or st.session_state.get(start_key):
        st.caption(t("guide_review_start"))
        _create_review(project_id, user_id, sources)
        if runs and st.button(t("review_step_back")):
            st.session_state.pop(start_key, None)
            st.rerun()
        return
    active = [run for run in runs if run["status"] == "in_progress"]
    with st.container(key="batch_strip"):
        selection, new_batch = st.columns([7, 5], vertical_alignment="bottom")
    if new_batch.button(t("review_new_short"), help=t("blind_new"), use_container_width=True):
        st.session_state[start_key] = True
        st.rerun()
    run_map = {int(run["id"]): run for run in (active or runs)}
    selected_key = f"selected_human_review_{project_id}"
    default_id = int(st.session_state.get(selected_key) or next(iter(run_map)))
    if default_id not in run_map:
        default_id = next(iter(run_map))
    selected_id = selection.selectbox(
        t("human_review_batches"),
        list(run_map),
        index=list(run_map).index(default_id),
        format_func=lambda item_id: _review_label(run_map[item_id]),
        key=selected_key, label_visibility="collapsed",
    )
    run = get_human_review_run(int(selected_id), project_id, user_id)
    if run["status"] == "completed":
        st.success(t("human_review_completed_locked"))
        _render_ai_human_comparison(int(selected_id), project_id, user_id)
        return
    records = get_blind_review_records(int(selected_id), project_id, user_id)
    reviews = get_human_reviews(int(selected_id), project_id, user_id)
    _render_blind_record(run, project_id, user_id, records, reviews, sources[int(run["screening_run_id"])])


def render_comparison(project_id: int, user_id: int) -> None:
    ui.empty_state(t("comparison_not_available"), t("comparison_not_available_hint"))


def render_adjudication(project_id: int, user_id: int) -> None:
    runs = [run for run in list_human_review_runs(project_id, user_id) if run["status"] == "completed"]
    if not runs:
        ui.empty_state(t("no_completed_human_review"), t("no_completed_human_review_hint"))
        ui.go_button("screening_tab_human", t("go_blind"), "go_review_first")
        return
    run_map = {int(run["id"]): run for run in runs}
    with st.container(key="conflict_controls"):
        batches, queues = st.columns([7, 5], vertical_alignment="bottom")
    selected_id = batches.selectbox(
        t("select_human_review_for_adjudication"),
        list(run_map),
        format_func=lambda item_id: _review_label(run_map[item_id]),
        key=f"adjudication_review_run_{project_id}",
    )
    conflicts = get_conflicts_for_adjudication(int(selected_id), project_id, user_id)
    adjudications = get_adjudications(int(selected_id), project_id, user_id)
    if not conflicts:
        st.success(t("comparison_no_conflicts"))
        _go_final(project_id, selected_id)
        return
    unresolved = [row for row in conflicts if str(row["record_key"]) not in adjudications]
    progress = t("adjudication_progress").format(
        completed=len(adjudications), total=len(conflicts), remaining=len(unresolved)
    )
    if not unresolved:
        st.success(t("resolved_all"))
        _go_final(project_id, selected_id)
    scopes = ["conflict_all", "comparison_hard_conflict", "comparison_soft_conflict"]
    if unresolved:
        scopes.insert(0, "conflict_pending")
    scope = queues.selectbox(
        t("conflict_queue"), scopes, format_func=t,
        key=f"conflict_scope_{selected_id}", help=t("comparison_guide"),
    )
    visible = unresolved if scope == "conflict_pending" else conflicts
    if scope in ("comparison_hard_conflict", "comparison_soft_conflict"):
        visible = [row for row in visible if f"comparison_{row['comparison_status']}" == scope]
    if not visible:
        st.caption(t("no_match"))
        return
    conflict_map = {str(row["record_key"]): row for row in visible}
    with st.container(key="conflict_record"):
        selection, counter = st.columns([7, 5], vertical_alignment="center")
        counter.progress(len(adjudications) / len(conflicts), text=progress)
    selected_record_key = selection.selectbox(
        t("select_conflict_record"), list(conflict_map), label_visibility="collapsed",
        format_func=lambda key: "{} | {} | {}".format(
            conflict_map[key]["record_id"],
            conflict_map[key]["title"],
            t("comparison_" + conflict_map[key]["comparison_status"]),
        ),
        key=f"adjudication_record_{selected_id}_{scope}_{len(unresolved)}",
    )
    record = conflict_map[str(selected_record_key)]
    ui.reading_context("resolve", selected_id, selected_record_key)
    source = next((item for item in get_blind_review_records(int(selected_id), project_id, user_id)
                   if item["record_key"] == selected_record_key), record)
    existing = adjudications.get(str(selected_record_key))
    with st.container(key="adjudication_desk"):
        reading, choice = st.columns([7, 5])
        with reading:
            _render_source(source)
            with st.container(key="decision_comparison"):
                ai, human = st.columns(2)
                with ai:
                    st.markdown(f"**{t('ai_decision')} · {_decision_label(record['ai_decision'])}**")
                    st.caption(f"{t('ai_confidence')} · {_confidence_label(record['ai_confidence'])}  |  "
                               f"{t('ai_reason')} · {_reason_label(record['ai_reason_code'])}")
                    st.text(str(record["ai_rationale"] or "—"))
                with human:
                    st.markdown(f"**{t('human_decision')} · {_decision_label(record['human_decision'])}**")
                    if record.get("human_exclusion_reason"):
                        st.caption(f"{t('exclusion_reason')} · {record['human_exclusion_reason']}")
                    st.text(str(record.get("human_comment") or t("no_comment")))
        with choice:
            if existing:
                ui.section_title(t("adjudication_decision"), _decision_label(existing["decision"]))
                st.success(t("adjudication_locked"))
                if existing.get("exclusion_reason"):
                    st.caption(f"{t('exclusion_reason')} · {existing['exclusion_reason']}")
                ui.readonly_panel(t("adjudication_rationale"), str(existing["rationale"]), height=170)
                return
            prefix = f"adjudication_{selected_id}_{selected_record_key}"
            ui.section_title(t("adjudication_decision"))
            decision = st.radio(
                t("adjudication_decision"), list(HUMAN_DECISIONS), format_func=_decision_label,
                horizontal=True, index=None, key=f"{prefix}_decision", label_visibility="collapsed",
                on_change=_focus_exclusion, args=(f"{prefix}_decision", f"{prefix}_reason"),
            )
            reason = st.text_input(t("exclusion_reason"), key=f"{prefix}_reason") if decision == "exclude" else ""
            rationale = st.text_area(
                t("adjudication_rationale"), height=112, placeholder=t("rationale_help"),
                key=f"{prefix}_rationale",
            )
            st.caption(t("lock_notice_short"))
    disabled = not decision or not rationale.strip() or (decision == "exclude" and not reason.strip())
    with ui.action_bar():
        info, action = st.columns([7, 5], vertical_alignment="center")
        if not decision:
            if info.button(t("locate_choice"), key="locate_adjudication", icon=":material/edit_note:"):
                ui.focus_field(f"{prefix}_decision")
        elif decision == "exclude" and not reason.strip():
            if info.button(t("locate_reason"), key="locate_reason", icon=":material/edit_note:"):
                ui.focus_field(f"{prefix}_reason")
        else:
            if not rationale.strip():
                if info.button(t("rationale_needed"), key="locate_rationale", icon=":material/edit_note:"):
                    ui.focus_field(f"{prefix}_rationale")
            else:
                info.caption(t("adjudication_ready"))
        if action.button(
            t("save_adjudication"), type="primary", use_container_width=True, disabled=disabled,
            key=f"save_adjudication_{selected_id}_{selected_record_key}",
        ):
            try:
                save_adjudication(
                    int(selected_id), project_id, user_id, str(selected_record_key), decision, rationale, reason
                )
                st.session_state.pop(f"final_export_paths_{selected_id}", None)
                st.toast(t("adjudication_saved"))
                st.rerun()
            except HumanReviewError as exc:
                st.warning(str(exc))
            except Exception:
                logger.exception("Saving adjudication failed")
                st.error(t("adjudication_save_failed"))


def _render_evidence(row: dict[str, Any]) -> None:
    for field, evidence, reason in (
        ("ai_decision", "ai_rationale", "ai_reason_code"),
        ("human_decision", "human_comment", "human_exclusion_reason"),
        ("adjudication_decision", "adjudication_rationale", "adjudication_exclusion_reason"),
    ):
        decision = row[field]
        if not decision:
            continue
        st.markdown(f"**{t(field)} · {t('decision_' + decision)}**")
        if row[reason]:
            st.caption(_reason_label(row[reason]) if reason == "ai_reason_code" else str(row[reason]))
        st.text(str(row[evidence] or t("no_comment")))


def _render_exports(button, selected_id: int, project_id: int, user_id: int, pending: bool) -> None:
    export_key = f"final_export_paths_{selected_id}"
    if button.button(
        t("partial_export" if pending else "generate_final_exports"), use_container_width=True,
        type="secondary" if pending else "primary", key=f"generate_final_{selected_id}",
    ):
        try:
            paths = export_title_abstract_results(int(selected_id), project_id, user_id)
            st.session_state[export_key] = {key: str(path) for key, path in paths.items()}
            st.success(t("interim_ready" if pending else "final_exports_ready"))
        except Exception:
            logger.exception("Exporting final title-abstract results failed")
            st.error(t("final_export_failed"))
    export_paths = st.session_state.get(export_key, {})
    if export_paths:
        download_columns = ui.grid_row("export_files", 6)
        for column, kind, label_key in (
            (download_columns[0], "final", "partial_download" if pending else "download_final_results"),
            (download_columns[1], "audit", "download_audit_log"),
        ):
            path = export_paths.get(kind)
            if path:
                try:
                    with open(path, "rb") as handle:
                        column.download_button(
                            t(label_key),
                            data=handle.read(),
                            file_name=("interim-" if pending else "") + path.rsplit("/", 1)[-1].rsplit("\\", 1)[-1],
                            mime="text/csv",
                            use_container_width=True,
                            key=f"download_{kind}_{selected_id}",
                        )
                except OSError:
                    column.warning(t("managed_file_missing"))


def render_final_results(project_id: int, user_id: int) -> None:
    runs = [run for run in list_human_review_runs(project_id, user_id) if run["status"] == "completed"]
    if not runs:
        ui.empty_state(t("no_completed_human_review"), t("no_completed_human_review_hint"))
        ui.go_button("screening_tab_human", t("go_blind"), "go_review_first")
        return
    run_map = {int(run["id"]): run for run in runs}
    batch, export_button = ui.grid_row("result_batch", 8, align="bottom")
    selected_id = batch.selectbox(
        t("select_human_review_for_final"),
        list(run_map),
        format_func=lambda item_id: _review_label(run_map[item_id]),
        key=f"final_review_run_{project_id}",
    )
    rows = get_title_abstract_final_results(int(selected_id), project_id, user_id)
    source = t("audit_source").format(screening=run_map[selected_id]["screening_run_id"], review=selected_id)
    counts = {"include": 0, "maybe": 0, "exclude": 0, "pending": 0}
    for row in rows:
        decision = str(row.get("final_decision") or "pending")
        counts[decision if decision in counts else "pending"] += 1
    pending = [row for row in rows if not row.get("final_decision")]
    st.caption(f"{source}　 · 　{t('final_download_scope')}")
    _render_exports(export_button, int(selected_id), project_id, user_id, bool(pending))
    with st.container(key="result_counts"):
        for column, (decision, value) in zip(st.columns(4), counts.items()):
            column.markdown(f"{t('final_' + decision)} **{value}**")
    if pending:
        st.warning(t("final_pending_hint").format(count=len(pending)))
        _go_resolve(project_id, selected_id)
    search, filters = ui.grid_row("result_search", 8, align="bottom")
    query = search.text_input(t("final_search"), key=f"final_search_{selected_id}").strip().casefold()
    scope = filters.selectbox(
        t("final_scope"), ["all", *counts], key=f"final_scope_{selected_id}",
        format_func=lambda value: t("final_scope_all" if value == "all" else f"final_{value}"),
    )
    filtered = [
        row for row in rows if (scope == "all" or (row["final_decision"] or "pending") == scope)
        and (not query or any(query in str(row[field]).casefold() for field in ("record_id", "title", "abstract")))
    ]
    display_rows = [
        {
            t("record_id"): row["record_id"],
            t("title"): row["title"],
            t("final_decision"): t("decision_" + row["final_decision"]) if row["final_decision"] else t("final_pending"),
            t("resolution_status"): t("resolution_" + row["resolution_status"]),
            t("final_exclusion_reason"): row["final_exclusion_reason"],
        }
        for row in filtered
    ]
    if display_rows:
        def summary(index: int) -> tuple[str, str, str]:
            row = display_rows[index]
            return str(row[t("record_id")]), str(row[t("title")] or ""), row[t("final_decision")]

        def detail(index: int) -> None:
            row = filtered[index]
            _render_citation(row)
            evidence, abstract = st.tabs([t("work_read_evidence"), t("abstract")])
            with evidence:
                _render_evidence(row)
            with abstract:
                st.text(str(row.get("abstract") or t("abstract_missing")))

        def full_table(key, on_select) -> None:
            st.dataframe(
                display_rows, use_container_width=True, hide_index=True, height=min(480, 38 + 35 * len(display_rows)),
                key=key, on_select=on_select, selection_mode="single-row",
                column_config={
                    t("title"): st.column_config.TextColumn(width=230),
                    t("record_id"): st.column_config.TextColumn(width=80),
                    t("final_decision"): st.column_config.TextColumn(width=90),
                },
            )

        ui.record_browser(
            "results", selected_id, (query, scope), len(filtered),
            t("row_history").format(visible=len(filtered), total=len(rows)), summary, detail, full_table,
        )
    else:
        st.caption(t("no_match"))

from __future__ import annotations

import logging
from typing import Any

import streamlit as st

from app import ui
from app.services.human_review import (
    HumanReviewError,
    HumanReviewLockedError,
    complete_human_review_run,
    create_human_review_run,
    export_title_abstract_results,
    get_adjudications,
    get_ai_human_comparison,
    get_blind_review_records,
    get_human_review_run,
    get_human_reviews,
    get_conflicts_for_adjudication,
    get_title_abstract_final_results,
    list_completed_screening_runs,
    list_human_review_runs,
    save_adjudication,
    save_human_review,
    summarize_ai_human_comparison,
    update_review_position,
)
from app.services.i18n import t


logger = logging.getLogger(__name__)


def _run_label(run: dict[str, Any]) -> str:
    return (
        f"{run.get('source_filename') or t('unknown_source')} | "
        f"AI run #{run['id']} | {run.get('created_at', '')}"
    )


def _review_label(run: dict[str, Any]) -> str:
    return (
        f"{run.get('source_filename') or t('unknown_source')} | "
        f"{t('human_review_batch')} #{run['id']} | {run['status']} | "
        f"{run['reviewed_records']}/{run['total_records']}"
    )


def _record_widget_key(run_id: int, record_key: str, field: str) -> str:
    return f"human_review_{run_id}_{record_key}_{field}"


def _initialize_record_widgets(run_id: int, record: dict[str, Any], saved: dict[str, Any] | None) -> None:
    record_key = str(record["record_key"])
    defaults = {
        "decision": (saved or {}).get("decision", ""),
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
    decision = str(st.session_state.get(_record_widget_key(run_id, record_key, "decision"), "")).lower()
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
    previous = saved or {}
    if (
        decision == previous.get("decision")
        and exclusion_reason == str(previous.get("exclusion_reason") or "")
        and tags == list(previous.get("tags") or [])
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
    st.toast(t("human_review_saved"))


def _render_blind_record(
    run: dict[str, Any],
    project_id: int,
    user_id: int,
    records: list[dict[str, Any]],
    reviews: dict[str, dict[str, Any]],
) -> None:
    run_id = int(run["id"])
    unreviewed_only = st.checkbox(t("show_unreviewed_only"), key=f"human_review_{run_id}_unreviewed")
    available = [
        index for index, record in enumerate(records)
        if not unreviewed_only or str(record["record_key"]) not in reviews
    ]
    if not available:
        st.success(t("all_records_reviewed"))
        return
    requested_position = int(run.get("current_position") or 0)
    position = requested_position if requested_position in available else available[0]
    position_key = f"human_review_{run_id}_position"
    if position_key not in st.session_state or int(st.session_state[position_key]) not in available:
        st.session_state[position_key] = position
    position = int(st.session_state[position_key])
    record = records[position]
    saved = reviews.get(str(record["record_key"]))
    _initialize_record_widgets(run_id, record, saved)

    st.progress(int(run["reviewed_records"]) / max(1, int(run["total_records"])))
    st.caption(
        t("human_review_progress").format(
            reviewed=run["reviewed_records"], total=run["total_records"], position=position + 1
        )
    )
    ui.section_title(str(record.get("title") or t("untitled_record")))
    metadata = " | ".join(
        item for item in (
            str(record.get("record_id") or ""),
            str(record.get("author") or ""),
            str(record.get("publication_year") or ""),
            str(record.get("journal") or ""),
            str(record.get("item_type") or ""),
        ) if item
    )
    if metadata:
        st.caption(metadata)
    ui.ai_result_panel(t("abstract"), str(record.get("abstract") or t("abstract_missing")), height=260)

    decision_key = _record_widget_key(run_id, str(record["record_key"]), "decision")
    st.radio(
        t("human_decision"),
        ["include", "maybe", "exclude"],
        format_func=lambda value: t(f"decision_{value}"),
        horizontal=True,
        index=None,
        key=decision_key,
    )
    exclusion_reason_key = _record_widget_key(run_id, str(record["record_key"]), "exclusion_reason")
    st.text_input(
        t("exclusion_reason"),
        key=exclusion_reason_key,
        disabled=st.session_state.get(decision_key) != "exclude",
        help=t("exclusion_reason_required"),
    )
    st.text_input(
        t("review_tags"),
        key=_record_widget_key(run_id, str(record["record_key"]), "tags"),
        placeholder=t("review_tags_placeholder"),
    )
    st.text_area(
        t("review_comment"),
        key=_record_widget_key(run_id, str(record["record_key"]), "comment"),
        height=100,
    )
    if st.session_state.get(decision_key) == "exclude" and not st.session_state.get(exclusion_reason_key, "").strip():
        st.warning(t("exclusion_reason_required"))
    try:
        _autosave_record(run_id, project_id, user_id, record, saved)
    except HumanReviewError as exc:
        logger.warning("Human review autosave rejected: %s", exc)
        st.warning(str(exc))
    except Exception:
        logger.exception("Human review autosave failed for run_id=%s", run_id)
        st.error(t("human_review_save_failed"))

    current_available_index = available.index(position)
    previous_col, next_col = st.columns(2)
    if previous_col.button(
        t("previous_record"),
        use_container_width=True,
        disabled=current_available_index == 0,
        key=f"human_review_{run_id}_previous",
    ):
        next_position = available[current_available_index - 1]
        update_review_position(run_id, project_id, user_id, next_position)
        st.session_state[position_key] = next_position
        st.rerun()
    if next_col.button(
        t("next_record"),
        use_container_width=True,
        disabled=current_available_index >= len(available) - 1,
        key=f"human_review_{run_id}_next",
    ):
        next_position = available[current_available_index + 1]
        update_review_position(run_id, project_id, user_id, next_position)
        st.session_state[position_key] = next_position
        st.rerun()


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
            t("ai_decision"): row["ai_decision"],
            t("human_decision"): row["human_decision"],
            t("comparison_status"): t(f"comparison_{row['comparison_status']}"),
            t("ai_confidence"): row["ai_confidence"],
            t("ai_reason"): row["ai_reason_code"],
            t("human_exclusion_reason"): row["human_exclusion_reason"],
        }
        for row in rows
    ]
    st.dataframe(display_rows, use_container_width=True, hide_index=True, height=360)
    selected_keys = [
        row["record_key"]
        for row in rows
        if row["comparison_status"] in {"hard_conflict", "soft_conflict"}
    ]
    if selected_keys:
        st.caption(t("comparison_conflict_hint").format(count=len(selected_keys)))
    else:
        st.success(t("comparison_no_conflicts"))

def render_human_review(project_id: int, user_id: int) -> None:
    st.info(t("human_review_blind_notice"))
    completed_runs = list_completed_screening_runs(project_id, user_id)
    if not completed_runs:
        ui.empty_state(t("no_completed_ai_run"), t("no_completed_ai_run_hint"))
        return
    run_map = {int(run["id"]): run for run in completed_runs}
    source_run_id = st.selectbox(
        t("select_ai_run_for_review"),
        list(run_map),
        format_func=lambda item_id: _run_label(run_map[item_id]),
        key=f"human_review_source_run_{project_id}",
    )
    if st.button(t("create_human_review_batch"), key=f"create_human_review_{project_id}"):
        try:
            created_id = create_human_review_run(project_id, user_id, int(source_run_id))
            st.session_state[f"selected_human_review_{project_id}"] = created_id
            st.success(t("human_review_batch_created"))
            st.rerun()
        except HumanReviewError as exc:
            st.warning(str(exc))
        except Exception:
            logger.exception("Creating human review batch failed")
            st.error(t("human_review_create_failed"))

    runs = list_human_review_runs(project_id, user_id)
    if not runs:
        return
    run_map = {int(run["id"]): run for run in runs}
    selected_key = f"selected_human_review_{project_id}"
    default_id = int(st.session_state.get(selected_key) or next(iter(run_map)))
    if default_id not in run_map:
        default_id = next(iter(run_map))
    selected_id = st.selectbox(
        t("human_review_batches"),
        list(run_map),
        index=list(run_map).index(default_id),
        format_func=lambda item_id: _review_label(run_map[item_id]),
        key=selected_key,
    )
    run = get_human_review_run(int(selected_id), project_id, user_id)
    records = get_blind_review_records(int(selected_id), project_id, user_id)
    reviews = get_human_reviews(int(selected_id), project_id, user_id)
    if run["status"] == "completed":
        st.success(t("human_review_completed_locked"))
        st.caption(t("human_review_completed_compare_hint"))
        _render_ai_human_comparison(int(selected_id), project_id, user_id)
        return
    _render_blind_record(run, project_id, user_id, records, reviews)
    refreshed = get_human_review_run(int(selected_id), project_id, user_id)
    if int(refreshed["reviewed_records"]) == int(refreshed["total_records"]):
        if st.button(t("complete_human_review"), type="primary", use_container_width=True):
            try:
                complete_human_review_run(int(selected_id), project_id, user_id)
                st.success(t("human_review_completed_locked"))
                st.rerun()
            except HumanReviewError as exc:
                st.warning(str(exc))
            except Exception:
                logger.exception("Completing human review batch failed")
                st.error(t("human_review_complete_failed"))


def render_comparison(project_id: int, user_id: int) -> None:
    ui.empty_state(t("comparison_not_available"), t("comparison_not_available_hint"))


def render_adjudication(project_id: int, user_id: int) -> None:
    runs = [run for run in list_human_review_runs(project_id, user_id) if run["status"] == "completed"]
    if not runs:
        ui.empty_state(t("no_completed_human_review"), t("no_completed_human_review_hint"))
        return
    run_map = {int(run["id"]): run for run in runs}
    selected_id = st.selectbox(
        t("select_human_review_for_adjudication"),
        list(run_map),
        format_func=lambda item_id: _review_label(run_map[item_id]),
        key=f"adjudication_review_run_{project_id}",
    )
    conflicts = get_conflicts_for_adjudication(int(selected_id), project_id, user_id)
    adjudications = get_adjudications(int(selected_id), project_id, user_id)
    if not conflicts:
        st.success(t("comparison_no_conflicts"))
        return
    unresolved = [row for row in conflicts if str(row["record_key"]) not in adjudications]
    st.caption(
        t("adjudication_progress").format(
            completed=len(adjudications), total=len(conflicts), remaining=len(unresolved)
        )
    )
    conflict_map = {str(row["record_key"]): row for row in conflicts}
    selected_record_key = st.selectbox(
        t("select_conflict_record"),
        list(conflict_map),
        format_func=lambda key: "{} | {} | {}".format(
            conflict_map[key]["record_id"],
            conflict_map[key]["title"],
            t("comparison_" + conflict_map[key]["comparison_status"]),
        ),
        key=f"adjudication_record_{selected_id}",
    )
    record = conflict_map[str(selected_record_key)]
    ui.section_title(str(record["title"]))
    comparison_columns = st.columns(2)
    with comparison_columns[0]:
        st.markdown(f"**{t('ai_decision')}:** {record['ai_decision']}")
        st.caption(f"{t('ai_confidence')}: {record['ai_confidence']} | {t('ai_reason')}: {record['ai_reason_code']}")
        ui.ai_result_panel(t("ai_rationale"), str(record["ai_rationale"]), height=180)
    with comparison_columns[1]:
        st.markdown(f"**{t('human_decision')}:** {record['human_decision']}")
        if record.get("human_exclusion_reason"):
            st.caption(f"{t('human_exclusion_reason')}: {record['human_exclusion_reason']}")
        ui.ai_result_panel(t("review_comment"), str(record.get("human_comment") or t("no_comment")), height=180)

    existing = adjudications.get(str(selected_record_key))
    if existing:
        st.success(t("adjudication_locked"))
        st.markdown(f"**{t('adjudication_decision')}:** {existing['decision']}")
        if existing.get("exclusion_reason"):
            st.caption(f"{t('exclusion_reason')}: {existing['exclusion_reason']}")
        ui.ai_result_panel(t("adjudication_rationale"), str(existing["rationale"]), height=180)
        return

    decision_key = f"adjudication_{selected_id}_{selected_record_key}_decision"
    decision = st.radio(
        t("adjudication_decision"),
        ["include", "maybe", "exclude"],
        format_func=lambda value: t(f"decision_{value}"),
        horizontal=True,
        index=None,
        key=decision_key,
    )
    reason = st.text_input(
        t("exclusion_reason"),
        disabled=decision != "exclude",
        key=f"adjudication_{selected_id}_{selected_record_key}_reason",
    )
    rationale = st.text_area(
        t("adjudication_rationale"),
        height=120,
        key=f"adjudication_{selected_id}_{selected_record_key}_rationale",
    )
    disabled = not decision or not rationale.strip() or (decision == "exclude" and not reason.strip())
    if st.button(
        t("save_adjudication"),
        type="primary",
        use_container_width=True,
        disabled=disabled,
        key=f"save_adjudication_{selected_id}_{selected_record_key}",
    ):
        try:
            save_adjudication(
                int(selected_id), project_id, user_id, str(selected_record_key), decision, rationale, reason
            )
            st.success(t("adjudication_saved"))
            st.rerun()
        except HumanReviewError as exc:
            st.warning(str(exc))
        except Exception:
            logger.exception("Saving adjudication failed")
            st.error(t("adjudication_save_failed"))


def render_final_results(project_id: int, user_id: int) -> None:
    runs = [run for run in list_human_review_runs(project_id, user_id) if run["status"] == "completed"]
    if not runs:
        ui.empty_state(t("no_completed_human_review"), t("no_completed_human_review_hint"))
        return
    run_map = {int(run["id"]): run for run in runs}
    selected_id = st.selectbox(
        t("select_human_review_for_final"),
        list(run_map),
        format_func=lambda item_id: _review_label(run_map[item_id]),
        key=f"final_review_run_{project_id}",
    )
    rows = get_title_abstract_final_results(int(selected_id), project_id, user_id)
    counts = {"include": 0, "maybe": 0, "exclude": 0, "pending": 0}
    for row in rows:
        decision = str(row.get("final_decision") or "pending")
        counts[decision if decision in counts else "pending"] += 1
    metric_columns = st.columns(4)
    for column, decision in zip(metric_columns, ("include", "maybe", "exclude", "pending"), strict=True):
        column.metric(t(f"final_{decision}"), counts[decision])
    pending = [row for row in rows if not row.get("final_decision")]
    if pending:
        st.warning(t("final_pending_hint").format(count=len(pending)))
    else:
        st.success(t("final_all_resolved"))
    display_rows = [
        {
            t("record_id"): row["record_id"],
            t("title"): row["title"],
            t("final_decision"): row["final_decision"] or "",
            t("resolution_status"): t("resolution_" + row["resolution_status"]),
            t("final_exclusion_reason"): row["final_exclusion_reason"],
        }
        for row in rows
    ]
    st.dataframe(display_rows, use_container_width=True, hide_index=True, height=420)

    export_key = f"final_export_paths_{selected_id}"
    if st.button(t("generate_final_exports"), use_container_width=True, key=f"generate_final_{selected_id}"):
        try:
            paths = export_title_abstract_results(int(selected_id), project_id, user_id)
            st.session_state[export_key] = {key: str(path) for key, path in paths.items()}
            st.success(t("final_exports_ready"))
        except Exception:
            logger.exception("Exporting final title-abstract results failed")
            st.error(t("final_export_failed"))
    export_paths = st.session_state.get(export_key, {})
    if export_paths:
        download_columns = st.columns(2)
        for column, kind, label_key in (
            (download_columns[0], "final", "download_final_results"),
            (download_columns[1], "audit", "download_audit_log"),
        ):
            path = export_paths.get(kind)
            if path:
                try:
                    with open(path, "rb") as handle:
                        column.download_button(
                            t(label_key),
                            data=handle.read(),
                            file_name=path.rsplit("/", 1)[-1].rsplit("\\", 1)[-1],
                            mime="text/csv",
                            use_container_width=True,
                            key=f"download_{kind}_{selected_id}",
                        )
                except OSError:
                    column.warning(t("managed_file_missing"))
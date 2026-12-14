from __future__ import annotations

import logging

import pandas as pd
import streamlit as st

from app import session_state as ss
from app import ui
from app.services.i18n import t
from app.services.screening import get_active_prompt_version
from app.services.storage import (
    REQUIRED_COLUMNS,
    DataFileInUseError,
    ManagedFileMissingError,
    delete_data_file,
    get_active_data_file,
    get_data_file_result_counts,
    get_project_files,
    load_project_dataframe,
    read_dataframe_bytes,
    save_data_bytes,
    set_active_data_file,
    validate_dataframe,
)


logger = logging.getLogger(__name__)


def _quality_counts(frame: pd.DataFrame) -> dict[str, int]:
    columns = {name: frame[name].fillna("").astype(str).str.strip() for name in REQUIRED_COLUMNS}
    ids = columns["Record-id"]
    return {
        "n": len(frame),
        "ids": int(ids.eq("").sum()),
        "duplicates": int((ids.ne("") & ids.duplicated(keep=False)).sum()),
        "titles": int(columns["Title"].eq("").sum()),
        "abstracts": int(columns["Abstract"].eq("").sum()),
    }


def _render_upload(project_id: int, user_id: int) -> None:
    heading, template = ui.grid_row("library_template", 8)
    with heading:
        ui.section_title(t("upload_dataset"), t("upload_csv_hint"))
    template.download_button(
        t("csv_template"), (",".join(REQUIRED_COLUMNS) + "\r\n").encode("utf-8-sig"),
        file_name="literature.csv", mime="text/csv", icon=":material/download:", use_container_width=True,
    )
    st.write(t("file_fields"))
    revision = f"library_revision_{project_id}"
    upload = st.file_uploader(
        t("select_dataset_file"), type=["csv", "xlsx", "xls"], label_visibility="collapsed",
        key=f"library_upload_{project_id}_{st.session_state.get(revision, 0)}",
    )
    if upload is None:
        return

    try:
        preview_df = read_dataframe_bytes(upload.name, upload.getvalue())
        missing = validate_dataframe(preview_df)
        if missing:
            st.error(f"{t('required_columns_missing')}: {', '.join(missing)}")
            return
        ss.set_value(ss.PENDING_DATASET_UPLOAD, {"name": upload.name, "bytes": upload.getvalue()})
        heading, confirm = ui.grid_row("library_confirm", 8)
        with heading:
            ui.section_title(t("preview_ten"), upload.name)
        counts = _quality_counts(preview_df)
        st.caption(t("file_checks").format(**counts))
        if not counts["n"]:
            st.warning(t("empty_upload"))
        elif any(counts[key] for key in ("ids", "titles", "abstracts", "duplicates")):
            st.warning(t("import_note"))
        st.dataframe(
            preview_df.head(10), height=min(270, 38 + 35 * len(preview_df)), hide_index=True,
            use_container_width=True,
            column_config=ui.dataframe_column_config(preview_df.columns),
        )
        if confirm.button(t("save_to_project"), key="save_pending_dataset", type="primary", use_container_width=True):
            pending = ss.get(ss.PENDING_DATASET_UPLOAD)
            if pending:
                saved = save_data_bytes(user_id, project_id, pending["name"], pending["bytes"])
                st.session_state[revision] = st.session_state.get(revision, 0) + 1
                st.session_state[f"library_notice_{project_id}"] = (
                    saved["file_id"], t("file_saved").format(name=pending["name"], count=saved["row_count"])
                )
                ss.pop(ss.PENDING_DATASET_UPLOAD, None)
                st.rerun()
    except ValueError:
        logger.exception("Dataset validation failed for project_id=%s filename=%s", project_id, upload.name)
        st.error(t("upload_failed_generic"))
    except Exception:
        logger.exception("Dataset upload failed for project_id=%s filename=%s", project_id, upload.name)
        st.error(t("upload_failed_generic"))


def _render_files(project_id: int, user_id: int) -> None:
    files = get_project_files(project_id, user_id)
    result_counts = get_data_file_result_counts(project_id, user_id)

    pending_delete_id = ss.get(ss.PENDING_DELETE_DATA_FILE_ID)

    def delete_pending_file() -> bool:
        try:
            delete_data_file(project_id, user_id, int(pending_delete_id))
        except DataFileInUseError:
            st.error(t("data_file_review_dependency_delete_blocked"))
            return False
        return True

    if pending_delete_id:
        ui.confirm_dialog(
            t("confirm_delete_title"),
            t("delete_data_file_confirm"),
            t("confirm_delete"),
            t("cancel"),
            delete_pending_file,
            ss.PENDING_DELETE_DATA_FILE_ID,
        )

    ui.section_title(t("uploaded_files"), str(len(files)))
    if not files:
        ui.empty_state(t("no_data"), t("upload_dataset_hint"))
        return

    with st.container(key="file_rows"):
        with st.container(key="management_header"):
            header = st.columns([4, 2, 2, 2, 2])
            for col, label in zip(header, ("grid_file_title", "grid_when", "run_status", "bound_results", "actions"), strict=True):
                col.caption(t(label))
            ui.row_separator()

        for file in files:
            file_id = int(file["id"])
            counts = result_counts.get(file_id, {"screening": 0, "topic": 0})
            cols = st.columns([4, 2, 2, 2, 2], vertical_alignment="center")
            cols[0].markdown(f"**{file['filename']}**")
            cols[0].caption(f"{t('record_count')}: {file['row_count']} | {t('abstract_count')}: {file['abstract_count']}")
            ui.cell(cols[1], t("grid_when"), ui.display_time(file["created_at"]))
            if file["is_active"]:
                cols[2].markdown(ui.status_pill(t("active"), active=True), unsafe_allow_html=True)
            elif cols[2].button(t("grid_file_active"), key=f"set_active_{file_id}", use_container_width=True):
                set_active_data_file(project_id, user_id, file_id)
                st.session_state[f"library_{project_id}_open_section"] = "browse"
                st.rerun()
            cols[3].caption(f"{t('screening_results')}: {counts['screening']} | {t('topic_overview')}: {counts['topic']}")
            with cols[4].popover(t("grid_actions"), use_container_width=True):
                remove = st.button(t("delete"), key=f"delete_file_{file_id}", icon=":material/delete:")
            if remove:
                ss.set_value(ss.PENDING_DELETE_DATA_FILE_ID, file_id)
                st.rerun()
            ui.row_separator()


def _render_active_preview(project_id: int, user_id: int) -> None:
    try:
        active_file, active_df = load_project_dataframe(project_id, user_id)
    except ManagedFileMissingError:
        logger.exception("Active data file is missing for project_id=%s user_id=%s", project_id, user_id)
        st.warning(t("managed_file_missing"))
        return
    except Exception:
        logger.exception("Active data preview failed for project_id=%s user_id=%s", project_id, user_id)
        st.error(t("data_preview_failed"))
        return

    if not active_file or active_df is None:
        return

    heading, action = ui.grid_row("library_action", 8)
    with heading:
        st.text(t("file_current_summary").format(
            name=active_file["filename"], count=active_file["row_count"], abstracts=active_file["abstract_count"]
        ))
    with action:
        if get_active_prompt_version(project_id, user_id):
            ui.go_button("screening", t("ready_screen"), "library_screen")
        else:
            ui.go_button("screening_settings", t("go_setup"), "library_settings")

    search = st.text_input(
        t("search_library"), placeholder=t("search_library"),
        label_visibility="collapsed", key=f"library_search_{active_file['id']}",
    ).strip()
    if search:
        matches = active_df[REQUIRED_COLUMNS].fillna("").astype(str).apply(
            lambda col: col.str.contains(search, case=False, regex=False)
        )
        active_df = active_df.loc[matches.any(axis=1)]
    if active_df.empty:
        st.caption(t("no_match"))
        return
    def summary(index: int) -> tuple[str, str, str]:
        row = active_df.iloc[index].fillna("")
        return str(row["Record-id"]), str(row["Title"]), ""

    def detail(index: int) -> None:
        row = active_df.iloc[index].fillna("")
        ui.section_title(str(row["Title"] or t("untitled_record")), str(row["Record-id"]))
        ui.readonly_panel(t("abstract"), str(row["Abstract"] or t("abstract_missing")), height=245)

    def full_table(key, on_select) -> None:
        st.dataframe(
            active_df, hide_index=True, height=min(480, 38 + 35 * len(active_df)),
            key=key, on_select=on_select, selection_mode="single-row",
            use_container_width=True, column_config=ui.dataframe_column_config(active_df.columns),
        )

    ui.record_browser(
        "library", active_file["id"], (search,), len(active_df),
        t("select_record_hint").format(count=len(active_df)), summary, detail, full_table,
    )


def render(project: dict, user: dict) -> None:
    project_id, user_id = int(project["id"]), int(user["id"])
    active = get_active_data_file(project_id, user_id)
    notice = st.session_state.pop(f"library_notice_{project_id}", None)
    if notice:
        st.success(notice[1])
        if active and active["id"] != notice[0]:
            st.info(t("file_switch").format(name=active["filename"]))
    if not active and not get_project_files(project_id, user_id):
        _render_upload(project_id, user_id)
        return

    prefix = f"library_{project_id}"
    views = {"upload": t("library_upload"), "manage": t("library_manage")}
    if active:
        views = {"browse": t("library_browse"), **views}
    if notice:
        st.session_state[f"{prefix}_open_section"] = "browse" if active and active["id"] == notice[0] else "manage"
    section = ui.switch_view(prefix, t("library_views"), views)
    if section == "manage":
        _render_files(project_id, user_id)
    elif section == "upload":
        _render_upload(project_id, user_id)
    elif active and active["row_count"]:
        _render_active_preview(project_id, user_id)
    else:
        st.warning(t("empty_upload"))

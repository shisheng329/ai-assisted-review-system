from __future__ import annotations

from html import escape

import streamlit as st

from app import session_state as ss
from app import ui
from app.services.i18n import t
from app.services.projects import create_project, delete_project, list_projects, update_project


def _project_form(user_id: int, key_prefix: str, project: dict | None = None) -> None:
    with st.form(f"{key_prefix}_project_form", clear_on_submit=project is None):
        name = st.text_input(t("project_name"), value=(project or {}).get("name", ""), key=f"{key_prefix}_name", placeholder=t("project_name_example"))
        description = st.text_area(t("project_description"), value=(project or {}).get("description", ""), key=f"{key_prefix}_description", placeholder=t("project_description_hint"))
        submitted = st.form_submit_button(t("save") if project else t("create_project"), type="primary", use_container_width=True)
    if not submitted:
        return
    if not name.strip():
        st.error(t("project_name_required"))
        return
    if project:
        update_project(user_id, int(project["id"]), name, description)
        ss.pop(ss.EDITING_PROJECT_ID, None)
        st.success(t("project_saved"))
        st.rerun()
    project_id = create_project(user_id, name, description)
    ss.set_value(ss.CURRENT_PROJECT_ID, project_id)
    ss.set_value(ss.CURRENT_MODULE, "dashboard")
    ss.set_value(ss.SHOW_CREATE_PROJECT, False)
    st.success(t("success_created"))
    st.rerun()


def _open_project(project_id: int) -> None:
    ss.set_value(ss.CURRENT_PROJECT_ID, project_id)
    ss.set_value(ss.CURRENT_MODULE, "dashboard")
    st.rerun()


def render(user: dict) -> None:
    user_id = int(user["id"])
    projects = list_projects(user_id)
    if not projects:
        with st.container(key="first_project"):
            ui.empty_state(t("no_projects_hint"), t("project_management_hint"))
            _project_form(user_id, "create_first")
        return

    heading, action_col = ui.grid_row("project_actions", 9)
    with heading:
        st.markdown(f"**{t('project_management')} · {len(projects)}**")
    if action_col.button(t("new_project"), key="new_project_button", type="primary", icon=":material/add:", use_container_width=True):
        ss.set_value(ss.SHOW_CREATE_PROJECT, not ss.get(ss.SHOW_CREATE_PROJECT, False))

    if ss.get(ss.SHOW_CREATE_PROJECT, False):
        with st.expander(t("new_project"), expanded=True):
            _project_form(user_id, "create_project")

    if len(projects) > 1:
        query = st.text_input(t("search_projects"), placeholder=t("search_projects"), label_visibility="collapsed").strip().casefold()
        if query:
            projects = [item for item in projects if query in f"{item['name']} {item['description'] or ''}".casefold()]
            if not projects:
                st.caption(t("no_match"))
                return
    with st.container(key="projects_table"):
        _render_project_rows(user_id, projects)


def _render_project_rows(user_id: int, projects: list[dict]) -> None:
    widths = [3, 2, 2, 2, 3]
    with st.container(key="projects_heading"):
        header = st.columns(widths)
        for col, label in zip(header, [t("project_name"), t("project_description"), t("created_at"), t("updated_at"), t("actions")]):
            col.caption(label)
        ui.row_separator()

    for project in projects:
        project_id = int(project["id"])
        if ss.get(ss.EDITING_PROJECT_ID) == project_id:
            with st.expander(f"{t('edit_project')}: {project['name']}", expanded=True):
                _project_form(user_id, f"edit_{project_id}", project)
                if st.button(t("cancel"), key=f"cancel_edit_{project_id}"):
                    ss.pop(ss.EDITING_PROJECT_ID, None)
                    st.rerun()
            ui.row_separator()
            continue

        row = st.columns(widths, vertical_alignment="center")
        row[0].html(f"<strong>{escape(project['name'])}</strong>")
        row[1].caption(project["description"] or t("empty_description"))
        for col, field in zip(row[2:4], ("created_at", "updated_at")):
            col.html(
                f'<time class="project-date" title="{escape(project[field])}">'
                f'<span>{escape(t(field))} </span>{escape(ui.display_time(project[field]))}</time>'
            )
        actions = row[4].columns(2)
        if actions[0].button(t("open"), key=f"open_project_{project_id}", use_container_width=True):
            _open_project(project_id)
        with actions[1].popover(t("grid_actions"), use_container_width=True):
            if st.button(t("edit"), key=f"edit_project_{project_id}", use_container_width=True):
                ss.set_value(ss.EDITING_PROJECT_ID, project_id)
                st.rerun()
            if st.button(t("delete"), key=f"delete_project_{project_id}", use_container_width=True):
                ss.set_value(ss.PENDING_DELETE_PROJECT_ID, project_id)
                st.rerun()

        if ss.get(ss.PENDING_DELETE_PROJECT_ID) == project_id:
            st.warning(t("delete_project_confirm"))
            confirm_col, cancel_col, _ = st.columns([1.2, 1.2, 4])
            if confirm_col.button(t("confirm_delete"), key=f"confirm_delete_project_{project_id}", use_container_width=True):
                delete_project(user_id, project_id)
                if ss.get(ss.CURRENT_PROJECT_ID) == project_id:
                    ss.set_value(ss.CURRENT_PROJECT_ID, None)
                    ss.set_value(ss.CURRENT_MODULE, "projects")
                ss.pop(ss.PENDING_DELETE_PROJECT_ID, None)
                st.success(t("project_deleted"))
                st.rerun()
            if cancel_col.button(t("cancel"), key=f"cancel_delete_project_{project_id}", use_container_width=True):
                ss.pop(ss.PENDING_DELETE_PROJECT_ID, None)
                st.rerun()
        ui.row_separator()

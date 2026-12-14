from __future__ import annotations

import logging
import re
import sqlite3
import sys
from html import escape
from pathlib import Path

import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import session_state as ss
from app import ui
from app.modules import bertopic_analysis, dashboard, data_input, llm_screening, pdf_extraction, profile, project_list
from app.services import db
from app.services.auth import authenticate_user, bootstrap_auth, login_user, logout_user, register_user
from app.services.i18n import language_options, set_language, t
from app.services.projects import get_project
from app.services.runtime import is_v2


logger = logging.getLogger(__name__)


MODULES = {
    "dashboard": dashboard.render,
    "data_input": data_input.render,
    "screening_settings": llm_screening.render_settings,
    "screening": llm_screening.render,
    "screening_tab_human": llm_screening.render,
    "screening_tab_adjudication": llm_screening.render,
    "screening_tab_final": llm_screening.render,
    "bertopic": bertopic_analysis.render,
    "pdf_extraction": pdf_extraction.render,
}

NAV_ICONS = {
    "projects": "folder_open",
    "profile": "person",
    "dashboard": "space_dashboard",
    "data_input": "database",
    "screening_settings": "tune",
    "screening": "manage_search",
    "screening_tab_human": "fact_check",
    "screening_tab_adjudication": "balance",
    "screening_tab_final": "assignment_turned_in",
    "bertopic": "hub",
    "pdf_extraction": "description",
}


def init_session() -> None:
    ss.set_default(ss.LANGUAGE, "zh-CN")
    ss.set_default(ss.CURRENT_MODULE, "projects")
    ss.set_default(ss.CURRENT_PROJECT_ID, None)


def _set_auth_view(view: str) -> None:
    ss.set_value(ss.AUTH_VIEW, view)
    st.query_params["auth_view"] = view


def _is_valid_email(email: str) -> bool:
    return re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()) is not None


def _current_language_label(language_map: dict[str, str], current_lang: str) -> str:
    return next((label for label, value in language_map.items() if value == current_lang), next(iter(language_map.keys())))


def _query_param_value(name: str) -> str:
    value = st.query_params.get(name, "")
    if isinstance(value, list):
        return str(value[0]) if value else ""
    return str(value)


def _apply_auth_query_params() -> None:
    requested_view = _query_param_value("auth_view")
    if requested_view in {"home", "login", "register"}:
        ss.set_value(ss.AUTH_VIEW, requested_view)

    requested_language = _query_param_value("lang")
    if requested_language in {"zh-CN", "en"} and requested_language != ss.get(ss.LANGUAGE, "zh-CN"):
        set_language(requested_language)


def _render_auth_topbar() -> None:
    language_map = language_options()
    current_lang = ss.get(ss.LANGUAGE, "zh-CN")
    current_view = ss.get(ss.AUTH_VIEW, "home")
    page_nav_html = (
        f"""
        <nav class='auth-page-nav' aria-label='{escape(t("homepage_nav_label"))}'>
          <a href='#workflow'>{escape(t('homepage_nav_workflow'))}</a>
          <a href='#core-features'>{escape(t('homepage_nav_features'))}</a>
          <a href='#use-cases'>{escape(t('homepage_nav_use_cases'))}</a>
          <a href='#getting-started'>{escape(t('homepage_nav_start'))}</a>
        </nav>
        """
        if current_view == "home"
        else "<span></span>"
    )
    language_links = "".join(
        f"<a class='{'is-active' if value == current_lang else ''}' "
        f"href='?lang={escape(value)}&amp;auth_view={escape(current_view)}'>{escape(label)}</a>"
        for label, value in language_map.items()
    )
    auth_href = f"?lang={escape(current_lang)}&amp;auth_view="
    brand_href = "#home-top" if current_view == "home" else f"{auth_href}home"
    menu = f"""
        <details class="auth-compact-menu">
          <summary aria-label="{escape(t('menu_label'))}">
          </summary>
          <div>
            {page_nav_html}
            <nav class="auth-language-links" aria-label="{escape(t('language'))}">{language_links}</nav>
            <a href="{auth_href}register">{escape(t('register'))}</a>
          </div>
        </details>
    """
    st.html(
        f"""
        <header class='auth-site-header' id='home-top'>
          <div class='auth-header-inner'>
            <a class='auth-brand-link' href='{brand_href}' aria-label="Literature Lab · {escape(t('app_title'))}">
              {ui.BRAND}
            </a>
            {page_nav_html}
            <div class='auth-actions'>
              <div class='auth-language-links' aria-label='{escape(t("language"))}'>
                {language_links}
              </div>
              <a class='auth-action-link' href='{auth_href}login'>{escape(t('login'))}</a>
              <a class='auth-action-link auth-register' href='{auth_href}register'>{escape(t('register'))}</a>
              {menu}
            </div>
          </div>
        </header>
        """
    )


def _render_product_tour_dialog() -> None:
    @st.dialog(t("homepage_tour_title"))
    def product_tour() -> None:
        st.write(t("homepage_tour_intro"))
        _render_home_list("workflow", 6, "tour-list")
        st.caption(t("homepage_ai_boundary"))
        close, start = st.columns(2)
        if start.button(t("start_account"), type="primary", key="tour_register", use_container_width=True):
            _set_auth_view("register")
            st.rerun()
        if close.button(t("close"), key="close_product_tour", use_container_width=True):
            st.rerun()

    product_tour()


def _render_home_list(group: str, count: int, style: str) -> None:
    items = "".join(
        f"<li><h3>{escape(t(f'homepage_{group}_{i}_title'))}</h3>"
        f"<p>{escape(t(f'homepage_{group}_{i}_body'))}</p></li>"
        for i in range(1, count + 1)
    )
    st.html(f"<ol class='home-list {style}'>{items}</ol>")


def _render_home_heading(anchor: str, title: str, description: str) -> None:
    st.html(
        f"""<section id="{escape(anchor)}" class="home-heading">
          <h2>{escape(title)}</h2>
          <p>{escape(description)}</p>
        </section>"""
    )


def _render_auth_home() -> None:
    with st.container(key="home_intro"):
        hero_copy, hero_example = st.columns([1, 1.05], gap="large", vertical_alignment="center")
        with hero_copy:
            st.html(
                f"""
                <section class='home-hero-copy' lang='{escape(ss.get(ss.LANGUAGE, 'zh-CN'))}'>
                  <p class='kicker'>{escape(t('homepage_kicker'))}</p>
                  <h1>{escape(t('homepage_headline'))}</h1>
                  <p class='home-hero-intro'>{escape(t('homepage_intro'))}</p>
                </section>
                """
            )
            with st.container(key="home_actions"):
                primary_action, secondary_action = st.columns(2, gap="small")
                with primary_action:
                    if st.button(t("start_account"), key="home_primary_cta", type="primary", use_container_width=True):
                        _set_auth_view("register")
                        st.rerun()
                with secondary_action:
                    if st.button(t("homepage_primary_cta"), key="home_tour", use_container_width=True):
                        _render_product_tour_dialog()
            st.html(f"<p class='home-note'>{escape(t('homepage_ai_boundary'))}</p>")
        with hero_example:
            st.html(
                f"""
                <aside class='home-example' aria-label='{escape(t("homepage_example_label"))}'>
                  <div class='file-tab'>{escape(t('homepage_example_title'))}</div>
                  <div class='paper'>
                    <div class='paper-heading'>
                      <span>{escape(t('homepage_example_label'))}</span>
                      <span>{escape(t('homepage_example_static'))}</span>
                    </div>
                    <h2 lang="en">{escape(t('homepage_example_paper'))}</h2>
                    <dl>
                      <div><dt>{escape(t('homepage_example_evidence'))}</dt>
                        <dd lang="en"><mark>{escape(t('homepage_example_evidence_text'))}</mark></dd></div>
                      <div><dt>{escape(t('homepage_example_advice'))}</dt><dd class='example-decision'>{escape(t('decision_maybe'))}</dd></div>
                      <div><dt>{escape(t('homepage_example_reason'))}</dt><dd>{escape(t('homepage_example_reason_text'))}</dd></div>
                    </dl>
                    <div class='review-line'>
                      <span>{escape(t('homepage_example_human_review'))}</span>
                      <strong>{escape(t('homepage_example_pending'))}</strong>
                    </div>
                    <small>{escape(t('homepage_example_visual_only'))}</small>
                  </div>
                </aside>
                """
            )

    _render_home_heading("workflow", t("homepage_workflow_title"), t("homepage_workflow_intro"))
    _render_home_list("workflow", 6, "workflow-list")
    _render_home_heading("core-features", t("homepage_features_title"), t("homepage_features_intro"))
    _render_home_list("feature", 6, "feature-list")
    _render_home_heading("use-cases", t("homepage_use_cases_title"), t("homepage_use_cases_intro"))
    _render_home_list("use_case", 3, "case-list")

    with st.container(key="home_finish"):
        final_copy, final_example, final_register = st.columns([3, 1, 1], vertical_alignment="center")
        with final_copy:
            _render_home_heading("getting-started", t("homepage_start_title"), t("homepage_start_body"))
        with final_example:
            st.html(f"<a class='home-link' href='#core-features'>{escape(t('homepage_secondary_cta'))} ↑</a>")
        with final_register:
            if st.button(t("homepage_register_cta"), key="home_create_project", type="primary", use_container_width=True):
                _set_auth_view("register")
                st.rerun()


def _render_login_form() -> None:
    ui.page_header(t("login"), t("login_hint"))
    with st.form("login_form"):
        email = st.text_input(t("email"), key="login_email")
        password = st.text_input(t("password"), type="password", key="login_password")
        submitted = st.form_submit_button(t("sign_in"), type="primary", use_container_width=True)
    if submitted:
        if not email.strip() or not password:
            st.error(t("required_fields_missing"))
            return
        user = authenticate_user(email, password)
        if user:
            login_user(user)
            st.rerun()
        st.error(t("invalid_credentials"))
    if st.button(t("back_home"), key="login_back_home"):
        _set_auth_view("home")
        st.rerun()


def _render_register_form() -> None:
    ui.page_header(t("register"), t("register_hint"))
    with st.form("register_form"):
        username = st.text_input(t("username"), key="register_username")
        email = st.text_input(t("email"), key="register_email")
        password = st.text_input(t("password"), type="password", key="register_password")
        confirm_password = st.text_input(t("confirm_password"), type="password", key="register_confirm_password")
        submitted = st.form_submit_button(t("sign_up"), type="primary", use_container_width=True)
    if submitted:
        if not username.strip() or not email.strip() or not password or not confirm_password:
            st.error(t("required_fields_missing"))
            return
        if not _is_valid_email(email):
            st.error(t("invalid_email"))
            return
        if password != confirm_password:
            st.error(t("passwords_do_not_match"))
            return
        try:
            register_user(username, email, password, display_name=username, preferred_language=ss.get(ss.LANGUAGE, "zh-CN"))
            user = authenticate_user(email, password)
            if user:
                login_user(user)
                st.rerun()
            st.error(t("operation_failed"))
        except sqlite3.IntegrityError:
            st.error(t("username_or_email_exists"))
        except Exception:
            logger.exception("User registration failed")
            st.error(t("operation_failed"))
    if st.button(t("back_home"), key="register_back_home"):
        _set_auth_view("home")
        st.rerun()


def render_auth() -> None:
    ss.set_default(ss.AUTH_VIEW, "home")
    _apply_auth_query_params()
    _render_auth_topbar()
    auth_view = ss.get(ss.AUTH_VIEW, "home")
    if auth_view == "login":
        with st.container(key="auth_form"):
            _render_login_form()
    elif auth_view == "register":
        with st.container(key="auth_form"):
            _render_register_form()
    else:
        _render_auth_home()


def render_shell_header(user: dict, title: str, project: dict | None = None, disabled: bool = False) -> None:
    project_line = (
        f"<p title='{escape(project['name'])}'><b>{escape(t('active_project'))} "
        f"<span aria-hidden='true'>/</span> </b>{escape(project['name'])}</p>"
        if project else ""
    )
    title_col, account_col = ui.grid_row("header", 9)
    with title_col:
        st.html(f'<section class="shell-title">{project_line}<h1>{escape(title)}</h1></section>')
    display_name = user.get("display_name") or user.get("username") or t("current_user")
    with account_col:
        with st.popover(display_name, icon=":material/account_circle:", use_container_width=True, disabled=disabled):
            st.caption(user.get("email", ""))
            if st.button(t("profile"), key=f"top_profile_{project['id'] if project else 'root'}", use_container_width=True, disabled=disabled):
                ss.set_value(ss.CURRENT_MODULE, "profile")
                st.rerun()
            if st.button(t("logout"), key=f"top_logout_{project['id'] if project else 'root'}", use_container_width=True, disabled=disabled):
                logout_user()
                st.rerun()


def _render_nav_item(option: str, current: str, prefix: str, disabled: bool = False) -> None:
    label = t(option)
    icon = f":material/{NAV_ICONS[option]}:"
    if option == current:
        with st.sidebar.container(key="nav_selected"):
            st.markdown(f"{icon} **{label}**")
    elif st.sidebar.button(
        label,
        icon=icon,
        key=f"{prefix}_{option}",
        use_container_width=True,
        disabled=disabled,
        help=t("busy_navigation_locked") if disabled else None,
    ):
        ss.set_value(ss.CURRENT_MODULE, option)
        st.rerun()


def render_sidebar(user: dict, options: list[str], current: str, project: dict | None = None, disabled: bool = False) -> None:
    edition = f"<span>{escape(t('app_edition_v2'))}</span>" if is_v2() else ""
    st.sidebar.html(
        f"""<div class="brand-block">{ui.BRAND}</div>
        <div class="sidebar-caption">{escape(t('app_title'))}{edition}</div>"""
    )
    groups = {"data_input": "nav_process", "bertopic": "nav_analysis"}
    for option in options:
        if option in groups:
            st.sidebar.html(f'<div class="nav-group">{escape(t(groups[option]))}</div>')
        _render_nav_item(option, current, "nav_project" if project else "nav_main", disabled=disabled)

    if project:
        st.sidebar.markdown("---")
    if project and st.sidebar.button(
        t("back_to_projects"),
        icon=":material/arrow_back:",
        use_container_width=True,
        disabled=disabled,
        help=t("busy_navigation_locked") if disabled else None,
    ):
        ss.set_value(ss.CURRENT_PROJECT_ID, None)
        ss.set_value(ss.CURRENT_MODULE, "projects")
        st.rerun()


def render_authenticated() -> None:
    user = ss.get(ss.CURRENT_USER)
    current_project_id = ss.get(ss.CURRENT_PROJECT_ID)
    project = get_project(int(current_project_id), int(user["id"])) if current_project_id else None
    if current_project_id and not project:
        ss.set_value(ss.CURRENT_PROJECT_ID, None)
        ss.set_value(ss.CURRENT_MODULE, "projects")
        project = None

    if project is None:
        options = ["projects", "profile"]
        current = ss.get(ss.CURRENT_MODULE, "projects")
        current = current if current in options else "projects"
        ss.set_value(ss.CURRENT_MODULE, current)
        render_sidebar(user, options, current)
        render_shell_header(user, t(current), None)
        if current == "projects":
            project_list.render(user)
        else:
            profile.render(user)
        return

    llm_screening.preserve_settings_draft(int(project["id"]))
    options = [*MODULES, "profile"]
    busy_state = ss.get_busy_state()
    busy_for_project = bool(
        busy_state["is_busy"] and busy_state["project_id"] == int(project["id"])
    )
    current = ss.get(ss.CURRENT_MODULE, "dashboard")
    current = current if current in options else "dashboard"
    if busy_for_project and busy_state["module"] in options:
        current = str(busy_state["module"])
    ss.set_value(ss.CURRENT_MODULE, current)
    if current != "screening_tab_human":
        ss.pop(f"start_review_{project['id']}", None)
    render_sidebar(user, options, current, project, disabled=busy_for_project)
    render_shell_header(user, t(current), project, disabled=busy_for_project)
    if busy_for_project:
        task_key = f"task_type_{busy_state['task_type']}"
        task_label = t(task_key)
        if task_label == task_key:
            task_label = str(busy_state["task_type"])
        ui.render_busy_banner(task_label, str(busy_state.get("stage") or ""))
    if current == "profile":
        profile.render(user)
    else:
        MODULES[current](project, user)


def main() -> None:
    st.set_page_config(page_title="Literature Lab", page_icon=":material/menu_book:", layout="wide")
    db.init_db()
    init_session()
    bootstrap_auth()
    ui.apply_global_styles()
    if ss.get(ss.CURRENT_USER):
        render_authenticated()
        ui.finish_workspace()
    else:
        render_auth()


if __name__ == "__main__":
    main()

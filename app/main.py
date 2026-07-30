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
    "bertopic": bertopic_analysis.render,
    "pdf_extraction": pdf_extraction.render,
}

NAV_MARKS = {
    "projects": "P",
    "profile": "U",
    "dashboard": "D",
    "data_input": "I",
    "screening_settings": "F",
    "screening": "S",
    "bertopic": "C",
    "pdf_extraction": "X",
}


def init_session() -> None:
    ss.set_default(ss.LANGUAGE, "zh-CN")
    ss.set_default(ss.CURRENT_MODULE, "projects")
    ss.set_default(ss.CURRENT_PROJECT_ID, None)


def _user_initial(user: dict) -> str:
    display = (user.get("display_name") or user.get("username") or "U").strip()
    return display[:1].upper()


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
        f"href='?lang={escape(value)}&auth_view={escape(current_view)}'>{escape(label)}</a>"
        for label, value in language_map.items()
    )
    st.html(
        f"""
        <header class='auth-site-header'>
          <div class='auth-header-inner'>
            <a class='auth-brand-link' href='#home-top' aria-label='{escape(t('app_title'))}'>
              <span class='brand-mark'>L</span>
              <span class='brand-title'>{escape(t('app_title'))}</span>
            </a>
            {page_nav_html}
            <div class='auth-actions'>
              <div class='auth-language-links' aria-label='{escape(t("language"))}'>
                {language_links}
              </div>
              <a class='auth-action-link' href='?auth_view=login'>{escape(t('login'))}</a>
              <a class='auth-action-link' href='?auth_view=register'>{escape(t('register'))}</a>
            </div>
          </div>
        </header>
        """
    )


def _render_product_tour_dialog() -> None:
    @st.dialog(t("homepage_tour_title"))
    def product_tour() -> None:
        st.markdown(f"<p class='product-tour-intro'>{escape(t('homepage_tour_intro'))}</p>", unsafe_allow_html=True)
        for index in range(1, 6):
            with st.container(border=True):
                st.caption(f"{index:02d}")
                st.markdown(f"### {t(f'homepage_workflow_{index}_title')}")
                st.write(t(f"homepage_workflow_{index}_body"))
        st.markdown(
            f"<p class='home-boundary-note'>{escape(t('homepage_ai_boundary'))}</p>",
            unsafe_allow_html=True,
        )
        if st.button(t("close"), key="close_product_tour", use_container_width=True):
            st.rerun()

    product_tour()


def _render_home_section_header(anchor: str, eyebrow: str, title: str, description: str) -> None:
    st.markdown(
        f"""
        <section id='{escape(anchor)}' class='home-section-heading'>
          <p>{escape(eyebrow)}</p>
          <h2>{escape(title)}</h2>
          <span>{escape(description)}</span>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_home_card(label: str, title: str, body: str) -> None:
    with st.container(border=True):
        st.caption(label)
        st.markdown(f"### {title}")
        st.write(body)


def _render_home_card_grid(items: list[dict[str, str]], columns: int) -> None:
    for start in range(0, len(items), columns):
        row = st.columns(columns, gap="medium", vertical_alignment="top")
        for column, item in zip(row, items[start : start + columns]):
            with column:
                _render_home_card(item["label"], item["title"], item["body"])


def _render_auth_home() -> None:
    st.markdown("<div id='home-top' class='home-anchor'></div>", unsafe_allow_html=True)
    hero_copy, hero_example = st.columns([1.05, 0.95], gap="large", vertical_alignment="top")
    with hero_copy:
        st.markdown(
            f"""
            <section class='home-hero-copy'>
              <p class='kicker'>{escape(t('homepage_kicker'))}</p>
              <h1>{escape(t('homepage_headline'))}</h1>
              <p class='home-hero-intro'>{escape(t('homepage_intro'))}</p>
              <p class='home-boundary-note'>{escape(t('homepage_ai_boundary'))}</p>
            </section>
            """,
            unsafe_allow_html=True,
        )
        primary_action, secondary_action = st.columns(2, gap="small")
        with primary_action:
            if st.button(t("homepage_primary_cta"), key="home_primary_cta", type="primary", use_container_width=True):
                _render_product_tour_dialog()
        with secondary_action:
            st.markdown(
                f"<a class='home-link-button' href='#core-features'>{escape(t('homepage_secondary_cta'))}</a>",
                unsafe_allow_html=True,
            )
    with hero_example:
        st.markdown(
            f"""
            <aside class='home-result-example' aria-label='{escape(t("homepage_example_title"))}'>
              <div class='home-example-head'>
                <div><span>{escape(t('homepage_example_label'))}</span><h2>{escape(t('homepage_example_title'))}</h2></div>
                <strong>{escape(t('homepage_example_static'))}</strong>
              </div>
              <p class='home-paper-title'>{escape(t('homepage_example_paper'))}</p>
              <dl>
                <div><dt>{escape(t('homepage_example_advice'))}</dt><dd><span class='home-decision-maybe'>Maybe</span></dd></div>
                <div><dt>{escape(t('homepage_example_reason'))}</dt><dd>{escape(t('homepage_example_reason_text'))}</dd></div>
                <div><dt>{escape(t('homepage_example_evidence'))}</dt><dd>{escape(t('homepage_example_evidence_text'))}</dd></div>
              </dl>
              <div class='home-human-review'>
                <span>{escape(t('homepage_example_human_review'))}</span>
                <div aria-label='{escape(t("homepage_example_visual_only"))}'>
                  <span>Include</span>
                  <span>Exclude</span>
                  <span class='is-selected'>Pending</span>
                </div>
                <small>{escape(t('homepage_example_visual_only'))}</small>
              </div>
            </aside>
            """,
            unsafe_allow_html=True,
        )

    _render_home_section_header(
        "workflow",
        t("homepage_workflow_eyebrow"),
        t("homepage_workflow_title"),
        t("homepage_workflow_intro"),
    )
    workflow_items = [
        {
            "label": f"{index:02d}",
            "title": t(f"homepage_workflow_{index}_title"),
            "body": t(f"homepage_workflow_{index}_body"),
        }
        for index in range(1, 6)
    ]
    _render_home_card_grid(workflow_items, 5)

    _render_home_section_header(
        "core-features",
        t("homepage_features_eyebrow"),
        t("homepage_features_title"),
        t("homepage_features_intro"),
    )
    feature_cards = [
        {
            "label": f"{index:02d}",
            "title": t(f"homepage_feature_{index}_title"),
            "body": t(f"homepage_feature_{index}_body"),
        }
        for index in range(1, 7)
    ]
    _render_home_card_grid(feature_cards, 3)

    _render_home_section_header(
        "use-cases",
        t("homepage_use_cases_eyebrow"),
        t("homepage_use_cases_title"),
        t("homepage_use_cases_intro"),
    )
    use_case_cards = [
        {
            "label": f"{index:02d}",
            "title": t(f"homepage_use_case_{index}_title"),
            "body": t(f"homepage_use_case_{index}_body"),
        }
        for index in range(1, 4)
    ]
    _render_home_card_grid(use_case_cards, 3)

    st.markdown(
        f"""
        <section id='getting-started' class='home-final-cta'>
          <div><p>{escape(t('homepage_start_eyebrow'))}</p><h2>{escape(t('homepage_start_title'))}</h2></div>
          <span>{escape(t('homepage_start_body'))}</span>
        </section>
        """,
        unsafe_allow_html=True,
    )
    final_example, final_register = st.columns(2, gap="small")
    with final_example:
        st.markdown(
            f"<a class='home-link-button' href='#core-features'>{escape(t('homepage_secondary_cta'))}</a>",
            unsafe_allow_html=True,
        )
    with final_register:
        if st.button(t("homepage_register_cta"), key="home_create_project", type="primary", use_container_width=True):
            _set_auth_view("register")
            st.rerun()


def _render_login_form() -> None:
    ui.page_header(t("login"), t("homepage_intro"))
    with st.form("login_form"):
        email = st.text_input(t("email"), key="login_email")
        password = st.text_input(t("password"), type="password", key="login_password")
        submitted = st.form_submit_button(t("sign_in"), use_container_width=True)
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
    ui.page_header(t("register"), t("homepage_intro"))
    with st.form("register_form"):
        username = st.text_input(t("username"), key="register_username")
        email = st.text_input(t("email"), key="register_email")
        password = st.text_input(t("password"), type="password", key="register_password")
        confirm_password = st.text_input(t("confirm_password"), type="password", key="register_confirm_password")
        submitted = st.form_submit_button(t("sign_up"), use_container_width=True)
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
    st.markdown("<div class='row-separator'></div>", unsafe_allow_html=True)
    auth_view = ss.get(ss.AUTH_VIEW, "home")
    if auth_view == "login":
        _render_login_form()
    elif auth_view == "register":
        _render_register_form()
    else:
        _render_auth_home()


def render_shell_header(user: dict, title: str, project: dict | None = None, disabled: bool = False) -> None:
    subtitle = f"{t('active_project')}: {project['name']}" if project else ""
    edition_html = ui.status_pill(t("app_edition_v2"), variant="info") if is_v2() else ""
    title_col, account_col = st.columns([5, 1.45], vertical_alignment="center")
    with title_col:
        st.markdown(
            f"""
            <section class="shell-title">
              <h1>{escape(title)}</h1>
              <p>{escape(subtitle)}</p>
              {edition_html}
            </section>
            """,
            unsafe_allow_html=True,
        )
    display_name = user.get("display_name") or user.get("username") or t("current_user")
    with account_col:
        with st.popover(f"{_user_initial(user)}  {display_name}", use_container_width=True, disabled=disabled):
            st.caption(user.get("email", ""))
            if st.button(t("profile"), key=f"top_profile_{project['id'] if project else 'root'}", use_container_width=True, disabled=disabled):
                ss.set_value(ss.CURRENT_MODULE, "profile")
                st.rerun()
            if st.button(t("logout"), key=f"top_logout_{project['id'] if project else 'root'}", use_container_width=True, disabled=disabled):
                logout_user()
                st.rerun()


def _render_nav_item(option: str, current: str, prefix: str, disabled: bool = False) -> None:
    label = t(option)
    mark = NAV_MARKS.get(option, label[:1].upper())
    if option == current:
        st.sidebar.markdown(
            f"<div class='nav-active'><span class='nav-mark'>{escape(mark)}</span><span>{escape(label)}</span></div>",
            unsafe_allow_html=True,
        )
    elif st.sidebar.button(
        f"{mark}  {label}",
        key=f"{prefix}_{option}",
        use_container_width=True,
        disabled=disabled,
        help=t("busy_navigation_locked") if disabled else None,
    ):
        ss.set_value(ss.CURRENT_MODULE, option)
        st.rerun()


def render_sidebar(user: dict, options: list[str], current: str, project: dict | None = None, disabled: bool = False) -> None:
    st.sidebar.markdown(
        f"""
        <div class="brand-block">
          <span class="brand-mark">L</span>
          <span class="brand-title">Literature Lab</span>
        </div>
        <div class="sidebar-caption">{escape(t('app_title'))}</div>
        """,
        unsafe_allow_html=True,
    )
    for option in options:
        _render_nav_item(option, current, "nav_project" if project else "nav_main", disabled=disabled)

    st.sidebar.markdown("---")
    if project and st.sidebar.button(
        t("back_to_projects"),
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
        ui.apply_page_width("compact" if current == "profile" else "standard")
        render_shell_header(user, t(current), None)
        if current == "projects":
            project_list.render(user)
        else:
            profile.render(user)
        return

    options = ["dashboard", "data_input", "screening_settings", "screening", "bertopic", "pdf_extraction", "profile"]
    busy_state = ss.get_busy_state()
    busy_for_project = bool(
        busy_state["is_busy"] and busy_state["project_id"] == int(project["id"])
    )
    current = ss.get(ss.CURRENT_MODULE, "dashboard")
    current = current if current in options else "dashboard"
    if busy_for_project and busy_state["module"] in options:
        current = str(busy_state["module"])
    ss.set_value(ss.CURRENT_MODULE, current)
    render_sidebar(user, options, current, project, disabled=busy_for_project)
    width_mode = {
        "dashboard": "wide",
        "data_input": "wide",
        "screening_settings": "compact",
        "screening": "standard",
        "bertopic": "wide",
        "pdf_extraction": "standard",
        "profile": "compact",
    }.get(current, "standard")
    ui.apply_page_width(width_mode)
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
    st.set_page_config(page_title="20260423 System Demo", page_icon="L", layout="wide")
    db.init_db()
    init_session()
    bootstrap_auth()
    ui.apply_global_styles()
    if ss.get(ss.CURRENT_USER):
        render_authenticated()
    else:
        render_auth()


if __name__ == "__main__":
    main()

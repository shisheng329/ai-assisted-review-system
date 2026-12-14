from __future__ import annotations

import json
import re
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Callable, Iterable

import streamlit as st
import streamlit.components.v1 as components

from app import session_state as ss
from app.services.i18n import t


BRAND = """
<span class="brand-mark" aria-hidden="true"></span>
<span class="brand-title">Literature Lab</span>
"""

STATUS_VARIANTS = {
    "success": "status-success",
    "warning": "status-warning",
    "error": "status-error",
    "info": "status-info",
    "neutral": "status-neutral",
}


def display_time(value: str) -> str:
    """Show project timestamps to the minute, keeping the source time zone."""
    return datetime.fromisoformat(value).strftime("%Y-%m-%d %H:%M %Z").strip()


def go_button(module: str, label: str, key: str, *, primary: bool = True, context: dict | None = None) -> None:
    """Switch workspaces through the same session state as the sidebar."""
    if st.button(
        label, key=key, type="primary" if primary else "secondary",
        use_container_width=True, disabled=ss.is_busy(),
    ):
        for name, value in (context or {}).items():
            ss.set_value(name, value)
        ss.set_value(ss.CURRENT_MODULE, module)
        st.rerun()


def grid_row(name: str, left: int = 7, *, align: str = "center"):
    """Two groups on the same twelve-column grid. CSS reflows by content width."""
    with st.container(key=f"grid_{left}_{name}"):
        return st.columns([left, 12 - left], vertical_alignment=align)


def action_bar():
    """Keep the actions in normal reading order and within reach on long pages."""
    return st.container(key="work_actions")


def switch_view(prefix: str, label: str, views: dict[str, str], *, disabled: bool = False) -> str:
    """Render only the current task. Keep history and management out of its tab order."""
    key = f"{prefix}_section"
    requested = st.session_state.pop(f"{prefix}_open_section", None)
    if requested in views:
        st.session_state[key] = requested
    with st.container(key="work_sections"):
        section = st.radio(
            label, list(views), format_func=views.__getitem__, horizontal=True,
            label_visibility="collapsed", key=key, disabled=disabled,
        )
    reading_context(prefix, section)
    return section


def _row_text(value: object) -> str:
    """Display imported text literally in Streamlit's Markdown button labels."""
    plain = " ".join(str(value).split())
    return re.sub(r"([\\\x60*_{}\[\]()#+.!$<>:~|=-])", r"\\\1", plain)


def record_browser(
    name: str, source_id: int, filters: tuple, count: int, hint: str,
    summary: Callable[[int], tuple[str, str, str]],
    render_detail: Callable[[int], None],
    render_table: Callable[[str, Callable[[], None]], None],
) -> None:
    """Share selection, paging and reading layout without changing the source records."""
    prefix = f"reader_{name}_{source_id}"
    state = st.session_state.setdefault(f"_{prefix}", {"layout": "default"})
    if state.get("filters") != filters:
        state.update(filters=filters, index=0, opened=False)
    index = max(0, min(state["index"], count - 1))
    page_size = 8
    first = index // page_size * page_size

    def select(target: int, action: str) -> None:
        state.update(index=target, opened=action in ("open", "move"))
        ss.set_value("_reader_event", action)

    def choose_layout() -> None:
        state.update(layout=st.session_state[f"{prefix}_layout"], opened=False)

    def toggle_table() -> None:
        value = "default" if state["layout"] == "table" else "table"
        state.update(layout=value, opened=False)
        st.session_state[f"{prefix}_layout"] = value

    def open_table_row() -> None:
        selected = st.session_state[f"{prefix}_table"].selection.rows
        if selected:
            toggle_table()
            select(selected[0], "open")

    layouts = ("default", "wide", "expand", "collapse", "table")
    with st.container(key="reader_tools"):
        info, options = st.columns([2, 1], vertical_alignment="center")
        info.caption(hint)
        with options.popover(t("reader_view"), use_container_width=True):
            st.radio(
                t("reader_view"), layouts, index=layouts.index(state["layout"]),
                key=f"{prefix}_layout", label_visibility="collapsed",
                format_func=lambda value: t(f"reader_{value}"), on_change=choose_layout,
            )
        options.button(
            t("reader_records" if state["layout"] == "table" else "reader_table"),
            key=f"reader_toggle_{name}", use_container_width=True, on_click=toggle_table,
        )
    layout = state["layout"]
    if layout == "table":
        render_table(f"{prefix}_table", open_table_row)
        return

    spans = {"default": 7, "wide": 8, "expand": 5, "collapse": 7}
    with st.container(key="reader_open" if state["opened"] else "reader_list"):
        listing, panel = grid_row("reader", spans[layout], align="top")
        with listing, st.container(key="reader_rows"):
            for i in range(first, min(first + page_size, count)):
                identifier, title, status = summary(i)
                label = f"**{_row_text(identifier or i + 1)}** *{_row_text(title or t('untitled_record'))}*"
                if status:
                    label += f" **{_row_text(status)}**"
                st.button(
                    label, key=f"{prefix}_row_{i}", use_container_width=True,
                    type="primary" if i == index else "secondary", on_click=select, args=(i, "open"),
                )
            if count > page_size:
                with st.container(key="reader_pages"):
                    prev, number, following = st.columns(3, vertical_alignment="center")
                    prev.button(t("reader_prev_page"), disabled=first == 0, use_container_width=True,
                                on_click=select, args=(first - page_size, "page"))
                    number.caption(f"{first // page_size + 1} / {(count - 1) // page_size + 1}")
                    following.button(t("reader_next_page"), disabled=first + page_size >= count,
                                     use_container_width=True, on_click=select, args=(first + page_size, "page"))
        if layout == "collapse" and not state["opened"]:
            return
        with panel, st.container(key="record_details", border=True):
            with st.container(key="reader_nav"):
                back, prev, following = st.columns(3)
                back.button(t("reader_return"), key="reader_back", use_container_width=True,
                            on_click=select, args=(index, "back"))
                prev.button(t("previous_record"), key="reader_previous", disabled=index == 0,
                            use_container_width=True, on_click=select, args=(index - 1, "move"))
                following.button(t("next_record"), key="reader_next", disabled=index + 1 >= count,
                                 use_container_width=True, on_click=select, args=(index + 1, "move"))
            st.caption(t("reader_item").format(index=index + 1, total=count))
            render_detail(index)


def focus_field(widget_key: str) -> None:
    """Request focus once the next render has mounted the field."""
    if re.fullmatch(r"[a-zA-Z0-9_-]+", widget_key):
        ss.set_value("_focus_field", widget_key)


def reading_context(*identity: object, shortcuts: bool = False) -> None:
    ss.set_value("_reading_context", identity)
    ss.set_value("_review_shortcuts", shortcuts)


def finish_workspace() -> None:
    # Only reset scroll on a genuine change of page, step or article. Typing,
    # autosave and opening supplementary sections must leave the reader in place.
    current = (ss.get(ss.CURRENT_PROJECT_ID), ss.get(ss.CURRENT_MODULE), ss.pop("_reading_context", ()))
    field = ss.pop("_focus_field", "")
    shortcuts = ss.pop("_review_shortcuts", False)
    reader = ss.pop("_reader_event", "")
    changed = current != ss.get("_last_workspace")
    ss.set_value("_last_workspace", current)
    if changed or field or reader:
        ss.set_value("_view_sequence", int(ss.get("_view_sequence", 0)) + 1)
    config = json.dumps(dict(
        reset=changed, field=field, reader=reader, shortcuts=shortcuts, sequence=ss.get("_view_sequence", 0),
    ))
    script = Path(__file__).with_name("workspace.js").read_text(encoding="utf-8")
    with st.container(key="workspace_events"):
        components.html(f"<script>const task = {config};\n{script}</script>", height=0, scrolling=False)


def page_header(title: str, subtitle: str = "") -> None:
    subtitle_html = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    st.html(
        f"""
        <section class="page-head">
          <div>
            <h1>{escape(title)}</h1>
            {subtitle_html}
          </div>
        </section>
        """
    )


def page_title(title: str, subtitle: str = "") -> None:
    page_header(title, subtitle)


def section_title(title: str, caption: str = "") -> None:
    caption_html = f"<span>{escape(caption)}</span>" if caption else ""
    st.html(
        f"""
        <div class="section-head">
          <h2>{escape(title)}</h2>
          {caption_html}
        </div>
        """
    )


def surface(title: str = "", body: str = "", tone: str = "default") -> None:
    title_html = f"<h3>{escape(title)}</h3>" if title else ""
    escaped_body = escape(body).replace("\n", "<br>")
    body_html = f"<p>{escaped_body}</p>" if body else ""
    st.html(
        f"""
        <section class="ui-surface surface-{escape(tone)}">
          {title_html}
          {body_html}
        </section>
        """
    )


def stat_card(label: str, value: object, note: str = "", accent: str = "green") -> None:
    note_html = f"<div class='stat-note'>{escape(str(note))}</div>" if note else ""
    st.html(
        f"""
        <div class="stat-card stat-{escape(accent)}">
          <div class="stat-label">{escape(label)}</div>
          <div class="stat-value">{escape(str(value))}</div>
          {note_html}
        </div>
        """
    )


def status_pill(label: str, active: bool = True, variant: str | None = None) -> str:
    if variant:
        class_name = STATUS_VARIANTS.get(variant, STATUS_VARIANTS["neutral"])
    else:
        class_name = "status-success" if active else "status-neutral"
    return f"<span class='status-pill {class_name}'>{escape(label)}</span>"


def inline_status(label: str, variant: str = "neutral") -> None:
    st.markdown(status_pill(label, variant=variant), unsafe_allow_html=True)


def render_context_status(
    api_label: str,
    api_ready: bool,
    data_source_label: str,
    data_source_name: str,
    data_source_ready: bool,
    prompt_label: str = "",
    prompt_name: str = "",
    prompt_ready: bool = False,
) -> None:
    items = [
        (api_label, api_ready, "success" if api_ready else "warning"),
        (
            f"{data_source_label}: {data_source_name}",
            data_source_ready,
            "info" if data_source_ready else "warning",
        ),
    ]
    if prompt_label:
        items.append(
            (
                f"{prompt_label}: {prompt_name}",
                prompt_ready,
                "success" if prompt_ready else "warning",
            )
        )
    values = "".join(status_pill(label, active=active, variant=variant) for label, active, variant in items)
    st.html(f'<div class="context-status">{values}</div>')


def empty_state(title: str, body: str = "") -> None:
    body_html = f"<p>{escape(body)}</p>" if body else ""
    st.html(
        f"""
        <div class="empty-state">
          <h3>{escape(title)}</h3>
          {body_html}
        </div>
        """
    )


def table_header(labels: Iterable[str]) -> None:
    cells = "".join(f"<span>{escape(label)}</span>" for label in labels)
    st.markdown(f"<div class='table-header'>{cells}</div>", unsafe_allow_html=True)


def cell(column, label: str, value: object) -> None:
    """Keep values paired with their column labels when records stack."""
    column.html(
        f'<div class="management-cell"><span>{escape(label)}</span>{escape(str(value))}</div>'
    )


def row_separator() -> None:
    st.html("<div class='row-separator'></div>")


def fixed_list_container(height: int = 280, hint: str = ""):
    if hint:
        st.caption(hint)
    container = st.container(height=height, border=True)
    with container:
        st.markdown("<span class='fixed-list-scroll-marker' aria-hidden='true'></span>", unsafe_allow_html=True)
    return container


def dataframe_column_config(columns: Iterable[object]) -> dict[str, object]:
    config: dict[str, object] = {}
    small_text = {
        "topic",
        "count",
        "record-id",
        "record_id",
        "publication year",
        "year",
        "status",
        "decision",
        "confidence",
    }
    medium_text = {
        "name",
        "title",
        "filename",
        "file_name",
        "item type",
        "provider",
        "model",
        "primary_reason_code",
    }
    large_text = {
        "representation",
        "representative_docs",
        "abstract",
        "author",
        "rationale",
        "reason",
        "error_message",
        "extracted_value",
    }
    for column in columns:
        name = str(column)
        normalized = name.strip().lower()
        is_dimension = normalized.startswith("d") and normalized[1:].isdigit()
        if normalized in small_text or is_dimension:
            config[name] = st.column_config.TextColumn(name, width="small")
        elif normalized in large_text:
            config[name] = st.column_config.TextColumn(name, width="large")
        elif normalized in medium_text:
            config[name] = st.column_config.TextColumn(name, width="medium")
    return config


def render_busy_banner(task_label: str, stage: str = "") -> None:
    detail = f"{task_label} - {stage}" if stage else task_label
    st.info(detail)


def upload_hint(title: str, body: str = "") -> None:
    body_html = f"<p>{escape(body)}</p>" if body else ""
    st.html(
        f"""
        <div class="upload-hint">
          <strong>{escape(title)}</strong>
          {body_html}
        </div>
        """
    )


def readonly_panel(title: str, body: str, height: int = 320) -> None:
    escaped_body = escape(body or "")
    st.html(
        f"""
        <section class="readonly-panel" style="height: {int(height)}px;">
          <div class="readonly-title">{escape(title)}</div>
          <pre>{escaped_body}</pre>
        </section>
        """
    )


def ai_result_panel(title: str, body: str, height: int = 220) -> None:
    escaped_title = escape(title)
    escaped_body = escape(body or "")
    components.html(
        f"""
        <section class="ai-result-panel">
          <div class="ai-result-title">{escaped_title}</div>
          <textarea readonly aria-label="{escaped_title}">{escaped_body}</textarea>
        </section>
        <style>
          html, body {{
            margin: 0;
            padding: 0;
            background: transparent;
            overflow: hidden;
            font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
          }}
          .ai-result-panel {{
            box-sizing: border-box;
            height: {int(height)}px;
            display: flex;
            flex-direction: column;
            border: 1px solid #d7dedb;
            background: #ffffff;
            border-radius: 6px;
            overflow: hidden;
          }}
          .ai-result-title {{
            flex: 0 0 auto;
            padding: 0.58rem 0.75rem;
            border-bottom: 1px solid #d7dedb;
            background: #f4f6f4;
            color: #294d41;
            font-weight: 600;
            font-size: 0.86rem;
          }}
          textarea {{
            flex: 1 1 auto;
            width: 100%;
            min-height: 0;
            box-sizing: border-box;
            overflow-y: auto;
            overflow-x: auto;
            resize: none;
            margin: 0;
            padding: 0.85rem;
            border: 0;
            outline: 0;
            background: #ffffff;
            color: #17211f;
            white-space: pre-wrap;
            overflow-wrap: anywhere;
            user-select: text;
            cursor: text;
            font-family: inherit;
            font-size: 15px;
            line-height: 1.7;
          }}
          textarea:focus {{
            box-shadow: inset 0 0 0 1px #20584b;
          }}
        </style>
        """,
        height=int(height) + 4,
        scrolling=False,
    )

def info_row(label: str, value: object, status_html: str = "") -> None:
    value_text = "" if value is None else str(value)
    st.html(
        f"""
        <div class="info-row">
          <span>{escape(label)}</span>
          <strong>{escape(value_text)}</strong>
          {status_html}
        </div>
        """
    )


def confirm_dialog(
    title: str,
    body: str,
    confirm_label: str,
    cancel_label: str,
    on_confirm,
    key: str,
) -> None:
    @st.dialog(title)
    def _dialog() -> None:
        st.write(body)
        cancel_col, confirm_col = st.columns(2)
        if cancel_col.button(cancel_label, key=f"{key}_cancel", use_container_width=True):
            st.session_state.pop(key, None)
            st.rerun()
        if confirm_col.button(confirm_label, key=f"{key}_confirm", type="primary", use_container_width=True):
            if on_confirm() is False:
                return
            st.session_state.pop(key, None)
            st.rerun()

    _dialog()


def apply_global_styles() -> None:
    styles = Path(__file__).with_name("styles.css").read_text(encoding="utf-8")
    st.html(f"<style>{styles}</style>")

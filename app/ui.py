from __future__ import annotations

from html import escape
from typing import Iterable

import streamlit as st
import streamlit.components.v1 as components


STATUS_VARIANTS = {
    "success": "status-success",
    "warning": "status-warning",
    "error": "status-error",
    "info": "status-info",
    "neutral": "status-neutral",
}


def page_header(title: str, subtitle: str = "") -> None:
    subtitle_html = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    st.markdown(
        f"""
        <section class="page-head">
          <div>
            <h1>{escape(title)}</h1>
            {subtitle_html}
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def page_title(title: str, subtitle: str = "") -> None:
    page_header(title, subtitle)


def section_title(title: str, caption: str = "") -> None:
    caption_html = f"<span>{escape(caption)}</span>" if caption else ""
    st.markdown(
        f"""
        <div class="section-head">
          <h2>{escape(title)}</h2>
          {caption_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def surface(title: str = "", body: str = "", tone: str = "default") -> None:
    title_html = f"<h3>{escape(title)}</h3>" if title else ""
    escaped_body = escape(body).replace("\n", "<br>")
    body_html = f"<p>{escaped_body}</p>" if body else ""
    st.markdown(
        f"""
        <section class="ui-surface surface-{escape(tone)}">
          {title_html}
          {body_html}
        </section>
        """,
        unsafe_allow_html=True,
    )


def stat_card(label: str, value: object, note: str = "", accent: str = "green") -> None:
    note_html = f"<div class='stat-note'>{escape(str(note))}</div>" if note else ""
    st.markdown(
        f"""
        <div class="stat-card stat-{escape(accent)}">
          <div class="stat-label">{escape(label)}</div>
          <div class="stat-value">{escape(str(value))}</div>
          {note_html}
        </div>
        """,
        unsafe_allow_html=True,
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
    columns = st.columns(len(items))
    for column, (label, active, variant) in zip(columns, items):
        column.markdown(status_pill(label, active=active, variant=variant), unsafe_allow_html=True)


def apply_page_width(mode: str = "standard") -> None:
    widths = {"compact": "1160px", "standard": "1280px", "wide": "1420px"}
    max_width = widths.get(mode, widths["standard"])
    st.markdown(
        f"""
        <style>
        .block-container {{
            max-width: {max_width} !important;
            width: min(100%, {max_width}) !important;
            margin-inline: auto !important;
            padding-inline: clamp(1rem, 2.2vw, 2rem) !important;
        }}
        @media (max-width: 760px) {{
            .block-container {{
                width: 100% !important;
                max-width: 100% !important;
                padding-inline: 0.75rem !important;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def empty_state(title: str, body: str = "") -> None:
    body_html = f"<p>{escape(body)}</p>" if body else ""
    st.markdown(
        f"""
        <div class="empty-state">
          <div class="empty-mark">L</div>
          <h3>{escape(title)}</h3>
          {body_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def table_header(labels: Iterable[str]) -> None:
    cells = "".join(f"<span>{escape(label)}</span>" for label in labels)
    st.markdown(f"<div class='table-header'>{cells}</div>", unsafe_allow_html=True)


def row_separator() -> None:
    st.markdown("<div class='row-separator'></div>", unsafe_allow_html=True)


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
    st.markdown(
        f"""
        <div class="upload-hint">
          <strong>{escape(title)}</strong>
          {body_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def readonly_panel(title: str, body: str, height: int = 320) -> None:
    escaped_body = escape(body or "")
    st.markdown(
        f"""
        <section class="readonly-panel" style="height: {int(height)}px;">
          <div class="readonly-title">{escape(title)}</div>
          <pre>{escaped_body}</pre>
        </section>
        """,
        unsafe_allow_html=True,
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
            font-family: "Microsoft YaHei", "Segoe UI", system-ui, sans-serif;
          }}
          .ai-result-panel {{
            box-sizing: border-box;
            height: {int(height)}px;
            display: flex;
            flex-direction: column;
            border: 1px solid #d7e3df;
            background: #ffffff;
            border-radius: 10px;
            overflow: hidden;
          }}
          .ai-result-title {{
            flex: 0 0 auto;
            padding: 0.58rem 0.75rem;
            border-bottom: 1px solid #d7e3df;
            background: #eef8f4;
            color: #087b69;
            font-weight: 760;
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
            font-family: Consolas, "Microsoft YaHei", monospace;
            font-size: 13.5px;
            line-height: 1.62;
          }}
          textarea:focus {{
            box-shadow: inset 0 0 0 1px rgba(16, 163, 127, 0.28);
          }}
        </style>
        """,
        height=int(height) + 4,
        scrolling=False,
    )

def info_row(label: str, value: object, status_html: str = "") -> None:
    value_text = "" if value is None else str(value)
    st.markdown(
        f"""
        <div class="info-row">
          <span>{escape(label)}</span>
          <strong>{escape(value_text)}</strong>
          {status_html}
        </div>
        """,
        unsafe_allow_html=True,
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
    st.markdown(
        """
        <style>
        :root {
            --app-accent: #0f9f8a;
            --app-accent-dark: #0b7568;
            --app-accent-soft: #dff7f0;
            --app-accent-wash: #f1fbf8;
            --app-info: #2f6fda;
            --app-warning: #b7791f;
            --app-warning-soft: #fff7df;
            --app-error: #c2413d;
            --app-error-soft: #fff0ef;
            --app-bg: #f5f7f6;
            --app-bg-pattern: rgba(15, 159, 138, 0.04);
            --app-surface: #ffffff;
            --app-surface-muted: #f8faf9;
            --app-text: #17211f;
            --app-subtle: #53635f;
            --app-muted: #71817c;
            --app-border: #dde6e2;
            --app-border-strong: #c8d5d0;
            --app-shadow: 0 18px 42px rgba(28, 64, 56, 0.08);
            --app-shadow-soft: 0 8px 22px rgba(28, 64, 56, 0.055);
            --radius-sm: 6px;
            --radius-md: 8px;
            --radius-lg: 12px;
            --font-sans: "Microsoft YaHei", "Source Han Sans SC", "Segoe UI", system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
            --font-mono: "Cascadia Mono", "SFMono-Regular", Consolas, ui-monospace, monospace;
        }
        @media (prefers-reduced-motion: no-preference) {
            html { scroll-behavior: smooth; }
        }
        .stApp {
            color: var(--app-text);
            background:
                radial-gradient(circle at 12% 8%, rgba(15, 159, 138, 0.08), transparent 28rem),
                linear-gradient(180deg, #f8faf9 0%, var(--app-bg) 42%, #f2f5f3 100%);
            font-family: var(--font-sans);
            font-variant-numeric: tabular-nums;
        }
        .stApp::before {
            content: "";
            position: fixed;
            inset: 0;
            pointer-events: none;
            opacity: 0.45;
            background-image:
                linear-gradient(var(--app-bg-pattern) 1px, transparent 1px),
                linear-gradient(90deg, var(--app-bg-pattern) 1px, transparent 1px);
            background-size: 28px 28px;
            z-index: 0;
        }
        header[data-testid="stHeader"] { background: transparent; height: 0; }
        .block-container {
            padding-top: 1rem !important;
            padding-left: 1.1rem !important;
            padding-right: 1.1rem !important;
            max-width: 1480px;
        }
        .fixed-list-scroll-marker {
            display: none;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.fixed-list-scroll-marker) {
            min-width: 0;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.fixed-list-scroll-marker) * {
            scrollbar-width: thin;
            scrollbar-color: #aebbb7 transparent;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.fixed-list-scroll-marker) *::-webkit-scrollbar {
            width: 8px;
            height: 8px;
        }
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.fixed-list-scroll-marker) *::-webkit-scrollbar-thumb {
            background: #aebbb7;
            border-radius: 8px;
        }
        section[data-testid="stSidebar"] {
            background: rgba(255, 255, 255, 0.94);
            border-right: 1px solid var(--app-border);
            box-shadow: 12px 0 34px rgba(28, 64, 56, 0.055);
            min-width: 224px !important;
            width: 224px !important;
            max-width: 224px !important;
        }
        section[data-testid="stSidebar"] > div {
            padding: 1.05rem 0.72rem 1rem;
            width: 224px !important;
        }
        .brand-block {
            display: flex;
            align-items: center;
            gap: 0.6rem;
            padding: 0.05rem 0.15rem 0.9rem;
            margin-bottom: 0.2rem;
        }
        .brand-mark,
        .empty-mark {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 1.85rem;
            height: 1.85rem;
            border-radius: var(--radius-md);
            background: linear-gradient(145deg, var(--app-accent), #13b69d);
            color: #ffffff;
            font-weight: 800;
            box-shadow: 0 8px 18px rgba(15, 159, 138, 0.22);
        }
        .brand-title {
            color: var(--app-text);
            font-size: 1.02rem;
            font-weight: 800;
            letter-spacing: 0;
            white-space: nowrap;
        }
        .brand-compact { padding-bottom: 0; margin-bottom: 0; }
        .sidebar-caption {
            color: var(--app-muted);
            font-size: 0.72rem;
            line-height: 1.35;
            margin: 0 0 0.6rem;
        }
        section[data-testid="stSidebar"] [data-testid="stButton"] button {
            width: 100%;
            justify-content: flex-start;
            border: 0;
            border-radius: var(--radius-md);
            color: #33423f;
            background: transparent;
            min-height: 2.08rem;
            padding: 0.38rem 0.62rem;
            font-weight: 600;
            box-shadow: none;
            line-height: 1.15;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            transition: background 180ms ease, color 180ms ease, transform 180ms ease;
        }
        section[data-testid="stSidebar"] [data-testid="stButton"] button:hover {
            color: var(--app-accent-dark);
            background: var(--app-accent-wash);
            transform: translateX(1px);
        }
        .nav-active {
            display: flex;
            align-items: center;
            gap: 0.45rem;
            min-height: 2.08rem;
            padding: 0 0.55rem;
            margin: 0.12rem 0;
            border-radius: var(--radius-md);
            background: var(--app-accent-soft);
            color: var(--app-accent-dark);
            border-left: 3px solid var(--app-accent);
            font-weight: 750;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .nav-mark {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 1.12rem;
            height: 1.12rem;
            border-radius: var(--radius-sm);
            background: rgba(15, 159, 138, 0.13);
            font-size: 0.7rem;
            font-weight: 800;
            flex: 0 0 auto;
        }
        .shell-title h1,
        .page-head h1 {
            margin: 0;
            color: var(--app-text);
            font-size: clamp(1.35rem, 1.1rem + 0.7vw, 1.85rem);
            line-height: 1.18;
            font-weight: 820;
            letter-spacing: 0;
            text-wrap: balance;
        }
        .shell-title p,
        .page-head p {
            margin: 0.28rem 0 0;
            color: var(--app-muted);
            font-size: 0.9rem;
            line-height: 1.55;
            max-width: 68ch;
        }
        .page-head { margin: 0 0 1rem; }
        .section-head {
            display: flex;
            align-items: baseline;
            justify-content: space-between;
            gap: 1rem;
            margin: 1.15rem 0 0.5rem;
        }
        .section-head h2 {
            margin: 0;
            color: var(--app-text);
            font-size: 1.02rem;
            line-height: 1.25;
            font-weight: 760;
            letter-spacing: 0;
        }
        .section-head span {
            color: var(--app-muted);
            font-size: 0.82rem;
            line-height: 1.4;
        }
        .ui-surface,
        .hero-card,
        .stat-card,
        div[data-testid="stForm"],
        div[data-testid="stExpander"] {
            background: rgba(255, 255, 255, 0.96);
            border: 1px solid var(--app-border);
            border-radius: var(--radius-lg);
            box-shadow: var(--app-shadow-soft);
        }
        .ui-surface {
            padding: 1rem 1.05rem;
            margin: 0.55rem 0 0.85rem;
        }
        .ui-surface h3,
        .hero-card h2,
        .empty-state h3 {
            margin: 0 0 0.42rem;
            color: var(--app-text);
            font-size: 1.02rem;
            line-height: 1.35;
            font-weight: 760;
            letter-spacing: 0;
        }
        .ui-surface p,
        .hero-card p,
        .empty-state p {
            margin: 0;
            color: var(--app-subtle);
            line-height: 1.7;
            max-width: 72ch;
        }
        .surface-info { border-color: rgba(47, 111, 218, 0.22); background: #f5f8ff; }
        .surface-warning { border-color: rgba(183, 121, 31, 0.22); background: var(--app-warning-soft); }
        .hero-card {
            padding: 1.15rem 1.25rem;
            margin-bottom: 1rem;
        }
        .hero-card h2 { font-size: 1.08rem; }
        .auth-site-header {
            position: sticky;
            top: 0;
            z-index: 40;
            padding: 0.55rem 0;
            background: rgba(248, 250, 249, 0.98);
            border-bottom: 1px solid rgba(200, 213, 208, 0.72);
        }
        .auth-header-inner {
            display: grid;
            grid-template-columns: minmax(280px, 1fr) auto minmax(280px, 1fr);
            align-items: center;
            gap: 1.25rem;
            width: 100%;
            min-width: 0;
        }
        .auth-brand-link {
            display: inline-flex;
            align-items: center;
            justify-self: start;
            gap: 0.6rem;
            min-width: 0;
            color: var(--app-text) !important;
            text-decoration: none !important;
        }
        .auth-brand-link:hover .brand-title,
        .auth-brand-link:focus-visible .brand-title {
            color: var(--app-accent-dark);
        }
        .auth-brand-link:focus-visible,
        .auth-page-nav a:focus-visible,
        .auth-actions a:focus-visible {
            outline: 2px solid rgba(15, 159, 138, 0.28);
            outline-offset: 3px;
            border-radius: var(--radius-sm);
        }
        .auth-page-nav {
            display: flex;
            align-items: center;
            justify-self: center;
            gap: 1.1rem;
            min-width: 0;
        }
        .auth-page-nav a {
            color: var(--app-subtle);
            font-size: 0.82rem;
            font-weight: 650;
            text-decoration: none;
            white-space: nowrap;
        }
        .auth-page-nav a:hover {
            color: var(--app-accent-dark);
            text-decoration: underline;
            text-underline-offset: 0.28rem;
        }
        .auth-actions {
            display: flex;
            align-items: center;
            justify-self: end;
            justify-content: flex-end;
            gap: 0.55rem;
            min-width: 0;
        }
        .auth-language-links {
            display: inline-flex;
            align-items: center;
            gap: 0.28rem;
            margin-right: 0.25rem;
            white-space: nowrap;
        }
        .auth-language-links a,
        .auth-action-link {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            min-height: 2.26rem;
            padding: 0.4rem 0.76rem;
            color: var(--app-subtle) !important;
            border: 1px solid transparent;
            border-radius: var(--radius-md);
            font-size: 0.86rem;
            font-weight: 650;
            line-height: 1.2;
            text-decoration: none !important;
            white-space: nowrap;
        }
        .auth-language-links a.is-active {
            color: var(--app-accent-dark) !important;
            background: var(--app-accent-soft);
            border-color: rgba(15, 159, 138, 0.18);
        }
        .auth-action-link {
            min-width: 5.4rem;
            color: var(--app-text) !important;
            background: rgba(255, 255, 255, 0.86);
            border-color: var(--app-border-strong);
        }
        .auth-action-link:hover,
        .auth-language-links a:hover {
            color: var(--app-accent-dark) !important;
            background: var(--app-accent-wash);
            border-color: rgba(15, 159, 138, 0.28);
        }
        .home-anchor,
        .home-section-heading,
        .home-final-cta {
            scroll-margin-top: 5.8rem;
        }
        .home-anchor {
            height: 0;
        }
        .home-hero-copy {
            min-width: 0;
            padding: clamp(1.9rem, 3.6vw, 3rem) 0 clamp(1rem, 2vw, 1.6rem);
        }
        .home-hero-copy .kicker {
            margin: 0 0 0.65rem;
            color: var(--app-accent-dark);
            font-size: 0.84rem;
            font-weight: 800;
        }
        .home-hero-copy h1 {
            max-width: 23ch;
            margin: 0 0 0.86rem;
            color: var(--app-text);
            font-size: clamp(2.15rem, 3.55vw, 3.45rem);
            line-height: 1.12;
            font-weight: 850;
            letter-spacing: 0;
            text-wrap: balance;
            overflow-wrap: anywhere;
        }
        .home-hero-intro {
            max-width: 64ch;
            margin: 0;
            color: var(--app-subtle);
            font-size: clamp(0.94rem, 1.05vw, 1.04rem);
            line-height: 1.68;
        }
        .home-boundary-note {
            max-width: 64ch;
            margin: 0.82rem 0 0;
            padding-left: 0.75rem;
            color: #3e514c;
            font-size: 0.84rem;
            line-height: 1.55;
            border-left: 3px solid var(--app-accent);
        }
        .home-link-button {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 100%;
            min-height: 2.42rem;
            padding: 0.45rem 0.85rem;
            color: var(--app-text) !important;
            background: rgba(255, 255, 255, 0.86);
            border: 1px solid var(--app-border-strong);
            border-radius: var(--radius-md);
            font-size: 0.9rem;
            font-weight: 680;
            line-height: 1.2;
            text-align: center;
            text-decoration: none !important;
        }
        .home-link-button:hover,
        .home-link-button:focus-visible {
            color: var(--app-accent-dark) !important;
            background: var(--app-accent-wash);
            border-color: rgba(15, 159, 138, 0.38);
            outline: 2px solid rgba(15, 159, 138, 0.2);
            outline-offset: 2px;
        }
        .home-result-example {
            min-width: 0;
            margin: clamp(1.9rem, 3.6vw, 3rem) 0 1rem;
            padding: 1rem;
            background: rgba(255, 255, 255, 0.96);
            border: 1px solid var(--app-border);
            border-radius: var(--radius-md);
            box-shadow: var(--app-shadow);
        }
        .home-example-head {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 0.85rem;
            min-width: 0;
            padding-bottom: 0.72rem;
            border-bottom: 1px solid var(--app-border);
        }
        .home-example-head span,
        .home-example-head strong {
            color: var(--app-accent-dark);
            font-size: 0.7rem;
            font-weight: 780;
        }
        .home-example-head strong {
            flex: 0 0 auto;
            padding: 0.2rem 0.38rem;
            color: var(--app-muted);
            background: var(--app-surface-muted);
            border: 1px solid var(--app-border);
            border-radius: var(--radius-sm);
            white-space: nowrap;
        }
        .home-example-head h2 {
            margin: 0.18rem 0 0;
            color: var(--app-text);
            font-size: 0.98rem;
            line-height: 1.3;
        }
        .home-paper-title {
            margin: 0.8rem 0;
            color: var(--app-text);
            font-size: 0.96rem;
            font-weight: 720;
            line-height: 1.45;
            overflow-wrap: anywhere;
        }
        .home-result-example dl {
            margin: 0;
        }
        .home-result-example dl > div {
            display: grid;
            grid-template-columns: minmax(5.2rem, 0.3fr) minmax(0, 1fr);
            gap: 0.65rem;
            padding: 0.55rem 0;
            border-top: 1px solid rgba(221, 230, 226, 0.72);
        }
        .home-result-example dt {
            color: var(--app-muted);
            font-size: 0.76rem;
            font-weight: 700;
        }
        .home-result-example dd {
            margin: 0;
            color: var(--app-subtle);
            font-size: 0.8rem;
            line-height: 1.5;
            overflow-wrap: anywhere;
        }
        .home-decision-maybe {
            display: inline-flex;
            padding: 0.14rem 0.45rem;
            color: #8b5c12;
            background: var(--app-warning-soft);
            border: 1px solid rgba(183, 121, 31, 0.22);
            border-radius: var(--radius-sm);
            font-weight: 760;
        }
        .home-human-review {
            padding-top: 0.72rem;
            border-top: 1px solid var(--app-border);
        }
        .home-human-review > span {
            display: block;
            margin-bottom: 0.45rem;
            color: var(--app-text);
            font-size: 0.76rem;
            font-weight: 720;
        }
        .home-human-review > div {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 0.4rem;
        }
        .home-human-review > div span {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            min-height: 1.9rem;
            color: var(--app-muted);
            background: var(--app-surface-muted);
            border: 1px solid var(--app-border);
            border-radius: var(--radius-sm);
            font-size: 0.78rem;
            font-weight: 650;
        }
        .home-human-review > div span.is-selected {
            color: #8b5c12;
            background: var(--app-warning-soft);
            border-color: rgba(183, 121, 31, 0.28);
        }
        .home-human-review small {
            display: block;
            margin-top: 0.42rem;
            color: var(--app-muted);
            font-size: 0.68rem;
            line-height: 1.35;
        }
        .home-section-heading {
            padding-top: clamp(2.7rem, 5vw, 4rem);
            min-width: 0;
        }
        .home-section-heading p,
        .home-final-cta p {
            margin: 0 0 0.38rem;
            color: var(--app-accent-dark);
            font-size: 0.76rem;
            font-weight: 800;
        }
        .home-section-heading h2,
        .home-final-cta h2 {
            max-width: 34ch;
            margin: 0;
            color: var(--app-text);
            font-size: clamp(1.35rem, 2vw, 1.9rem);
            line-height: 1.22;
            font-weight: 820;
            letter-spacing: 0;
            text-wrap: balance;
            overflow-wrap: anywhere;
        }
        .home-section-heading > span,
        .home-final-cta > span {
            display: block;
            max-width: 72ch;
            margin-top: 0.55rem;
            color: var(--app-subtle);
            font-size: 0.9rem;
            line-height: 1.62;
            overflow-wrap: anywhere;
        }
        .home-section-heading + div [data-testid="column"],
        .home-section-heading + div [data-testid="stVerticalBlock"],
        .home-section-heading + div [data-testid="stVerticalBlockBorderWrapper"] {
            min-width: 0;
        }
        .home-section-heading + div [data-testid="stVerticalBlockBorderWrapper"] {
            height: auto !important;
            min-height: 0 !important;
            background: rgba(255, 255, 255, 0.9);
            box-shadow: var(--app-shadow-soft);
        }
        .home-section-heading + div [data-testid="stMarkdownContainer"] h3 {
            margin: 0.35rem 0 0.3rem;
            color: var(--app-text);
            font-size: 0.94rem;
            line-height: 1.35;
            font-weight: 760;
            overflow-wrap: anywhere;
        }
        .home-section-heading + div [data-testid="stCaptionContainer"] {
            color: var(--app-accent-dark);
            font-family: var(--font-mono);
            font-size: 0.72rem;
            font-weight: 760;
        }
        .home-section-heading + div [data-testid="stMarkdownContainer"] p {
            margin: 0;
            color: var(--app-subtle);
            font-size: 0.8rem;
            line-height: 1.62;
            overflow-wrap: anywhere;
        }
        .home-final-cta {
            display: grid;
            grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.1fr);
            gap: 1.5rem;
            align-items: end;
            margin-top: clamp(2.8rem, 5.6vw, 4.6rem);
            padding: 1.3rem 0 0.8rem;
            border-top: 1px solid var(--app-border-strong);
        }
        .home-final-cta > span {
            margin: 0;
        }
        .product-tour-intro {
            margin: 0 0 0.8rem;
            color: var(--app-subtle);
            line-height: 1.6;
        }
        .product-tour-dialog {
            max-height: min(68vh, 34rem);
            overflow-y: auto;
            padding-right: 0.25rem;
        }
        .product-tour-dialog ol {
            display: grid;
            gap: 0.55rem;
            margin: 0;
            padding: 0;
            list-style: none;
        }
        .product-tour-dialog li {
            display: grid;
            grid-template-columns: 1.8rem minmax(0, 1fr);
            gap: 0.65rem;
            padding: 0.65rem;
            background: var(--app-surface-muted);
            border: 1px solid var(--app-border);
            border-radius: var(--radius-md);
        }
        .product-tour-dialog li > span {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 1.65rem;
            height: 1.65rem;
            color: #ffffff;
            background: var(--app-accent);
            border-radius: 50%;
            font-size: 0.72rem;
            font-weight: 800;
        }
        .product-tour-dialog strong {
            color: var(--app-text);
            font-size: 0.88rem;
        }
        .product-tour-dialog li p {
            margin: 0.18rem 0 0;
            color: var(--app-subtle);
            font-size: 0.78rem;
            line-height: 1.5;
        }
        @media (max-width: 1200px) {
            .auth-header-inner {
                grid-template-columns: minmax(0, 1fr) auto;
            }
            .auth-page-nav {
                display: none;
            }
        }
        @media (max-width: 820px) {
            .auth-header-inner {
                grid-template-columns: 1fr;
                gap: 0.55rem;
            }
            .auth-actions {
                justify-self: start;
                flex-wrap: wrap;
            }
            .home-final-cta {
                grid-template-columns: 1fr;
                gap: 0.75rem;
            }
        }
        @media (max-width: 760px) {
            .brand-title {
                white-space: normal;
            }
            .home-hero-copy {
                padding-top: 1.45rem;
            }
            .home-hero-copy h1 {
                max-width: 100%;
                font-size: clamp(1.72rem, 7.4vw, 2.35rem);
                line-height: 1.14;
            }
            .home-result-example {
                margin-top: 0.65rem;
            }
            .home-section-heading {
                padding-top: 2.4rem;
            }
        }
        @media (max-width: 420px) {
            .auth-actions {
                gap: 0.35rem;
            }
            .auth-language-links a,
            .auth-action-link {
                min-height: 2.12rem;
                padding: 0.34rem 0.5rem;
                font-size: 0.8rem;
            }
            .auth-action-link {
                min-width: 4.4rem;
            }
            .home-result-example dl > div {
                grid-template-columns: 1fr;
                gap: 0.2rem;
            }
            .home-human-review > div {
                grid-template-columns: 1fr;
            }
        }
        .stat-card {
            padding: 1rem;
            min-height: 7rem;
        }
        .stat-label {
            color: var(--app-muted);
            font-size: 0.82rem;
            font-weight: 650;
        }
        .stat-value {
            margin-top: 0.36rem;
            color: var(--app-text);
            font-size: 1.72rem;
            line-height: 1.1;
            font-weight: 820;
            font-variant-numeric: tabular-nums;
        }
        .stat-note {
            margin-top: 0.45rem;
            color: var(--app-muted);
            font-size: 0.78rem;
            line-height: 1.45;
        }
        .empty-state {
            border: 1px dashed var(--app-border-strong);
            border-radius: var(--radius-lg);
            background: rgba(255, 255, 255, 0.72);
            padding: 1.2rem;
            margin: 0.7rem 0 1rem;
        }
        .empty-mark {
            width: 2rem;
            height: 2rem;
            margin-bottom: 0.68rem;
        }
        .status-pill {
            display: inline-flex;
            align-items: center;
            min-height: 1.45rem;
            padding: 0 0.55rem;
            border-radius: var(--radius-sm);
            font-size: 0.78rem;
            font-weight: 720;
            border: 1px solid transparent;
        }
        .status-success { color: #087461; background: var(--app-accent-soft); border-color: rgba(15,159,138,0.18); }
        .status-info { color: #2459b8; background: #eaf1ff; border-color: rgba(47,111,218,0.18); }
        .status-warning { color: #915f17; background: var(--app-warning-soft); border-color: rgba(183,121,31,0.18); }
        .status-error { color: var(--app-error); background: var(--app-error-soft); border-color: rgba(194,65,61,0.18); }
        .status-neutral { color: #53635f; background: #edf2f0; border-color: var(--app-border); }
        .table-header {
            display: grid;
            grid-auto-flow: column;
            grid-auto-columns: minmax(0, 1fr);
            gap: 0.75rem;
            padding: 0.5rem 0.65rem;
            margin: 0.35rem 0 0.15rem;
            color: var(--app-muted);
            font-size: 0.78rem;
            font-weight: 720;
            border-bottom: 1px solid var(--app-border);
        }
        .row-separator {
            height: 1px;
            background: var(--app-border);
            margin: 0.42rem 0;
        }
        .info-row {
            display: grid;
            grid-template-columns: minmax(5.5rem, 0.34fr) minmax(0, 1fr) auto;
            align-items: center;
            gap: 0.55rem;
            padding: 0.5rem 0;
            border-bottom: 1px solid rgba(221, 230, 226, 0.7);
        }
        .info-row:last-child { border-bottom: 0; }
        .info-row span {
            color: var(--app-muted);
            font-size: 0.84rem;
        }
        .info-row strong {
            color: var(--app-text);
            font-size: 0.92rem;
            font-weight: 680;
            overflow-wrap: anywhere;
        }
        .upload-hint {
            border: 1px solid rgba(15, 159, 138, 0.18);
            background: rgba(241, 251, 248, 0.82);
            border-radius: var(--radius-md);
            padding: 0.72rem 0.82rem;
            margin: 0.35rem 0 0.5rem;
            color: var(--app-text);
        }
        .upload-hint strong {
            display: block;
            font-size: 0.9rem;
            margin-bottom: 0.18rem;
        }
        .upload-hint p {
            margin: 0;
            color: var(--app-subtle);
            font-size: 0.82rem;
            line-height: 1.55;
        }
        div[data-testid="stFileUploader"] section {
            background: rgba(255, 255, 255, 0.68) !important;
            border-color: rgba(15, 159, 138, 0.22) !important;
        }
        div[data-testid="stFileUploader"] small,
        div[data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] span {
            color: var(--app-muted) !important;
            font-size: 0.74rem !important;
        }
        .readonly-panel {
            border: 1px solid var(--app-border);
            background: #ffffff;
            border-radius: var(--radius-lg);
            box-shadow: var(--app-shadow-soft);
            overflow: hidden;
            margin: 0.45rem 0 0.9rem;
        }
        .readonly-title {
            padding: 0.58rem 0.75rem;
            border-bottom: 1px solid var(--app-border);
            background: var(--app-accent-wash);
            color: var(--app-accent-dark);
            font-weight: 760;
            font-size: 0.86rem;
        }
        .readonly-panel pre {
            height: calc(100% - 2.45rem);
            overflow: auto;
            margin: 0;
            padding: 0.85rem;
            background: #ffffff;
            color: var(--app-text);
            white-space: pre-wrap;
            overflow-wrap: anywhere;
            font-family: var(--font-mono);
            font-size: 0.82rem;
            line-height: 1.6;
        }
        div[data-testid="stMetric"] {
            background: rgba(255,255,255,0.94);
            border: 1px solid var(--app-border);
            border-radius: var(--radius-lg) !important;
            padding: 0.85rem 0.95rem;
            box-shadow: var(--app-shadow-soft);
        }
        div[data-testid="stDataFrame"],
        div[data-testid="stPlotlyChart"],
        div[data-testid="stFileUploader"],
        div[data-testid="stAlert"] {
            border-radius: var(--radius-lg) !important;
        }
        div[data-testid="stDataFrame"],
        div[data-testid="stPlotlyChart"] {
            overflow: hidden;
            border: 1px solid var(--app-border);
            background: var(--app-surface);
            box-shadow: var(--app-shadow-soft);
        }
        div[data-testid="stForm"],
        div[data-testid="stExpander"] {
            overflow: hidden;
        }
        div[data-testid="stTextInput"] input,
        div[data-testid="stTextArea"] textarea,
        div[data-baseweb="select"] > div,
        div[data-testid="stNumberInput"] input {
            border-radius: var(--radius-md) !important;
            border-color: var(--app-border) !important;
            background-color: #f9fbfa !important;
            transition: border-color 180ms ease, box-shadow 180ms ease, background 180ms ease;
        }
        div[data-testid="stTextInput"] input:focus,
        div[data-testid="stTextArea"] textarea:focus,
        div[data-testid="stNumberInput"] input:focus {
            border-color: var(--app-accent) !important;
            box-shadow: 0 0 0 3px rgba(15, 159, 138, 0.14) !important;
            background-color: #ffffff !important;
        }
        [data-testid="stButton"] button,
        [data-testid="stDownloadButton"] button,
        [data-testid="stFormSubmitButton"] button {
            border-radius: var(--radius-md);
            border: 1px solid var(--app-border);
            font-weight: 680;
            min-height: 2.42rem;
            line-height: 1.15;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            transition: transform 160ms ease, background 180ms ease, border-color 180ms ease, box-shadow 180ms ease;
            box-shadow: none;
        }
        [data-testid="stButton"] button:hover,
        [data-testid="stDownloadButton"] button:hover,
        [data-testid="stFormSubmitButton"] button:hover {
            border-color: rgba(15, 159, 138, 0.42);
            background: var(--app-accent-wash);
            transform: translateY(-1px);
            box-shadow: 0 7px 18px rgba(28, 64, 56, 0.07);
        }
        [data-testid="stButton"] button:active,
        [data-testid="stDownloadButton"] button:active,
        [data-testid="stFormSubmitButton"] button:active {
            transform: translateY(0) scale(0.99);
        }
        [data-testid="stButton"] button:focus,
        [data-testid="stDownloadButton"] button:focus,
        [data-testid="stFormSubmitButton"] button:focus {
            box-shadow: 0 0 0 3px rgba(15, 159, 138, 0.18) !important;
            border-color: var(--app-accent) !important;
        }
        [data-testid="stButton"] button *,
        [data-testid="stDownloadButton"] button *,
        [data-testid="stFormSubmitButton"] button * {
            white-space: nowrap !important;
            overflow: hidden;
            text-overflow: ellipsis;
            line-height: 1.15;
        }
        [data-testid="stButton"] button p,
        [data-testid="stDownloadButton"] button p,
        [data-testid="stFormSubmitButton"] button p { margin: 0; }
        [data-testid="stButton"] button[kind="primary"],
        [data-testid="stFormSubmitButton"] button[kind="primary"] {
            background: var(--app-accent);
            border-color: var(--app-accent);
            color: #ffffff;
        }
        [data-testid="stButton"] button[kind="primary"]:hover,
        [data-testid="stFormSubmitButton"] button[kind="primary"]:hover {
            background: var(--app-accent-dark);
            border-color: var(--app-accent-dark);
        }
        [data-testid="stAlert"] {
            border: 1px solid var(--app-border);
            box-shadow: none;
        }
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stCaptionContainer"] p {
            line-height: 1.65;
        }
        code, pre, textarea {
            font-family: var(--font-mono);
        }

        .dashboard-kpi {
            min-height: 9.4rem;
            padding: 0.95rem 1rem;
            border: 1px solid var(--app-border);
            border-radius: var(--radius-lg);
            background: rgba(255, 255, 255, 0.92);
            box-shadow: var(--app-shadow-soft);
        }
        .dashboard-kpi-label {
            color: var(--app-muted);
            font-size: 0.82rem;
            font-weight: 700;
            margin-bottom: 0.45rem;
        }
        .dashboard-kpi-value {
            color: var(--app-text);
            font-size: clamp(1.55rem, 1.1rem + 1vw, 2.15rem);
            line-height: 1.05;
            font-weight: 840;
            margin-bottom: 0.55rem;
        }
        .dashboard-kpi-note {
            color: var(--app-muted);
            font-size: 0.78rem;
            line-height: 1.45;
        }
        .dashboard-mini-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0.55rem;
            margin-top: 0.7rem;
        }
        .dashboard-mini-stat {
            padding: 0.62rem 0.7rem;
            border-radius: var(--radius-md);
            background: var(--app-surface-muted);
            border: 1px solid var(--app-border);
        }
        .dashboard-mini-stat span {
            display: block;
            color: var(--app-muted);
            font-size: 0.72rem;
            margin-bottom: 0.22rem;
        }
        .dashboard-mini-stat strong {
            display: block;
            color: var(--app-text);
            font-size: 1.1rem;
            line-height: 1.1;
        }
        .dashboard-card-title {
            margin: 0 0 0.35rem;
            color: var(--app-text);
            font-size: 0.95rem;
            font-weight: 780;
        }
        @media (max-width: 760px) {
            .block-container {
                padding-left: 0.8rem !important;
                padding-right: 0.8rem !important;
            }
            .section-head {
                display: block;
            }
            .section-head span {
                display: block;
                margin-top: 0.2rem;
            }
            .app-hero h2 {
                max-width: 100%;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

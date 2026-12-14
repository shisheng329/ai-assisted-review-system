from __future__ import annotations

from html import escape

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app import ui
from app.services.i18n import t
from app.services.projects import get_project_metrics
from app.services.human_review import (
    get_adjudications, get_conflicts_for_adjudication, list_human_review_runs,
)
from app.services.llm import get_active_api_config
from app.services.screening import get_active_prompt_version, list_screening_runs
from app.services.storage import get_active_data_file


def _bar_chart(df: pd.DataFrame, x_col: str, y_col: str, title: str) -> go.Figure:
    fig = px.bar(df, x=x_col, y=y_col, title=title, color_discrete_sequence=["#286452"])
    fig.update_traces(marker_line_width=0, marker_opacity=0.95)
    fig.update_layout(
        height=280,
        margin=dict(l=18, r=14, t=36, b=34),
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        title=dict(font=dict(size=15, color="#1a2e29")),
        xaxis=dict(showgrid=False, tickfont=dict(size=11, color="#596965")),
        yaxis=dict(gridcolor="#d9e0dc", tickfont=dict(size=11, color="#596965")),
        bargap=0.42,
    )
    return fig



STAGES = ("data_input", "screening_settings", "screening", "screening_tab_human",
          "screening_tab_adjudication", "screening_tab_final")


def _next_step(project_id: int, user_id: int, runs: list[dict], reviews: list[dict]) -> tuple:
    active = next((row for row in reviews if row["status"] == "in_progress"), None)
    if active:
        return 3, "resume", dict(name=active["source_filename"], run=active["id"],
                                 done=active["reviewed_records"], count=active["total_records"]), {
            f"selected_human_review_{project_id}": active["id"]
        }

    source = get_active_data_file(project_id, user_id)
    if not source or not source["row_count"]:
        return 0, "import", {}, {}
    info = dict(name=source["filename"], count=source["row_count"])
    prompt = get_active_prompt_version(project_id, user_id)
    if not prompt:
        return 1, "settings", info, {}
    match = next((run for run in runs if run["data_file_id"] == source["id"]
                  and run["prompt_version_id"] == prompt["id"] and run["total_records"]), None)
    if not match:
        if not get_active_api_config(user_id):
            return 2, "api", {}, {}
        return 2, "screen", dict(**info, version=prompt["name"]), {}
    reviewed = next((row for row in reviews if row["status"] == "completed"
                     and row["screening_run_id"] == match["id"]), None)
    if not reviewed:
        return 3, "review", dict(run=match["id"]), {f"start_review_{project_id}": True, f"human_review_source_run_{project_id}": match["id"]}
    review_id = reviewed["id"]
    conflicts = get_conflicts_for_adjudication(review_id, project_id, user_id)
    decisions = get_adjudications(review_id, project_id, user_id)
    remaining = sum(str(row["record_key"]) not in decisions for row in conflicts)
    if remaining:
        return 4, "resolve", dict(run=review_id, count=remaining), {f"adjudication_review_run_{project_id}": review_id}
    return 5, "final", dict(run=review_id), {f"final_review_run_{project_id}": review_id}


def _render_guide(stage: int, action: str, values: dict, context: dict) -> None:
    target = "profile" if action == "api" else STAGES[stage]
    with st.container(key="next_step"):
        intro, go = st.columns([3, 1.25], vertical_alignment="center")
        with intro:
            st.html(
                f'<div class="guide-label">{escape(t("next_action"))} · {stage + 1:02} / {len(STAGES):02}</div>'
                f'<h2 class="guide-title">{escape(t(STAGES[stage]))}</h2>'
                f'<p class="guide-copy">{escape(t("hint_" + action).format(**values))}</p>'
            )
        with go:
            ui.go_button(target, t("go_" + action), "continue_project", context=context)

    ui.section_title(t("review_path"))
    steps = "".join(
        f'<li class="{"current" if i == stage else "past" if i < stage else "future"}">'
        f'<span>{i + 1:02}</span>{escape(t(key))}</li>' for i, key in enumerate(STAGES)
    )
    st.html(f'<ol class="project-path">{steps}</ol>')


def render(project: dict, user: dict) -> None:
    project_id, user_id = int(project["id"]), int(user["id"])
    reviews = list_human_review_runs(project_id, user_id)
    blind = any(run["status"] == "in_progress" for run in reviews)
    runs = [] if blind else [
        run for run in list_screening_runs(project_id, user_id) if run["status"] == "completed"
    ]
    _render_guide(*_next_step(project_id, user_id, runs, reviews))
    if blind:
        return
    if not runs:
        st.caption(t("project_tools_hint"))
        return

    metrics = get_project_metrics(project_id, user_id)
    st.caption(t("project_activity").format(
        topics=metrics["topic_count"], pdfs=metrics["pdf_result_count"],
        date=ui.display_time(metrics["recent_activity"]) if metrics["recent_activity"] else t("no_data"),
    ))
    with st.expander(t("ai_stats")):
        _render_run_metrics(runs)


def _render_run_metrics(runs: list[dict]) -> None:
    latest = runs[0]
    ui.section_title(t("latest_ai").format(run=latest["id"]), t("ai_not_final"))
    total = int(latest["total_records"])
    summary = st.columns(4)
    summary[0].metric(t("batch_size_label"), f"{total:,}")
    for column, decision in zip(summary[1:], ("include", "maybe", "exclude")):
        count = int(latest[f"{decision}_count"])
        label = t(f"decision_{decision}")
        if total:
            label += f" · {count / total:.1%}"
        column.metric(label, f"{count:,}")
    if len(runs) < 2:
        return
    history_df = pd.DataFrame(
        [
            {t("screening_run"): f"#{run['id']}", t("count"): run["total_records"]}
            for run in list(reversed(runs[:12]))
        ]
    )
    st.plotly_chart(
        _bar_chart(history_df, t("screening_run"), t("count"), t("history_runs")), use_container_width=True
    )

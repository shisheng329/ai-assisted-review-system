from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from . import db
from .storage import load_project_dataframe, project_exports_root
from .utils import json_dumps, json_loads, safe_filename, utc_now_iso


VALID_DECISIONS = {"include", "maybe", "exclude"}


class HumanReviewError(RuntimeError):
    pass


class HumanReviewNotFoundError(HumanReviewError):
    pass


class HumanReviewLockedError(HumanReviewError):
    pass


def _owned_review_run(human_review_run_id: int, project_id: int, user_id: int) -> dict[str, Any]:
    row = db.fetch_one(
        """
        SELECT human_review_runs.*, screening_runs.data_file_id,
               screening_runs.status AS screening_status
        FROM human_review_runs
        JOIN screening_runs ON screening_runs.id = human_review_runs.screening_run_id
        WHERE human_review_runs.id = ?
          AND human_review_runs.project_id = ?
          AND human_review_runs.user_id = ?
        """,
        (human_review_run_id, project_id, user_id),
    )
    if not row:
        raise HumanReviewNotFoundError("Human review batch was not found.")
    return dict(row)


def create_human_review_run(project_id: int, user_id: int, screening_run_id: int) -> int:
    source = db.fetch_one(
        """
        SELECT screening_runs.*, COUNT(screening_results.id) AS result_count
        FROM screening_runs
        LEFT JOIN screening_results ON screening_results.screening_run_id = screening_runs.id
        WHERE screening_runs.id = ? AND screening_runs.project_id = ? AND screening_runs.user_id = ?
        GROUP BY screening_runs.id
        """,
        (screening_run_id, project_id, user_id),
    )
    if not source or source["status"] != "completed":
        raise HumanReviewError("Only a completed AI screening run can start human review.")
    total = int(source["result_count"] or 0)
    if total <= 0:
        raise HumanReviewError("The AI screening run has no records to review.")
    now = utc_now_iso()
    return db.execute(
        """
        INSERT INTO human_review_runs (
            project_id, user_id, screening_run_id, status, total_records,
            reviewed_records, current_position, created_at, updated_at
        ) VALUES (?, ?, ?, 'in_progress', ?, 0, 0, ?, ?)
        """,
        (project_id, user_id, screening_run_id, total, now, now),
    )


def list_completed_screening_runs(project_id: int, user_id: int) -> list[dict[str, Any]]:
    rows = db.fetch_all(
        """
        SELECT screening_runs.*, data_files.filename AS source_filename,
               COUNT(screening_results.id) AS result_count
        FROM screening_runs
        JOIN data_files ON data_files.id = screening_runs.data_file_id
        LEFT JOIN screening_results ON screening_results.screening_run_id = screening_runs.id
        WHERE screening_runs.project_id = ? AND screening_runs.user_id = ?
          AND screening_runs.status = 'completed'
        GROUP BY screening_runs.id
        HAVING COUNT(screening_results.id) > 0
        ORDER BY screening_runs.created_at DESC, screening_runs.id DESC
        """,
        (project_id, user_id),
    )
    return [dict(row) for row in rows]


def get_human_review_run(human_review_run_id: int, project_id: int, user_id: int) -> dict[str, Any]:
    return _owned_review_run(human_review_run_id, project_id, user_id)

def list_human_review_runs(project_id: int, user_id: int) -> list[dict[str, Any]]:
    rows = db.fetch_all(
        """
        SELECT human_review_runs.*, data_files.filename AS source_filename
        FROM human_review_runs
        JOIN screening_runs ON screening_runs.id = human_review_runs.screening_run_id
        JOIN data_files ON data_files.id = screening_runs.data_file_id
        WHERE human_review_runs.project_id = ? AND human_review_runs.user_id = ?
        ORDER BY human_review_runs.created_at DESC, human_review_runs.id DESC
        """,
        (project_id, user_id),
    )
    return [dict(row) for row in rows]


def _source_value(row: dict[str, Any], *names: str) -> str:
    for name in names:
        value = row.get(name)
        if value is not None and str(value).strip():
            return str(value)
    return ""


def get_blind_review_records(human_review_run_id: int, project_id: int, user_id: int) -> list[dict[str, Any]]:
    run = _owned_review_run(human_review_run_id, project_id, user_id)
    _file, dataframe = load_project_dataframe(project_id, user_id, int(run["data_file_id"]))
    if dataframe is None:
        raise HumanReviewError("The source data file is unavailable.")
    source_rows = dataframe.fillna("").to_dict(orient="records")
    result_rows = db.fetch_all(
        """
        SELECT record_key, row_index, record_id, title
        FROM screening_results
        WHERE screening_run_id = ?
        ORDER BY row_index
        """,
        (int(run["screening_run_id"]),),
    )
    records: list[dict[str, Any]] = []
    for result in result_rows:
        row_index = int(result["row_index"])
        source = source_rows[row_index] if 0 <= row_index < len(source_rows) else {}
        records.append(
            {
                "record_key": result["record_key"],
                "row_index": row_index,
                "record_id": result["record_id"],
                "title": result["title"],
                "abstract": _source_value(source, "Abstract", "abstract"),
                "author": _source_value(source, "Author", "Authors", "author", "authors"),
                "publication_year": _source_value(
                    source,
                    "Publication Year",
                    "Publication year",
                    "Year",
                    "year",
                ),
                "journal": _source_value(
                    source,
                    "Publication Title",
                    "Journal",
                    "Source title",
                    "journal",
                ),
                "item_type": _source_value(source, "Item Type", "Document Type", "item_type"),
            }
        )
    return records


def get_human_reviews(human_review_run_id: int, project_id: int, user_id: int) -> dict[str, dict[str, Any]]:
    _owned_review_run(human_review_run_id, project_id, user_id)
    rows = db.fetch_all(
        "SELECT * FROM human_reviews WHERE human_review_run_id = ?",
        (human_review_run_id,),
    )
    return {
        str(row["record_key"]): {
            **dict(row),
            "tags": json_loads(row["tags_json"], []),
        }
        for row in rows
    }


def save_human_review(
    human_review_run_id: int,
    project_id: int,
    user_id: int,
    record_key: str,
    decision: str,
    exclusion_reason: str = "",
    tags: list[str] | None = None,
    comment: str = "",
) -> None:
    run = _owned_review_run(human_review_run_id, project_id, user_id)
    if run["status"] != "in_progress":
        raise HumanReviewLockedError("Completed human review batches are immutable.")
    normalized_decision = str(decision).strip().lower()
    if normalized_decision not in VALID_DECISIONS:
        raise HumanReviewError("A valid human decision is required.")
    cleaned_reason = str(exclusion_reason or "").strip()
    if normalized_decision == "exclude" and not cleaned_reason:
        raise HumanReviewError("An exclusion reason is required for Exclude.")
    belongs = db.fetch_one(
        """
        SELECT screening_results.id
        FROM screening_results
        WHERE screening_results.screening_run_id = ? AND screening_results.record_key = ?
        """,
        (int(run["screening_run_id"]), record_key),
    )
    if not belongs:
        raise HumanReviewError("The record does not belong to this review batch.")
    existing = db.fetch_one(
        "SELECT is_locked FROM human_reviews WHERE human_review_run_id = ? AND record_key = ?",
        (human_review_run_id, record_key),
    )
    if existing and int(existing["is_locked"]):
        raise HumanReviewLockedError("This human review record is locked.")
    now = utc_now_iso()
    cleaned_tags = sorted({str(tag).strip() for tag in (tags or []) if str(tag).strip()})
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO human_reviews (
                human_review_run_id, record_key, decision, exclusion_reason,
                tags_json, comment, is_locked, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
            ON CONFLICT(human_review_run_id, record_key) DO UPDATE SET
                decision = excluded.decision,
                exclusion_reason = excluded.exclusion_reason,
                tags_json = excluded.tags_json,
                comment = excluded.comment,
                updated_at = excluded.updated_at
            WHERE human_reviews.is_locked = 0
            """,
            (
                human_review_run_id,
                record_key,
                normalized_decision,
                cleaned_reason if normalized_decision == "exclude" else "",
                json_dumps(cleaned_tags),
                str(comment or "").strip(),
                now,
                now,
            ),
        )
        reviewed = conn.execute(
            "SELECT COUNT(*) AS value FROM human_reviews WHERE human_review_run_id = ?",
            (human_review_run_id,),
        ).fetchone()
        conn.execute(
            "UPDATE human_review_runs SET reviewed_records = ?, updated_at = ? WHERE id = ?",
            (int(reviewed["value"]), now, human_review_run_id),
        )


def update_review_position(
    human_review_run_id: int,
    project_id: int,
    user_id: int,
    position: int,
) -> None:
    run = _owned_review_run(human_review_run_id, project_id, user_id)
    bounded = max(0, min(int(position), max(0, int(run["total_records"]) - 1)))
    db.execute(
        "UPDATE human_review_runs SET current_position = ?, updated_at = ? WHERE id = ?",
        (bounded, utc_now_iso(), human_review_run_id),
    )


def complete_human_review_run(human_review_run_id: int, project_id: int, user_id: int) -> None:
    run = _owned_review_run(human_review_run_id, project_id, user_id)
    if run["status"] == "completed":
        return
    reviewed = db.fetch_one(
        "SELECT COUNT(*) AS value FROM human_reviews WHERE human_review_run_id = ?",
        (human_review_run_id,),
    )
    if int(reviewed["value"] or 0) != int(run["total_records"]):
        raise HumanReviewError("Every record must be reviewed before completing the batch.")
    now = utc_now_iso()
    with db.connect() as conn:
        conn.execute(
            "UPDATE human_reviews SET is_locked = 1, updated_at = ? WHERE human_review_run_id = ?",
            (now, human_review_run_id),
        )
        conn.execute(
            """
            UPDATE human_review_runs
            SET status = 'completed', reviewed_records = total_records,
                completed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (now, now, human_review_run_id),
        )

def classify_comparison(ai_decision: str | None, human_decision: str | None) -> str:
    ai_value = str(ai_decision or "").strip().lower()
    human_value = str(human_decision or "").strip().lower()
    if not human_value:
        return "pending"
    if ai_value == human_value:
        return "agreement"
    if {ai_value, human_value} == {"include", "exclude"}:
        return "hard_conflict"
    if "maybe" in {ai_value, human_value}:
        return "soft_conflict"
    return "pending"


def get_ai_human_comparison(
    human_review_run_id: int,
    project_id: int,
    user_id: int,
) -> list[dict[str, Any]]:
    run = _owned_review_run(human_review_run_id, project_id, user_id)
    if run["status"] != "completed":
        raise HumanReviewLockedError("AI comparison remains hidden until human review is complete.")
    rows = db.fetch_all(
        """
        SELECT screening_results.record_key, screening_results.row_index,
               screening_results.record_id, screening_results.title,
               screening_results.decision AS ai_decision,
               screening_results.confidence AS ai_confidence,
               screening_results.primary_reason_code AS ai_reason_code,
               screening_results.rationale AS ai_rationale,
               screening_results.dimensions_json AS ai_dimensions_json,
               human_reviews.decision AS human_decision,
               human_reviews.exclusion_reason AS human_exclusion_reason,
               human_reviews.tags_json AS human_tags_json,
               human_reviews.comment AS human_comment
        FROM screening_results
        LEFT JOIN human_reviews
          ON human_reviews.human_review_run_id = ?
         AND human_reviews.record_key = screening_results.record_key
        WHERE screening_results.screening_run_id = ?
        ORDER BY screening_results.row_index
        """,
        (human_review_run_id, int(run["screening_run_id"])),
    )
    comparison: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["ai_dimensions"] = json_loads(item.pop("ai_dimensions_json"), {})
        item["human_tags"] = json_loads(item.pop("human_tags_json"), [])
        item["comparison_status"] = classify_comparison(item["ai_decision"], item["human_decision"])
        comparison.append(item)
    return comparison


def summarize_ai_human_comparison(rows: list[dict[str, Any]]) -> dict[str, int]:
    summary = {"agreement": 0, "hard_conflict": 0, "soft_conflict": 0, "pending": 0}
    for row in rows:
        status = str(row.get("comparison_status") or "pending")
        summary[status if status in summary else "pending"] += 1
    return summary

def get_adjudications(
    human_review_run_id: int,
    project_id: int,
    user_id: int,
) -> dict[str, dict[str, Any]]:
    run = _owned_review_run(human_review_run_id, project_id, user_id)
    if run["status"] != "completed":
        raise HumanReviewLockedError("Adjudication starts only after human review is complete.")
    rows = db.fetch_all(
        "SELECT * FROM adjudications WHERE human_review_run_id = ? ORDER BY id",
        (human_review_run_id,),
    )
    return {str(row["record_key"]): dict(row) for row in rows}


def get_conflicts_for_adjudication(
    human_review_run_id: int,
    project_id: int,
    user_id: int,
) -> list[dict[str, Any]]:
    return [
        row
        for row in get_ai_human_comparison(human_review_run_id, project_id, user_id)
        if row["comparison_status"] in {"hard_conflict", "soft_conflict"}
    ]


def save_adjudication(
    human_review_run_id: int,
    project_id: int,
    user_id: int,
    record_key: str,
    decision: str,
    rationale: str,
    exclusion_reason: str = "",
) -> int:
    run = _owned_review_run(human_review_run_id, project_id, user_id)
    if run["status"] != "completed":
        raise HumanReviewLockedError("Adjudication starts only after human review is complete.")
    normalized_decision = str(decision or "").strip().lower()
    if normalized_decision not in VALID_DECISIONS:
        raise HumanReviewError("A valid adjudication decision is required.")
    cleaned_rationale = str(rationale or "").strip()
    if not cleaned_rationale:
        raise HumanReviewError("Every adjudication requires a rationale.")
    cleaned_reason = str(exclusion_reason or "").strip()
    if normalized_decision == "exclude" and not cleaned_reason:
        raise HumanReviewError("An exclusion reason is required for a final Exclude decision.")
    conflict = next(
        (
            row
            for row in get_conflicts_for_adjudication(human_review_run_id, project_id, user_id)
            if str(row["record_key"]) == str(record_key)
        ),
        None,
    )
    if not conflict:
        raise HumanReviewError("Only an AI-human conflict can be adjudicated.")
    existing = db.fetch_one(
        "SELECT id FROM adjudications WHERE human_review_run_id = ? AND record_key = ?",
        (human_review_run_id, record_key),
    )
    if existing:
        raise HumanReviewLockedError("Completed adjudications are immutable.")
    now = utc_now_iso()
    return db.execute(
        """
        INSERT INTO adjudications (
            human_review_run_id, record_key, decision, exclusion_reason,
            rationale, is_locked, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, 1, ?, ?)
        """,
        (
            human_review_run_id,
            record_key,
            normalized_decision,
            cleaned_reason if normalized_decision == "exclude" else "",
            cleaned_rationale,
            now,
            now,
        ),
    )

def get_title_abstract_final_results(
    human_review_run_id: int,
    project_id: int,
    user_id: int,
) -> list[dict[str, Any]]:
    run = _owned_review_run(human_review_run_id, project_id, user_id)
    if run["status"] != "completed":
        raise HumanReviewLockedError("Final results are available only after human review is complete.")
    comparison = get_ai_human_comparison(human_review_run_id, project_id, user_id)
    adjudications = get_adjudications(human_review_run_id, project_id, user_id)
    source_records = {
        str(row["record_key"]): row
        for row in get_blind_review_records(human_review_run_id, project_id, user_id)
    }
    final_rows: list[dict[str, Any]] = []
    for row in comparison:
        record_key = str(row["record_key"])
        source = source_records.get(record_key, {})
        adjudication = adjudications.get(record_key)
        human_decision = str(row.get("human_decision") or "").strip().lower()
        if not human_decision:
            final_decision = None
            final_exclusion_reason = ""
            resolution_status = "unreviewed"
        elif row["comparison_status"] == "agreement":
            final_decision = human_decision
            final_exclusion_reason = str(row.get("human_exclusion_reason") or "")
            resolution_status = "resolved_by_agreement"
        elif adjudication:
            final_decision = str(adjudication["decision"])
            final_exclusion_reason = str(adjudication.get("exclusion_reason") or "")
            resolution_status = "resolved_by_adjudication"
        else:
            final_decision = None
            final_exclusion_reason = ""
            resolution_status = "pending_adjudication"
        final_rows.append(
            {
                "human_review_run_id": human_review_run_id,
                "screening_run_id": int(run["screening_run_id"]),
                "record_key": record_key,
                "row_index": int(row["row_index"]),
                "record_id": row["record_id"],
                "title": row["title"],
                "abstract": source.get("abstract", ""),
                "author": source.get("author", ""),
                "publication_year": source.get("publication_year", ""),
                "journal": source.get("journal", ""),
                "item_type": source.get("item_type", ""),
                "ai_decision": row["ai_decision"],
                "ai_confidence": row["ai_confidence"],
                "ai_reason_code": row["ai_reason_code"],
                "ai_rationale": row["ai_rationale"],
                "ai_dimensions": row["ai_dimensions"],
                "human_decision": row["human_decision"],
                "human_exclusion_reason": row["human_exclusion_reason"],
                "human_tags": row["human_tags"],
                "human_comment": row["human_comment"],
                "comparison_status": row["comparison_status"],
                "adjudication_decision": adjudication.get("decision") if adjudication else None,
                "adjudication_exclusion_reason": adjudication.get("exclusion_reason") if adjudication else "",
                "adjudication_rationale": adjudication.get("rationale") if adjudication else "",
                "final_decision": final_decision,
                "final_exclusion_reason": final_exclusion_reason,
                "resolution_status": resolution_status,
            }
        )
    return final_rows


def _serializable_export_frame(rows: list[dict[str, Any]], columns: list[str]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    if frame.empty:
        return pd.DataFrame(columns=columns)
    frame = frame.reindex(columns=columns)
    for column in frame.columns:
        frame[column] = frame[column].map(
            lambda value: json_dumps(value) if isinstance(value, (dict, list)) else value
        )
    return frame


def export_title_abstract_results(
    human_review_run_id: int,
    project_id: int,
    user_id: int,
) -> dict[str, Path]:
    run = _owned_review_run(human_review_run_id, project_id, user_id)
    rows = get_title_abstract_final_results(human_review_run_id, project_id, user_id)
    source = db.fetch_one("SELECT filename FROM data_files WHERE id = ?", (int(run["data_file_id"]),))
    source_stem = safe_filename(Path(source["filename"] if source else "screening").stem)
    export_root = project_exports_root(user_id, project_id)
    final_path = export_root / f"{source_stem}-title-abstract-final-{human_review_run_id}.csv"
    audit_path = export_root / f"{source_stem}-title-abstract-audit-{human_review_run_id}.csv"
    final_columns = [
        "record_key", "row_index", "record_id", "title", "abstract", "author",
        "publication_year", "journal", "item_type", "final_decision",
        "final_exclusion_reason", "resolution_status",
    ]
    audit_columns = list(rows[0]) if rows else [
        "human_review_run_id", "screening_run_id", *final_columns,
        "ai_decision", "human_decision", "comparison_status",
        "adjudication_decision", "adjudication_rationale",
    ]
    _serializable_export_frame(rows, final_columns).to_csv(final_path, index=False, encoding="utf-8-sig")
    _serializable_export_frame(rows, audit_columns).to_csv(audit_path, index=False, encoding="utf-8-sig")
    return {"final": final_path, "audit": audit_path}
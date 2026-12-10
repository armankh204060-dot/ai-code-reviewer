"""Parameterized SQLite CRUD operations for review history."""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from src.models import ReviewReport
from src.storage.models import ReviewRecord


class SQLiteReviewRepository:
    """Persist and retrieve complete review reports in a local SQLite database."""

    def __init__(self, db_path: str | Path = Path("data/reviews.db")) -> None:
        requested_path = str(db_path)
        self._use_uri = requested_path == ":memory:"
        self._memory_anchor: sqlite3.Connection | None = None
        self._closed = False
        if self._use_uri:
            self.db_path = f"file:review_history_{uuid4().hex}?mode=memory&cache=shared"
            self._memory_anchor = sqlite3.connect(
                self.db_path,
                timeout=5.0,
                uri=True,
            )
        else:
            self.db_path = requested_path
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def initialize(self) -> None:
        """Create the review-history table if it does not already exist."""
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS reviews (
                    id TEXT PRIMARY KEY NOT NULL,
                    created_at TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    earned_points REAL NOT NULL
                        CHECK (earned_points >= 0 AND earned_points <= 100),
                    evaluated_max_points REAL NOT NULL
                        CHECK (evaluated_max_points >= 0 AND evaluated_max_points <= 100),
                    overall_max_points REAL NOT NULL
                        CHECK (overall_max_points >= 0),
                    is_partial INTEGER NOT NULL CHECK (is_partial IN (0, 1)),
                    report_json TEXT NOT NULL
                )
                """
            )

    def create(self, report: ReviewReport) -> ReviewRecord:
        """Insert a report and return its persisted identity and summary."""
        review_id = report.submission_id.strip() if report.submission_id else ""
        if not review_id:
            review_id = uuid4().hex
        stored_report = report.model_copy(update={"submission_id": review_id})
        record = self._to_record(review_id, stored_report)

        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO reviews (
                    id, created_at, filename, earned_points, evaluated_max_points,
                    overall_max_points, is_partial, report_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._values(record),
            )
        return record

    def get(self, review_id: str) -> ReviewRecord | None:
        """Return one report by ID, or None when no matching record exists."""
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM reviews WHERE id = ?",
                (review_id,),
            ).fetchone()
        return self._row_to_record(row) if row is not None else None

    def list(self, *, limit: int = 100, offset: int = 0) -> list[ReviewRecord]:
        """Return newest reports first with bounded, validated pagination."""
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000.")
        if offset < 0:
            raise ValueError("offset must be non-negative.")

        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM reviews
                ORDER BY created_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def dashboard_metrics(self) -> dict[str, int | float]:
        """Return aggregate dashboard values derived from persisted review reports."""
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT
                    COUNT(*) AS total_reviews,
                    COALESCE(AVG(
                        CASE WHEN evaluated_max_points > 0
                            THEN earned_points * 100.0 / evaluated_max_points
                            ELSE 0 END
                    ), 0) AS average_score,
                    COALESCE(SUM(
                        CASE WHEN json_extract(
                            report_json, '$.execution_result.status'
                        ) = 'verified' AND json_extract(
                            report_json, '$.execution_result.executed'
                        ) = 1 AND json_extract(
                            report_json, '$.execution_result.exit_code'
                        ) = 0 AND COALESCE(json_extract(
                            report_json, '$.execution_result.tests_failed'
                        ), 0) = 0 AND COALESCE(json_extract(
                            report_json, '$.execution_result.tests_errors'
                        ), 0) = 0 AND COALESCE(json_extract(
                            report_json, '$.execution_result.tests_skipped'
                        ), 0) = 0 AND COALESCE(json_extract(
                            report_json, '$.execution_result.tests_passed'
                        ), 0) = COALESCE(json_extract(
                            report_json, '$.execution_result.tests_run'
                        ), 0) THEN 1 ELSE 0 END
                    ), 0) AS successful_executions,
                    COALESCE(SUM(json_array_length(json_extract(
                        report_json, '$.ai_review.potential_bugs'
                    ))), 0) AS potential_bugs
                FROM reviews
                """
            ).fetchone()
        return {
            "total_reviews": int(row["total_reviews"]),
            "average_score": float(row["average_score"]),
            "successful_executions": int(row["successful_executions"]),
            "potential_bugs": int(row["potential_bugs"]),
        }

    def update(self, review_id: str, report: ReviewReport) -> ReviewRecord | None:
        """Replace a stored report while retaining its ID; return None if absent."""
        stored_report = report.model_copy(update={"submission_id": review_id})
        record = self._to_record(review_id, stored_report)
        with self._connection() as connection:
            cursor = connection.execute(
                """
                UPDATE reviews
                SET created_at = ?, filename = ?, earned_points = ?,
                    evaluated_max_points = ?, overall_max_points = ?,
                    is_partial = ?, report_json = ?
                WHERE id = ?
                """,
                (*self._values(record)[1:], review_id),
            )
            if cursor.rowcount == 0:
                return None
        return record

    def delete(self, review_id: str) -> bool:
        """Delete a report by ID and return whether a row was removed."""
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM reviews WHERE id = ?",
                (review_id,),
            )
        return cursor.rowcount > 0

    def close(self) -> None:
        """Release the anchor connection used to keep an in-memory database alive."""
        if self._memory_anchor is not None:
            self._memory_anchor.close()
            self._memory_anchor = None
        self._closed = True

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection]:
        if self._closed:
            raise RuntimeError("Review repository is closed.")
        connection = sqlite3.connect(
            self.db_path,
            timeout=5.0,
            uri=self._use_uri,
        )
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _values(record: ReviewRecord) -> tuple[object, ...]:
        return (
            record.id,
            record.created_at.isoformat(),
            record.filename,
            record.earned_points,
            record.evaluated_max_points,
            record.overall_max_points,
            int(record.is_partial),
            record.report.model_dump_json(),
        )

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> ReviewRecord:
        return ReviewRecord(
            id=row["id"],
            created_at=row["created_at"],
            filename=row["filename"],
            earned_points=row["earned_points"],
            evaluated_max_points=row["evaluated_max_points"],
            overall_max_points=row["overall_max_points"],
            is_partial=bool(row["is_partial"]),
            report=ReviewReport.model_validate_json(row["report_json"]),
        )

    @staticmethod
    def _to_record(review_id: str, report: ReviewReport) -> ReviewRecord:
        return ReviewRecord(
            id=review_id,
            created_at=report.created_at,
            filename=report.filename,
            earned_points=report.score.earned_points,
            evaluated_max_points=report.score.evaluated_max_points,
            overall_max_points=report.score.overall_max_points,
            is_partial=report.score.is_partial,
            report=report,
        )

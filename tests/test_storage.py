"""Tests for SQLite review-history CRUD and persistence."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.models import (
    AIReviewResult,
    ASTAnalysisResult,
    ComplexityEstimate,
    ExecutionResult,
    MetricStatus,
    RadonAnalysisResult,
    ReviewReport,
    RuffAnalysisResult,
)
from src.scoring import ScoringEngine
from src.storage import SQLiteReviewRepository


def make_report(
    *,
    filename: str = "sample.py",
    submission_id: str | None = None,
    created_at: datetime | None = None,
) -> ReviewReport:
    ast_result = ASTAnalysisResult(syntax_valid=True, line_count=1, non_empty_lines=1)
    ruff_result = RuffAnalysisResult(status=MetricStatus.VERIFIED)
    radon_result = RadonAnalysisResult(
        status=MetricStatus.VERIFIED,
        maintainability_index=90.0,
    )
    execution_result = ExecutionResult(
        status=MetricStatus.DISABLED,
        reason="Test execution is not available.",
    )
    return ReviewReport(
        submission_id=submission_id,
        created_at=created_at or datetime.now(UTC),
        filename=filename,
        source_code="value = 1\n",
        ast_result=ast_result,
        ruff_result=ruff_result,
        radon_result=radon_result,
        complexity_estimate=ComplexityEstimate(),
        execution_result=execution_result,
        score=ScoringEngine().score(
            ast_result,
            ruff_result,
            radon_result,
            execution_result,
        ),
        ai_review=AIReviewResult(status=MetricStatus.DISABLED),
    )


def test_create_and_get_preserves_report_details(tmp_path: Path) -> None:
    repository = SQLiteReviewRepository(tmp_path / "reviews.db")
    report = make_report(filename="saved.py")

    created = repository.create(report)
    loaded = repository.get(created.id)

    assert loaded is not None
    assert created.id
    assert loaded.report.submission_id == created.id
    assert loaded.filename == "saved.py"
    assert loaded.report.source_code == report.source_code
    assert loaded.report.ast_result.syntax_valid is True
    assert loaded.earned_points == report.score.earned_points
    assert loaded.created_at == report.created_at


def test_records_persist_across_repository_instances(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "reviews.db"
    first_repository = SQLiteReviewRepository(db_path)
    created = first_repository.create(make_report(submission_id="persistent"))

    second_repository = SQLiteReviewRepository(db_path)

    assert second_repository.get("persistent") == created


def test_list_orders_newest_first_and_applies_pagination(tmp_path: Path) -> None:
    repository = SQLiteReviewRepository(tmp_path / "reviews.db")
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for index in range(3):
        repository.create(
            make_report(
                submission_id=f"review-{index}",
                created_at=start + timedelta(days=index),
            )
        )

    page = repository.list(limit=2, offset=1)

    assert [record.id for record in page] == ["review-1", "review-0"]


def test_update_replaces_report_and_preserves_record_id(tmp_path: Path) -> None:
    repository = SQLiteReviewRepository(tmp_path / "reviews.db")
    created = repository.create(make_report(submission_id="to-update"))

    updated = repository.update(
        created.id,
        make_report(filename="updated.py", submission_id="ignored"),
    )

    assert updated is not None
    assert updated.id == created.id
    assert updated.report.submission_id == created.id
    assert updated.filename == "updated.py"
    assert repository.get(created.id) == updated
    assert repository.update("missing", make_report()) is None


def test_delete_removes_existing_record(tmp_path: Path) -> None:
    repository = SQLiteReviewRepository(tmp_path / "reviews.db")
    created = repository.create(make_report())

    assert repository.delete(created.id) is True
    assert repository.get(created.id) is None
    assert repository.delete(created.id) is False


def test_ids_are_bound_as_values_not_interpreted_as_sql(tmp_path: Path) -> None:
    repository = SQLiteReviewRepository(tmp_path / "reviews.db")

    assert repository.get("' OR 1=1 --") is None
    assert repository.delete("' OR 1=1 --") is False
    assert repository.list() == []


def test_duplicate_ids_are_rejected_by_primary_key(tmp_path: Path) -> None:
    repository = SQLiteReviewRepository(tmp_path / "reviews.db")
    repository.create(make_report(submission_id="duplicate"))

    with pytest.raises(sqlite3.IntegrityError):
        repository.create(make_report(submission_id="duplicate"))


@pytest.mark.parametrize(
    ("limit", "offset"),
    [(0, 0), (1001, 0), (1, -1)],
)
def test_list_rejects_invalid_pagination(
    tmp_path: Path,
    limit: int,
    offset: int,
) -> None:
    repository = SQLiteReviewRepository(tmp_path / "reviews.db")

    with pytest.raises(ValueError):
        repository.list(limit=limit, offset=offset)


def test_in_memory_database_keeps_data_between_operations() -> None:
    repository = SQLiteReviewRepository(":memory:")
    created = repository.create(make_report(submission_id="memory"))

    assert repository.get(created.id) == created
    repository.close()
    with pytest.raises(RuntimeError, match="closed"):
        repository.get(created.id)


def test_dashboard_metrics_use_persisted_review_data(tmp_path: Path) -> None:
    repository = SQLiteReviewRepository(tmp_path / "reviews.db")
    report = make_report().model_copy(
        update={
            "execution_result": ExecutionResult(
                status=MetricStatus.VERIFIED,
                executed=True,
                exit_code=0,
                tests_run=2,
                tests_passed=2,
            ),
            "ai_review": AIReviewResult(
                status=MetricStatus.ESTIMATED,
                potential_bugs=["Potential null input issue."],
            ),
        }
    )
    repository.create(report)
    repository.create(
        make_report(submission_id="failed-tests").model_copy(
            update={
                "execution_result": ExecutionResult(
                    status=MetricStatus.VERIFIED,
                    executed=True,
                    exit_code=1,
                    tests_run=1,
                    tests_failed=1,
                )
            }
        )
    )
    repository.create(
        make_report(submission_id="skipped-tests").model_copy(
            update={
                "execution_result": ExecutionResult(
                    status=MetricStatus.VERIFIED,
                    executed=True,
                    exit_code=0,
                    tests_run=1,
                    tests_skipped=1,
                )
            }
        )
    )

    metrics = repository.dashboard_metrics()

    assert metrics["total_reviews"] == 3
    assert metrics["average_score"] == (
        report.score.earned_points / report.score.evaluated_max_points * 100
    )
    assert metrics["successful_executions"] == 1
    assert metrics["potential_bugs"] == 1


def test_empty_dashboard_metrics_are_zero(tmp_path: Path) -> None:
    repository = SQLiteReviewRepository(tmp_path / "reviews.db")

    assert repository.dashboard_metrics() == {
        "total_reviews": 0,
        "average_score": 0.0,
        "successful_executions": 0,
        "potential_bugs": 0,
    }

"""Unit tests for Pydantic data models and provenance guarantees."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.models import (
    AIReviewResult,
    ASTAnalysisResult,
    ComplexityEstimate,
    ExecutionResult,
    MetricStatus,
    RadonAnalysisResult,
    ReviewReport,
    RuffAnalysisResult,
    ScoreBreakdown,
    ScoreCategory,
)


def test_complexity_estimate_is_never_scored() -> None:
    """ComplexityEstimate must always remain informational (scored=False)."""
    estimate = ComplexityEstimate(
        estimated_time="O(n^2)",
        estimated_space="O(1)",
        max_loop_depth=2,
        has_recursion=False,
        reasoning=["Nested for-loop detected at line 3."],
    )
    assert estimate.status == MetricStatus.ESTIMATED
    assert estimate.scored is False
    assert "may not be accurate for every Python program" in estimate.disclaimer

    with pytest.raises(ValidationError):
        ComplexityEstimate(scored=True)  # type: ignore[arg-type]


def test_ai_review_is_always_tagged_as_ai_generated() -> None:
    """AIReviewResult must preserve explicit AI provenance."""
    ai = AIReviewResult(
        status=MetricStatus.DISABLED,
        error_message="GEMINI_API_KEY is not configured.",
    )
    assert ai.is_ai_generated is True
    assert ai.status == MetricStatus.DISABLED


def test_review_report_composition_with_unavailable_execution() -> None:
    """ReviewReport must cleanly represent disabled execution and partial scoring."""
    report = ReviewReport(
        filename="example.py",
        source_code="def add(a, b):\n    return a + b\n",
        ast_result=ASTAnalysisResult(syntax_valid=True, line_count=2, non_empty_lines=2),
        ruff_result=RuffAnalysisResult(status=MetricStatus.VERIFIED, issues=[]),
        radon_result=RadonAnalysisResult(status=MetricStatus.VERIFIED, maintainability_index=100.0),
        complexity_estimate=ComplexityEstimate(),
        execution_result=ExecutionResult(
            status=MetricStatus.DISABLED,
            executed=False,
            reason="Docker execution is disabled.",
        ),
        score=ScoreBreakdown(
            earned_points=50.0,
            evaluated_max_points=50.0,
            is_partial=True,
            categories=[
                ScoreCategory(
                    name="Functionality & Tests",
                    status=MetricStatus.DISABLED,
                    earned_points=None,
                    max_points=35.0,
                    details="Not evaluated because Docker execution is disabled.",
                )
            ],
        ),
        ai_review=AIReviewResult(status=MetricStatus.DISABLED),
    )

    assert report.execution_result.executed is False
    assert report.score.is_partial is True
    assert report.score.categories[0].earned_points is None


def test_execution_success_requires_zero_exit_and_every_reported_test_to_pass() -> None:
    successful_run = ExecutionResult(
        status=MetricStatus.VERIFIED,
        executed=True,
        exit_code=0,
        tests_run=2,
        tests_passed=2,
    )
    failed_test_run = ExecutionResult(
        status=MetricStatus.VERIFIED,
        executed=True,
        exit_code=1,
        tests_run=2,
        tests_passed=1,
        tests_failed=1,
    )
    skipped_test_run = ExecutionResult(
        status=MetricStatus.VERIFIED,
        executed=True,
        exit_code=0,
        tests_run=2,
        tests_passed=1,
        tests_skipped=1,
    )

    assert successful_run.successful is True
    assert failed_test_run.successful is False
    assert skipped_test_run.successful is False

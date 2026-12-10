"""Tests for transparent partial scoring and execution provenance."""

from __future__ import annotations

from src.models import (
    ASTAnalysisResult,
    CodeIssue,
    ExecutionResult,
    MetricStatus,
    RadonAnalysisResult,
    RuffAnalysisResult,
    Severity,
)
from src.scoring import ScoringEngine


def test_scoring_reaches_100_only_with_verified_metrics_and_tests() -> None:
    result = ScoringEngine().score(
        ASTAnalysisResult(status=MetricStatus.VERIFIED, syntax_valid=True),
        RuffAnalysisResult(status=MetricStatus.VERIFIED),
        RadonAnalysisResult(
            status=MetricStatus.VERIFIED,
            maintainability_index=100.0,
        ),
        ExecutionResult(
            status=MetricStatus.VERIFIED,
            executed=True,
            tests_run=2,
            tests_passed=2,
        ),
    )

    assert result.earned_points == 100.0
    assert result.evaluated_max_points == 100.0
    assert result.is_partial is False
    assert [category.max_points for category in result.categories] == [
        15.0,
        30.0,
        20.0,
        35.0,
    ]


def test_unavailable_categories_are_not_counted_as_zero() -> None:
    result = ScoringEngine().score(
        ASTAnalysisResult(status=MetricStatus.UNAVAILABLE, syntax_valid=False),
        RuffAnalysisResult(status=MetricStatus.UNAVAILABLE),
        RadonAnalysisResult(status=MetricStatus.UNAVAILABLE),
        ExecutionResult(
            status=MetricStatus.DISABLED,
            executed=False,
            reason="Docker is disabled.",
        ),
    )

    assert result.earned_points == 0.0
    assert result.evaluated_max_points == 0.0
    assert result.is_partial is True
    assert all(category.earned_points is None for category in result.categories)


def test_functionality_points_require_actual_tests_to_have_run() -> None:
    result = ScoringEngine().score(
        ASTAnalysisResult(syntax_valid=True),
        RuffAnalysisResult(),
        RadonAnalysisResult(maintainability_index=100.0),
        ExecutionResult(
            status=MetricStatus.VERIFIED,
            executed=True,
            tests_run=0,
        ),
    )

    functionality = result.categories[-1]
    assert functionality.status == MetricStatus.UNAVAILABLE
    assert functionality.earned_points is None
    assert functionality.max_points == 35.0
    assert result.evaluated_max_points == 65.0


def test_functionality_points_are_proportional_to_executed_passed_tests() -> None:
    result = ScoringEngine().score(
        ASTAnalysisResult(syntax_valid=True),
        RuffAnalysisResult(),
        RadonAnalysisResult(maintainability_index=100.0),
        ExecutionResult(
            status=MetricStatus.VERIFIED,
            executed=True,
            tests_run=4,
            tests_passed=3,
            tests_failed=1,
        ),
    )

    assert result.categories[-1].earned_points == 26.25


def test_skipped_tests_remain_in_the_functionality_score_denominator() -> None:
    result = ScoringEngine().score(
        ASTAnalysisResult(syntax_valid=True),
        RuffAnalysisResult(),
        RadonAnalysisResult(maintainability_index=100.0),
        ExecutionResult(
            status=MetricStatus.VERIFIED,
            executed=True,
            tests_run=3,
            tests_passed=2,
            tests_skipped=1,
        ),
    )

    functionality = result.categories[-1]
    assert functionality.earned_points == 35.0 * 2 / 3
    assert "1 skipped" in functionality.details


def test_all_skipped_tests_do_not_count_as_functionality_evidence() -> None:
    result = ScoringEngine().score(
        ASTAnalysisResult(syntax_valid=True),
        RuffAnalysisResult(),
        RadonAnalysisResult(maintainability_index=100.0),
        ExecutionResult(
            status=MetricStatus.VERIFIED,
            executed=True,
            tests_run=2,
            tests_skipped=2,
        ),
    )

    functionality = result.categories[-1]
    assert functionality.status == MetricStatus.UNAVAILABLE
    assert functionality.earned_points is None


def test_inconsistent_execution_totals_do_not_receive_functionality_points() -> None:
    result = ScoringEngine().score(
        ASTAnalysisResult(syntax_valid=True),
        RuffAnalysisResult(),
        RadonAnalysisResult(maintainability_index=100.0),
        ExecutionResult(
            status=MetricStatus.VERIFIED,
            executed=True,
            tests_run=2,
            tests_passed=2,
            tests_errors=1,
        ),
    )

    assert result.categories[-1].status == MetricStatus.FAILED
    assert result.categories[-1].earned_points is None


def test_ruff_deductions_are_capped_and_duplicate_findings_count_once() -> None:
    finding = CodeIssue(
        source="ruff",
        code="F401",
        message="Unused import",
        line=1,
        column=1,
        severity=Severity.WARNING,
    )
    syntax_finding = CodeIssue(
        source="ruff",
        code="invalid-syntax",
        message="Invalid syntax",
        line=1,
        column=1,
        severity=Severity.ERROR,
        category="syntax",
    )
    result = ScoringEngine().score(
        ASTAnalysisResult(status=MetricStatus.VERIFIED, syntax_valid=False),
        RuffAnalysisResult(
            status=MetricStatus.VERIFIED,
            issues=[finding, finding, syntax_finding],
        ),
        RadonAnalysisResult(status=MetricStatus.UNAVAILABLE),
        ExecutionResult(status=MetricStatus.DISABLED),
    )

    assert result.categories[0].earned_points == 0.0
    assert result.categories[1].earned_points == 28.0
    assert "1 unique" in result.categories[1].details


def test_radon_index_is_scaled_to_maintainability_category() -> None:
    result = ScoringEngine().score(
        ASTAnalysisResult(syntax_valid=True),
        RuffAnalysisResult(),
        RadonAnalysisResult(maintainability_index=50.0),
        ExecutionResult(status=MetricStatus.DISABLED),
    )

    assert result.categories[2].earned_points == 10.0

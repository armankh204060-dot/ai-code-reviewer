"""Tests for conservative, informational AST complexity estimates."""

from __future__ import annotations

from src.analyzers import ComplexityEstimator
from src.models import MetricStatus


def test_complexity_estimator_reports_nested_loop_estimate() -> None:
    source = "for left in items:\n    for right in items:\n        pass\n"

    result = ComplexityEstimator().estimate(source)

    assert result.status == MetricStatus.ESTIMATED
    assert result.max_loop_depth == 2
    assert result.estimated_time.startswith("O(n^2)")
    assert result.scored is False
    assert any("assumes" in reason for reason in result.reasoning)


def test_complexity_estimator_marks_unbounded_while_as_unknown() -> None:
    result = ComplexityEstimator().estimate("while condition:\n    update()\n")

    assert result.estimated_time.startswith("Unknown")
    assert any("iteration bound" in reason for reason in result.reasoning)


def test_complexity_estimator_marks_recursion_as_unknown() -> None:
    result = ComplexityEstimator().estimate(
        "def factorial(n):\n    return n * factorial(n - 1)\n"
    )

    assert result.has_recursion is True
    assert result.estimated_time.startswith("Unknown")
    assert result.estimated_space.startswith("Unknown")


def test_complexity_estimator_does_not_count_default_argument_call_as_recursion() -> None:
    result = ComplexityEstimator().estimate("def calculate(value=calculate()):\n    return 1\n")

    assert result.has_recursion is False
    assert result.estimated_time.startswith("O(1)")


def test_complexity_estimator_detects_comprehension_space_growth() -> None:
    result = ComplexityEstimator().estimate("squares = [value * value for value in values]\n")

    assert result.max_loop_depth == 1
    assert result.estimated_time.startswith("O(n)")
    assert result.estimated_space.startswith("O(n)")


def test_complexity_estimator_marks_invalid_source_unavailable() -> None:
    result = ComplexityEstimator().estimate("def broken(:\n    pass\n")

    assert result.status == MetricStatus.UNAVAILABLE
    assert result.estimated_time.startswith("Unavailable")
    assert result.scored is False

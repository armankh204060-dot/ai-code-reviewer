"""Tests for Radon static metrics."""

from __future__ import annotations

from src.analyzers import RadonAnalyzer
from src.models import MetricStatus


def test_radon_analyzer_reports_verified_metrics() -> None:
    source = "def choose(value):\n    if value:\n        return 1\n    return 0\n"

    result = RadonAnalyzer().analyze(source)

    assert result.status == MetricStatus.VERIFIED
    assert result.maintainability_index is not None
    assert result.mi_rank in {"A", "B", "C"}
    assert result.average_complexity is not None
    assert result.max_complexity == 2
    assert result.functions[0].name == "choose"
    assert result.functions[0].lineno == 1
    assert result.functions[0].complexity == 2


def test_radon_analyzer_marks_invalid_python_metrics_unavailable() -> None:
    result = RadonAnalyzer().analyze("def broken(:\n    pass\n")

    assert result.status == MetricStatus.UNAVAILABLE
    assert result.maintainability_index is None
    assert result.error_message is not None

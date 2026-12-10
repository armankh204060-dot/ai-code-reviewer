"""Tests for Ruff's non-executing static analysis integration."""

from __future__ import annotations

from src.analyzers import RuffAnalyzer
from src.models import MetricStatus, Severity


def test_ruff_analyzer_reports_lint_findings_with_locations() -> None:
    result = RuffAnalyzer().analyze("import os\n")

    assert result.status == MetricStatus.VERIFIED
    finding = next(issue for issue in result.issues if issue.code == "F401")
    assert finding.line == 1
    assert finding.severity == Severity.WARNING
    assert finding.confidence == "detected"


def test_ruff_analyzer_marks_syntax_error_as_error() -> None:
    result = RuffAnalyzer().analyze("def broken(:\n    pass\n")

    assert result.status == MetricStatus.VERIFIED
    finding = next(issue for issue in result.issues if issue.code == "invalid-syntax")
    assert finding.line == 1
    assert finding.severity == Severity.ERROR
    assert finding.category == "syntax"


def test_ruff_analyzer_reports_missing_executable(monkeypatch) -> None:
    monkeypatch.setattr("src.analyzers.ruff_analyzer.shutil.which", lambda _: None)
    monkeypatch.setattr(
        "src.analyzers.ruff_analyzer.Path.is_file",
        lambda _: False,
    )

    result = RuffAnalyzer().analyze("value = 1\n")

    assert result.status == MetricStatus.UNAVAILABLE
    assert result.error_message == "Ruff executable was not found."

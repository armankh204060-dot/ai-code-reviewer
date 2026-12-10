"""Tests for safe Python AST analysis."""

from __future__ import annotations

from src.analyzers import ASTAnalyzer
from src.models import MetricStatus, Severity


def test_ast_analyzer_reports_structure_without_execution() -> None:
    source = (
        "import os\n"
        "from pathlib import Path\n"
        "\n"
        "class Example:\n"
        "    def build(self, value):\n"
        "        result = value\n"
        "        return result\n"
    )

    result = ASTAnalyzer().analyze(source)

    assert result.status == MetricStatus.VERIFIED
    assert result.syntax_valid is True
    assert result.line_count == 7
    assert result.non_empty_lines == 6
    assert result.functions == ["build"]
    assert result.classes == ["Example"]
    assert result.imports == ["os", "pathlib.Path"]
    assert result.variables == ["result"]


def test_ast_analyzer_returns_precise_syntax_error() -> None:
    result = ASTAnalyzer().analyze("def broken(:\n    pass\n")

    assert result.status == MetricStatus.VERIFIED
    assert result.syntax_valid is False
    assert result.issues[0].severity == Severity.ERROR
    assert result.issues[0].code == "AST_SYNTAX_ERROR"
    assert result.issues[0].line == 1
    assert result.issues[0].column is not None
    assert result.functions == []


def test_ast_analyzer_handles_null_bytes_without_raising() -> None:
    result = ASTAnalyzer().analyze("x = 1\x00")

    assert result.status == MetricStatus.VERIFIED
    assert result.syntax_valid is False
    assert result.issues[0].severity == Severity.ERROR

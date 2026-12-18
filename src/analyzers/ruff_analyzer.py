"""Ruff integration that checks source from stdin without executing it."""

from __future__ import annotations

import json
import shutil
import subprocess  # nosec B404 - controlled local executable; no shell
import sys
from pathlib import Path
from typing import Any

from src.models import CodeIssue, MetricStatus, RuffAnalysisResult, Severity

_ERROR_CODES = {"E999", "F821", "F823", "invalid-syntax"}


class RuffAnalyzer:
    """Run Ruff's static checker safely against an in-memory source string."""

    def __init__(self, *, timeout_seconds: float = 10.0) -> None:
        self.timeout_seconds = timeout_seconds

    def analyze(self, source_code: str) -> RuffAnalysisResult:
        executable = self._find_executable()
        if executable is None:
            return RuffAnalysisResult(
                status=MetricStatus.UNAVAILABLE,
                error_message="Ruff executable was not found.",
            )

        command = [
            str(executable),
            "check",
            "--output-format",
            "json",
            "--stdin-filename",
            "submission.py",
            "-",
        ]
        try:
            completed = subprocess.run(  # nosec B603 - fixed argv, shell disabled, bounded timeout
                command,
                input=source_code,
        encoding="utf-8",
        errors="replace",
                capture_output=True,
                text=True,
                check=False,
                shell=False,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            return RuffAnalysisResult(
                status=MetricStatus.FAILED,
                error_message=f"Ruff exceeded the {self.timeout_seconds:g}-second timeout.",
            )
        except OSError as exc:
            return RuffAnalysisResult(
                status=MetricStatus.FAILED,
                error_message=f"Unable to run Ruff: {exc}",
            )

        try:
            diagnostics = json.loads(completed.stdout)
        except json.JSONDecodeError:
            details = completed.stderr.strip() or "Ruff returned invalid JSON."
            return RuffAnalysisResult(
                status=MetricStatus.FAILED,
                error_message=details[:500],
            )

        if completed.returncode not in (0, 1) or not isinstance(diagnostics, list):
            details = completed.stderr.strip() or "Ruff could not analyze the source."
            return RuffAnalysisResult(
                status=MetricStatus.FAILED,
                error_message=details[:500],
            )

        issues = [self._to_issue(diagnostic) for diagnostic in diagnostics]
        return RuffAnalysisResult(status=MetricStatus.VERIFIED, issues=issues)

    @staticmethod
    def _find_executable() -> Path | None:
        executable_name = "ruff.exe" if sys.platform == "win32" else "ruff"
        environment_executable = shutil.which("ruff")
        if environment_executable:
            return Path(environment_executable)

        sibling_executable = Path(sys.executable).with_name(executable_name)
        if sibling_executable.is_file():
            return sibling_executable
        return None

    @staticmethod
    def _to_issue(diagnostic: Any) -> CodeIssue:
        code = str(diagnostic.get("code") or "RUFF_UNKNOWN")
        message = str(diagnostic.get("message") or "Ruff reported an issue.")
        location = diagnostic.get("location") or {}
        row = location.get("row")
        column = location.get("column")
        return CodeIssue(
            source="ruff",
            code=code,
            message=message,
            line=row if isinstance(row, int) and row > 0 else None,
            column=column if isinstance(column, int) and column > 0 else None,
            severity=Severity.ERROR if code in _ERROR_CODES else Severity.WARNING,
            category="syntax" if code in {"E999", "invalid-syntax"} else (
                "correctness" if code in _ERROR_CODES else "style"
            ),
            confidence="detected",
        )


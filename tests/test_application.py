"""Integration tests for the application-level Phase 1-5 service composition."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.application import CodeReviewApplication
from src.config import AppConfig
from src.models import AIReviewResult, ExecutionResult, MetricStatus
from src.validators import InputValidationError


class _FakeSandbox:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def execute(
        self,
        source_code: str,
        test_code: str = "",
        filename: str = "submission.py",
    ) -> ExecutionResult:
        self.calls.append((source_code, test_code, filename))
        return ExecutionResult(
            status=MetricStatus.VERIFIED,
            executed=True,
            tests_run=1,
            tests_passed=1,
            exit_code=0,
            stdout="1 passed",
        )


class _FakeAIReviewer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def review(self, source_code: str, filename: str = "submission.py") -> AIReviewResult:
        self.calls.append((source_code, filename))
        return AIReviewResult(
            status=MetricStatus.ESTIMATED,
            summary="Mock advisory summary",
            potential_bugs=["Possible input edge case."],
        )


def test_review_integrates_analysis_execution_ai_and_history(tmp_path: Path) -> None:
    sandbox = _FakeSandbox()
    ai_reviewer = _FakeAIReviewer()
    application = CodeReviewApplication(
        AppConfig(
            app_db_path=tmp_path / "reviews.db",
            docker_enabled=True,
            gemini_api_key="fake-test-key",
        ),
        sandbox_runner=sandbox,
        ai_reviewer=ai_reviewer,
    )
    source_code = "def add(left, right):\n    return left + right\n"
    test_code = "def test_add():\n    assert add(2, 3) == 5\n"

    outcome = application.review(
        source_code,
        test_code,
        "sample.py",
        run_in_sandbox=True,
    )

    assert outcome.saved_record is not None
    assert outcome.persistence_error is None
    assert outcome.report.ast_result.syntax_valid is True
    assert outcome.report.ruff_result.status == MetricStatus.VERIFIED
    assert outcome.report.radon_result.status == MetricStatus.VERIFIED
    assert outcome.report.complexity_estimate.status == MetricStatus.ESTIMATED
    assert outcome.report.execution_result.tests_passed == 1
    assert outcome.report.ai_review.summary == "Mock advisory summary"
    assert outcome.report.score.earned_points > 0
    assert sandbox.calls == [(source_code, test_code, "sample.py")]
    assert ai_reviewer.calls == [(source_code, "sample.py")]
    assert application.get_saved_report(outcome.saved_record.id) == outcome.saved_record.report
    assert application.history()[0] == outcome.saved_record


def test_language_bug_findings_are_saved_and_returned_in_review(tmp_path: Path) -> None:
    application = CodeReviewApplication(
        AppConfig(app_db_path=tmp_path / "reviews.db"), ai_reviewer=_FakeAIReviewer()
    )
    outcome = application.review("if (value == 1) { return; }", filename="sample.js")
    assert outcome.report.bug_analysis.findings[0].rule_id == "JS_LOOSE_EQUALITY"
    saved = application.get_saved_report(outcome.saved_record.id)
    assert saved is not None
    assert saved.bug_analysis == outcome.report.bug_analysis


def test_analysis_does_not_invoke_execution_unless_requested(tmp_path: Path) -> None:
    sandbox = _FakeSandbox()
    application = CodeReviewApplication(
        AppConfig(app_db_path=tmp_path / "reviews.db", docker_enabled=True),
        sandbox_runner=sandbox,
        ai_reviewer=_FakeAIReviewer(),
    )

    outcome = application.review("value = 1")

    assert outcome.report.execution_result.status == MetricStatus.DISABLED
    assert outcome.report.execution_result.executed is False
    assert sandbox.calls == []


def test_docker_disabled_configuration_fails_closed_in_integrated_service(
    tmp_path: Path,
) -> None:
    application = CodeReviewApplication(
        AppConfig(app_db_path=tmp_path / "reviews.db", docker_enabled=False),
        ai_reviewer=_FakeAIReviewer(),
    )

    outcome = application.review("value = 1", run_in_sandbox=True)

    assert outcome.report.execution_result.status == MetricStatus.DISABLED
    assert outcome.report.execution_result.executed is False


def test_invalid_input_is_rejected_before_review_services_run(tmp_path: Path) -> None:
    sandbox = _FakeSandbox()
    ai_reviewer = _FakeAIReviewer()
    application = CodeReviewApplication(
        AppConfig(app_db_path=tmp_path / "reviews.db", max_code_bytes=1024),
        sandbox_runner=sandbox,
        ai_reviewer=ai_reviewer,
    )

    with pytest.raises(InputValidationError):
        application.review("x" * 1025)

    assert sandbox.calls == []
    assert ai_reviewer.calls == []
    assert application.history() == []

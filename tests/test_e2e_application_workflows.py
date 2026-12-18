from __future__ import annotations

import pytest

from src.application import CodeReviewApplication
from src.config import load_config
from src.models import AIReviewResult, ExecutionResult, MetricStatus
from src.validators import InputValidationError


class FakeAIReviewer:
    def review(self, source_code: str, filename: str = "submission.py"):
        return AIReviewResult(
            status=MetricStatus.DISABLED,
            summary="AI review disabled in E2E test.",
        )


class FakeSandbox:
    def __init__(self):
        self.calls = []

    def execute(self, source_code, test_code="", filename="submission.py"):
        self.calls.append((source_code, test_code, filename))
        return ExecutionResult(
            status=MetricStatus.VERIFIED,
            executed=True,
            exit_code=0,
            tests_run=1,
            tests_passed=1,
        )


@pytest.fixture
def application(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "e2e_reviews.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")

    config = load_config()
    sandbox = FakeSandbox()

    app = CodeReviewApplication(
        config,
        ai_reviewer=FakeAIReviewer(),
        sandbox_runner=sandbox,
    )
    return app, sandbox


def test_e2e_python_review_creates_complete_report(application):
    app, _ = application

    outcome = app.review(
        "def answer():\n    return 42\n",
        filename="answer.py",
    )

    report = outcome.report

    assert report.filename == "answer.py"
    assert report.source_code == "def answer():\n    return 42\n"
    assert report.ast_result.syntax_valid is True
    assert report.ai_review.status == MetricStatus.DISABLED
    assert report.execution_result.executed is False
    assert report.score is not None


def test_e2e_review_is_saved_to_history(application):
    app, _ = application

    outcome = app.review(
        "def total():\n    return 10\n",
        filename="total.py",
    )

    assert outcome.saved_record is not None
    records = app.history()

    assert len(records) == 1


def test_e2e_invalid_file_extension_is_rejected(application):
    app, _ = application

    with pytest.raises(InputValidationError):
        app.review(
            "print('not allowed')",
            filename="source.invalid",
        )


def test_e2e_sandbox_is_not_called_by_default(application):
    app, sandbox = application

    outcome = app.review(
        "def safe():\n    return True\n",
        filename="safe.py",
    )

    assert sandbox.calls == []
    assert outcome.report.execution_result.executed is False


def test_e2e_sandbox_is_called_only_when_explicitly_requested(application):
    app, sandbox = application

    source = "def answer():\n    return 42\n"
    tests = "def test_answer():\n    assert answer() == 42\n"

    outcome = app.review(
        source,
        tests,
        "answer.py",
        run_in_sandbox=True,
    )

    assert len(sandbox.calls) == 1
    assert sandbox.calls[0] == (source, tests, "answer.py")
    assert outcome.report.execution_result.executed is True
    assert outcome.report.execution_result.exit_code == 0


def test_e2e_multiple_reviews_are_kept_in_history(application):
    app, _ = application

    app.review("value = 1\n", filename="first.py")
    app.review("value = 2\n", filename="second.py")

    records = app.history()

    assert len(records) == 2

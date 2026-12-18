"""Streamlit startup and user-workflow tests using Streamlit's AppTest harness."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import app as app_module
from src.models import (
    AIReviewResult,
    DockerCommandDiagnostics,
    ExecutionResult,
    MetricStatus,
)


def test_app_preserves_expanded_sidebar_state(monkeypatch) -> None:
    page_config: dict[str, object] = {}
    fake_streamlit = type(
        "FakeStreamlit",
        (),
        {
            "set_page_config": staticmethod(lambda **kwargs: page_config.update(kwargs)),
            "session_state": {},
        },
    )()
    monkeypatch.setattr(app_module, "st", fake_streamlit)
    monkeypatch.setattr(app_module, "_apply_theme", lambda: None)
    monkeypatch.setattr(app_module, "_apply_premium_overrides", lambda dark=False: None)
    monkeypatch.setattr(app_module, "_apply_hybrid_shell", lambda: None)
    monkeypatch.setattr(app_module, "load_config", lambda: object())
    monkeypatch.setattr(app_module, "CodeReviewApplication", lambda config: object())
    monkeypatch.setattr(app_module, "_render_sidebar", lambda config: "Dashboard")
    monkeypatch.setattr(app_module, "_render_dashboard", lambda application: None)

    app_module.main()

    assert page_config["initial_sidebar_state"] == "expanded"


def _app_test() -> AppTest:
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    return AppTest.from_file(str(app_path))


def _open_page(app: AppTest, page: str = "Code Analyzer") -> AppTest:
    key = f"nav-{page.lower().replace(' ', '-')}"
    app.button(key=key).click().run()
    return app


def test_streamlit_app_starts_with_fail_closed_settings(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "reviews.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "ui-test-secret")

    app = _app_test().run()

    assert not app.exception
    assert any("Your Code. Reviewed Smarter." in element.value for element in app.markdown)
    assert app.session_state["navigation"] == "Dashboard"
    assert app.button(key="nav-code-analyzer")
    assert "ui-test-secret" not in str(app._tree)
    assert any(button.label == "Open New Code Review" for button in app.button)
    assert all(button.label != "GitHub" for button in app.button)
    assert "GitHub" not in str(app._tree)


def test_dashboard_quick_action_opens_analyzer(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "reviews.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    app = _app_test().run()

    next(button for button in app.button if button.label == "Open New Code Review").click().run()

    assert not app.exception
    assert app.session_state["navigation"] == "Code Analyzer"
    assert app.text_area(key="source_code_input")


def test_history_execution_filter_checks_test_outcomes() -> None:
    report = SimpleNamespace(
        execution_result=ExecutionResult(
            status=MetricStatus.VERIFIED,
            executed=True,
            exit_code=1,
            tests_run=2,
            tests_passed=1,
            tests_failed=1,
        )
    )

    assert app_module._matches_execution_filter(report, "Successful") is False
    assert app_module._matches_execution_filter(report, "Failed") is True
    assert app_module._matches_execution_filter(report, "Not executed") is False


@pytest.mark.parametrize(
    ("page", "heading"),
    [
        ("AI Review", "AI Review"),
        ("Execution Center", "Execution Center"),
        ("Code Quality", "Code Quality"),
        ("Settings", "Settings"),
    ],
)
def test_navigation_views_render_without_a_current_report(
    monkeypatch,
    tmp_path: Path,
    page: str,
    heading: str,
) -> None:
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "reviews.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")

    app = _open_page(_app_test().run(), page)

    assert not app.exception
    assert app.title[0].value == heading
    if page != "Settings":
        assert any(button.label == "Open Code Analyzer" for button in app.button)


def test_user_can_submit_source_save_history_and_download_pdf(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "reviews.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    app = _open_page(_app_test().run())
    app.text_area(key="source_code_input").set_value("def answer():\n    return 42\n")

    app.button(key="analyze_button").click().run()

    assert not app.exception
    assert app.session_state["current_report"].filename == "submission.py"
    assert app.session_state["current_report"].execution_result.status.value == "disabled"
    assert any("Review complete and saved" in element.value for element in app.success)
    assert app.get("download_button")[0].label == "Download PDF report"

    report = app.session_state["current_report"]
    assert report.ast_result.syntax_valid
    assert report.ruff_result.status.value == "verified"
    assert report.radon_result.status.value == "verified"
    assert report.complexity_estimate.status.value == "estimated"
    assert report.ai_review.status.value == "disabled"
    assert report.execution_result.executed is False

    _open_page(app, "Review History")
    assert app.selectbox[0].label == "Execution result"
    assert app.selectbox[1].label == "Select a saved review"
    assert app.get("download_button")[0].label == "Download PDF report"

    recalled_report = app.session_state["current_report"]
    assert recalled_report.submission_id is not None
    assert recalled_report.filename == report.filename
    assert recalled_report.source_code == report.source_code


def test_ai_review_provider_error_details_are_displayed_without_secrets(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "reviews.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "ui-test-secret")

    class _FailedGeminiReviewer:
        def __init__(self, config) -> None:
            self.config = config

        def review(self, source_code: str, filename: str) -> AIReviewResult:
            return AIReviewResult(
                status=MetricStatus.FAILED,
                model_name=self.config.gemini_model,
                error_message="Gemini authentication failed: invalid credential [REDACTED]",
                api_error_code=401,
                api_error_status="UNAUTHENTICATED",
            )

    monkeypatch.setattr("src.application.GeminiCodeReviewer", _FailedGeminiReviewer)
    app = _open_page(_app_test().run())
    app.text_area(key="source_code_input").set_value("value = 1\n")
    app.button(key="analyze_button").click().run()

    assert not app.exception
    assert any("HTTP 401" in element.value for element in app.markdown)
    assert any("invalid credential [REDACTED]" in info.value for info in app.info)
    assert "ui-test-secret" not in str(app._tree)


def test_uploaded_python_file_is_loaded_and_reviewed(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "reviews.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    app = _open_page(_app_test().run())

    app.file_uploader[0].set_value(
        ("uploaded.py", b"def uploaded():\n    return 7\n", "text/x-python")
    ).run()
    assert app.session_state["submission_filename"] == "uploaded.py"
    assert "def uploaded" in app.text_area(key="source_code_input").value

    app.button(key="analyze_button").click().run()

    assert not app.exception
    assert app.session_state["current_report"].filename == "uploaded.py"
    assert app.session_state["current_report"].execution_result.executed is False


def test_enabled_sandbox_checkbox_requests_execution_and_reports_failure(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "reviews.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    calls: list[tuple[str, str, str]] = []

    class _UnavailableSandbox:
        def __init__(self, config) -> None:
            self.config = config

        def execute(
            self,
            source_code: str,
            test_code: str = "",
            filename: str = "submission.py",
        ) -> ExecutionResult:
            calls.append((source_code, test_code, filename))
            return ExecutionResult(
                status=MetricStatus.UNAVAILABLE,
                reason="Docker daemon is unavailable; code was not executed.",
                readiness_diagnostics=DockerCommandDiagnostics(
                    return_code=1,
                    stderr="daemon unavailable",
                ),
            )

    monkeypatch.setattr("src.application.DockerSandboxRunner", _UnavailableSandbox)
    app = _open_page(_app_test().run())

    sandbox_checkbox = next(
        item for item in app.checkbox
        if item.label == "Run in the Docker sandbox"
    )
    assert sandbox_checkbox.label == "Run in the Docker sandbox"
    assert sandbox_checkbox.value is False
    assert sandbox_checkbox.disabled is False

    source_code = "print('isolated')\n"
    sandbox_checkbox.set_value(True)
    app.text_area(key="source_code_input").set_value(source_code)
    app.button(key="analyze_button").click().run()

    result = app.session_state["current_report"].execution_result
    assert calls == [(source_code, "", "submission.py")]
    assert result.status == MetricStatus.UNAVAILABLE
    assert result.executed is False
    assert any("Docker daemon is unavailable" in element.value for element in app.error)
    assert "Docker readiness diagnostics" in str(app._tree)
    assert any("Return code: 1" in element.value for element in app.caption)


def test_sandbox_timeout_cleanup_diagnostics_are_displayed(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "reviews.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "")

    class _TimedOutSandbox:
        def __init__(self, config) -> None:
            self.config = config

        def execute(
            self,
            source_code: str,
            test_code: str = "",
            filename: str = "submission.py",
        ) -> ExecutionResult:
            return ExecutionResult(
                status=MetricStatus.FAILED,
                executed=True,
                timed_out=True,
                reason="Sandbox execution exceeded its time limit.",
                cleanup_diagnostics=DockerCommandDiagnostics(
                    return_code=17,
                    stderr="Docker cleanup denied",
                ),
            )

    monkeypatch.setattr("src.application.DockerSandboxRunner", _TimedOutSandbox)
    app = _open_page(_app_test().run())
    next(
        item for item in app.checkbox
        if item.label == "Run in the Docker sandbox"
    ).set_value(True)
    app.text_area(key="source_code_input").set_value("print('timeout')\n")
    app.button(key="analyze_button").click().run()

    assert not app.exception
    assert "Docker cleanup diagnostics" in str(app._tree)
    assert any("Return code: 17" in element.value for element in app.caption)
    assert any("Docker cleanup denied" in element.value for element in app.code)


def test_empty_source_is_reported_without_crashing(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "reviews.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    app = _open_page(_app_test().run())

    app.button(key="analyze_button").click().run()

    assert not app.exception
    assert any("Source code cannot be empty" in element.value for element in app.error)
    assert "current_report" not in app.session_state


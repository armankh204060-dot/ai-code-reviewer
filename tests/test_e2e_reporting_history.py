from __future__ import annotations

import pytest

from src.application import CodeReviewApplication
from src.config import load_config
from src.models import AIReviewResult, MetricStatus
from src.reporting import generate_pdf_report


class E2EAIReviewer:
    def review(self, source_code: str, filename: str = "submission.py"):
        return AIReviewResult(
            status=MetricStatus.DISABLED,
            summary="AI provider disabled during automated E2E test.",
        )


@pytest.fixture
def app_instance(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DB_PATH", str(tmp_path / "reporting_e2e.db"))
    monkeypatch.setenv("DOCKER_ENABLED", "false")
    monkeypatch.setenv("GEMINI_API_KEY", "")

    return CodeReviewApplication(
        load_config(),
        ai_reviewer=E2EAIReviewer(),
    )


def test_e2e_saved_report_can_be_loaded_from_history(app_instance):
    outcome = app_instance.review(
        "def calculate():\n    return 6 * 7\n",
        filename="calculate.py",
    )

    assert outcome.saved_record is not None

    records = app_instance.history(limit=10)

    assert len(records) == 1
    assert records[0].report.filename == "calculate.py"
    assert records[0].report.source_code == "def calculate():\n    return 6 * 7\n"


def test_e2e_pdf_export_returns_valid_pdf_bytes(app_instance):
    outcome = app_instance.review(
        "def greet():\n    return 'hello'\n",
        filename="greet.py",
    )

    pdf_data = generate_pdf_report(outcome.report)

    assert isinstance(pdf_data, bytes)
    assert pdf_data.startswith(b"%PDF")
    assert len(pdf_data) > 500


def test_e2e_multiple_reports_remain_independent_in_history(app_instance):
    first = app_instance.review(
        "first_value = 100\n",
        filename="first.py",
    )
    second = app_instance.review(
        "second_value = 200\n",
        filename="second.py",
    )

    assert first.saved_record is not None
    assert second.saved_record is not None

    reports = [record.report for record in app_instance.history(limit=10)]
    filenames = {report.filename for report in reports}

    assert filenames == {"first.py", "second.py"}

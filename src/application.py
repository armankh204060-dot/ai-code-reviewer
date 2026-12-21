"""Application-level composition of analyzers, sandbox, AI review, and storage."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Protocol

from src.ai import GeminiCodeReviewer
from src.analyzers import (
    ASTAnalyzer,
    ComplexityEstimator,
    LanguageBugAnalyzer,
    MultiLanguageComplexityEstimator,
    RadonAnalyzer,
    RuffAnalyzer,
)
from src.analyzers.universal_analyzer import UniversalAnalyzer
from src.config import AppConfig
from src.languages.compiler_analyzer import CompilerAnalyzer
from src.models import (
    AIReviewResult,
    ASTAnalysisResult,
    ExecutionResult,
    Language,
    MetricStatus,
    RadonAnalysisResult,
    ReviewReport,
    RuffAnalysisResult,
)
from src.sandbox import DockerSandboxRunner
from src.scoring import ScoringEngine
from src.security_analyzer import SecurityAnalyzer
from src.storage import ReviewRecord, SQLiteReviewRepository
from src.validators import validate_submission


class _SandboxRunner(Protocol):
    def execute(
        self,
        source_code: str,
        test_code: str = "",
        filename: str = "submission.py",
    ) -> ExecutionResult: ...


class _AIReviewer(Protocol):
    def review(
        self,
        source_code: str,
        filename: str = "submission.py",
    ) -> AIReviewResult: ...


@dataclass(frozen=True)
class ReviewOutcome:
    """A completed report and whether it was persisted to local history."""

    report: ReviewReport
    saved_record: ReviewRecord | None
    persistence_error: str | None = None


class CodeReviewApplication:
    """Run all project review services without executing source on the host."""

    def __init__(
        self,
        config: AppConfig,
        *,
        repository: SQLiteReviewRepository | None = None,
        sandbox_runner: _SandboxRunner | None = None,
        ai_reviewer: _AIReviewer | None = None,
        user_id: str | None = None,
        is_admin: bool = False,
    ) -> None:
        self.config = config
        self.repository = repository or SQLiteReviewRepository(config.app_db_path)
        self.user_id = user_id
        self.is_admin = is_admin
        self.sandbox_runner = sandbox_runner or DockerSandboxRunner(config)
        self.ai_reviewer = ai_reviewer or GeminiCodeReviewer(config)
        # Pass the authenticated application identity to Gemini quota tracking.
        if hasattr(self.ai_reviewer, "user_id"):
            self.ai_reviewer.user_id = str(self.user_id or "anonymous")
        self.ast_analyzer = ASTAnalyzer()
        self.ruff_analyzer = RuffAnalyzer()
        self.radon_analyzer = RadonAnalyzer()
        self.complexity_estimator = ComplexityEstimator()
        self.multilanguage_complexity_estimator = MultiLanguageComplexityEstimator()
        self.compiler_analyzer = CompilerAnalyzer()
        self.security_analyzer = SecurityAnalyzer()
        self.language_bug_analyzer = LanguageBugAnalyzer()
        self.universal_analyzer = UniversalAnalyzer()
        self.scoring_engine = ScoringEngine()

    def review(
        self,
        source_code: str,
        test_code: str = "",
        filename: str = "submission.py",
        *,
        run_in_sandbox: bool = False,
        run_ai_review: bool = True,
    ) -> ReviewOutcome:
        """Validate and analyze source, optionally requesting isolated Docker execution."""
        submission = validate_submission(
            source_code,
            test_code,
            filename,
            max_code_bytes=self.config.max_code_bytes,
            max_tests_bytes=self.config.max_tests_bytes,
        )
        if submission.language == Language.PYTHON:
            ast_result = self.ast_analyzer.analyze(submission.source_code)
            ruff_result = self.ruff_analyzer.analyze(submission.source_code)
            radon_result = self.radon_analyzer.analyze(submission.source_code)
            complexity_estimate = self.complexity_estimator.estimate(submission.source_code)
        else:
            compiler_result = self.compiler_analyzer.analyze(
                submission.source_code,
                submission.filename,
            )

            available = compiler_result["available"]
            valid = compiler_result["valid"]
            message = str(compiler_result["message"])

            compiler_issues = compiler_result.get("issues", [])

            ast_result = ASTAnalysisResult(
                status=(MetricStatus.VERIFIED if available else MetricStatus.UNAVAILABLE),
                syntax_valid=bool(valid),
                syntax_error=None if valid or compiler_issues else message,
                issues=compiler_issues,
            )

            reason = (
                f"Python-specific analysis is not available for {submission.language.value} files."
            )

            ruff_result = RuffAnalysisResult(
                status=MetricStatus.UNAVAILABLE,
                error_message=reason,
            )
            radon_result = RadonAnalysisResult(
                status=MetricStatus.UNAVAILABLE,
                error_message=reason,
            )
            complexity_estimate = self.multilanguage_complexity_estimator.estimate(
                submission.source_code, submission.filename
            )

        if submission.language != Language.PYTHON:
            execution_result = ExecutionResult(
                status=MetricStatus.UNAVAILABLE,
                reason="Docker execution is currently supported only for Python.",
            )
        elif run_in_sandbox:
            execution_result = self.sandbox_runner.execute(
                submission.source_code,
                submission.test_code,
                submission.filename,
            )
        else:
            execution_result = ExecutionResult(
                status=MetricStatus.DISABLED,
                reason="Docker code execution was not requested.",
            )
        if run_ai_review:
            ai_review = self.ai_reviewer.review(
                submission.source_code,
                submission.filename,
            )
        else:
            ai_review = AIReviewResult(
                status=MetricStatus.DISABLED,
                error_message="AI review was disabled for this review.",
            )
        universal_analysis = self.universal_analyzer.analyze(
            submission.source_code,
            submission.filename,
        )
        security_result = self.security_analyzer.analyze(
            submission.source_code,
            submission.filename,
        )
        bug_analysis = self.language_bug_analyzer.analyze(
            submission.source_code, submission.language
        )
        score = self.scoring_engine.score(
            ast_result,
            ruff_result,
            radon_result,
            execution_result,
        )
        report = ReviewReport(
            filename=submission.filename,
            language=submission.language,
            source_code=submission.source_code,
            test_code=submission.test_code,
            ast_result=ast_result,
            ruff_result=ruff_result,
            radon_result=radon_result,
            complexity_estimate=complexity_estimate,
            execution_result=execution_result,
            score=score,
            ai_review=ai_review,
            security_result=security_result,
            bug_analysis=bug_analysis,
            universal_analysis=universal_analysis,
        )
        try:
            if self.user_id is None:
                saved_record = self.repository.create(report)
            else:
                saved_record = self.repository.create(
                    report, user_id=self.user_id
                )
        except (OSError, sqlite3.Error):
            return ReviewOutcome(
                report=report,
                saved_record=None,
                persistence_error="The review completed but could not be saved to local history.",
            )
        return ReviewOutcome(report=report, saved_record=saved_record)


    def generate_fix(
        self,
        source_code: str,
        filename: str,
        review_findings: list[str] | None = None,
    ) -> dict[str, object]:
        """Generate an AI correction without executing or changing source files."""
        method = getattr(self.ai_reviewer, "generate_fix", None)
        if not callable(method):
            return {
                "success": False,
                "error": "The configured AI reviewer does not support Auto-Fix.",
            }
        return method(
            source_code,
            filename,
            review_findings=review_findings,
        )

    def history(self, *, limit: int = 20) -> list[ReviewRecord]:
        """Return recent saved review records for the current account."""
        if self.user_id is None:
            return self.repository.list(limit=limit)
        return self.repository.list(
            limit=limit, user_id=self.user_id, is_admin=self.is_admin
        )

    def dashboard_metrics(self) -> dict[str, int | float]:
        """Return dashboard aggregates for the current account."""
        if self.user_id is None:
            return self.repository.dashboard_metrics()
        return self.repository.dashboard_metrics(
            user_id=self.user_id, is_admin=self.is_admin
        )

    def get_saved_report(self, review_id: str) -> ReviewReport | None:
        """Load a saved report visible to the current account."""
        if self.user_id is None:
            record = self.repository.get(review_id)
        else:
            record = self.repository.get(
                review_id, user_id=self.user_id, is_admin=self.is_admin
            )
        return record.report if record is not None else None

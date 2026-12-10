"""Transparent, partial scoring based only on available verified analysis results."""

from __future__ import annotations

from src.models import (
    ASTAnalysisResult,
    CodeIssue,
    ExecutionResult,
    MetricStatus,
    RadonAnalysisResult,
    RuffAnalysisResult,
    ScoreBreakdown,
    ScoreCategory,
    Severity,
)

_SYNTAX_CODES = {"E999", "invalid-syntax"}


class ScoringEngine:
    """Combine non-overlapping verified signals into a transparent score out of 100."""

    SYNTAX_POINTS = 15.0
    RUFF_POINTS = 30.0
    RADON_POINTS = 20.0
    TEST_POINTS = 35.0

    def score(
        self,
        ast_result: ASTAnalysisResult,
        ruff_result: RuffAnalysisResult,
        radon_result: RadonAnalysisResult,
        execution_result: ExecutionResult,
    ) -> ScoreBreakdown:
        categories = [
            self._syntax_category(ast_result),
            self._ruff_category(ast_result, ruff_result),
            self._radon_category(radon_result),
            self._test_category(execution_result),
        ]
        evaluated_categories = [
            category for category in categories if category.earned_points is not None
        ]
        earned_points = sum(category.earned_points or 0.0 for category in evaluated_categories)
        evaluated_max_points = sum(category.max_points for category in evaluated_categories)
        return ScoreBreakdown(
            earned_points=earned_points,
            evaluated_max_points=evaluated_max_points,
            overall_max_points=100.0,
            is_partial=evaluated_max_points < 100.0,
            categories=categories,
            notes=[
                "Unavailable categories are excluded from the evaluated maximum, "
                "not counted as zero.",
                "Functionality points require verified execution of at least one test.",
                "AST-based time/space estimates may not be accurate for every Python program "
                "and are not scored.",
                "Syntax findings from Ruff are not counted again when AST syntax "
                "analysis is verified.",
            ],
        )

    def _syntax_category(self, result: ASTAnalysisResult) -> ScoreCategory:
        if result.status != MetricStatus.VERIFIED:
            return self._unavailable_category(
                "Syntax validity",
                self.SYNTAX_POINTS,
                result.status,
                "Syntax validity could not be verified; this category is excluded from the score.",
            )
        earned = self.SYNTAX_POINTS if result.syntax_valid else 0.0
        details = (
            "Source syntax check passed."
            if result.syntax_valid
            else "Source syntax is invalid; no syntax-validity points were awarded."
        )
        return ScoreCategory(
            name="Syntax validity",
            status=MetricStatus.VERIFIED,
            earned_points=earned,
            max_points=self.SYNTAX_POINTS,
            details=details,
        )

    def _ruff_category(
        self,
        ast_result: ASTAnalysisResult,
        result: RuffAnalysisResult,
    ) -> ScoreCategory:
        if result.status != MetricStatus.VERIFIED:
            return self._unavailable_category(
                "Static analysis (Ruff)",
                self.RUFF_POINTS,
                result.status,
                "Ruff findings are unavailable; this category is excluded from the score.",
            )

        unique_issues: dict[tuple[str, int | None, int | None, str], CodeIssue] = {}
        for issue in result.issues:
            if ast_result.status == MetricStatus.VERIFIED and issue.code in _SYNTAX_CODES:
                continue
            key = (issue.code, issue.line, issue.column, issue.message)
            unique_issues.setdefault(key, issue)

        penalty = sum(self._ruff_penalty(issue) for issue in unique_issues.values())
        earned = max(0.0, self.RUFF_POINTS - penalty)
        details = (
            "Ruff reported no scored findings."
            if not unique_issues
            else (
                f"{len(unique_issues)} unique Ruff finding(s); "
                f"deductions capped at {self.RUFF_POINTS:g} points."
            )
        )
        return ScoreCategory(
            name="Static analysis (Ruff)",
            status=MetricStatus.VERIFIED,
            earned_points=earned,
            max_points=self.RUFF_POINTS,
            details=details,
        )

    @staticmethod
    def _ruff_penalty(issue: CodeIssue) -> float:
        if issue.severity == Severity.ERROR:
            return 8.0
        if issue.severity == Severity.WARNING:
            return 2.0
        return 0.0

    def _radon_category(self, result: RadonAnalysisResult) -> ScoreCategory:
        if result.status != MetricStatus.VERIFIED:
            return self._unavailable_category(
                "Maintainability (Radon MI)",
                self.RADON_POINTS,
                result.status,
                "Radon maintainability metrics are unavailable; this category is "
                "excluded from the score.",
            )
        if result.maintainability_index is None:
            return self._unavailable_category(
                "Maintainability (Radon MI)",
                self.RADON_POINTS,
                MetricStatus.UNAVAILABLE,
                "Radon did not provide a maintainability index; this category is "
                "excluded from the score.",
            )

        earned = self.RADON_POINTS * result.maintainability_index / 100.0
        return ScoreCategory(
            name="Maintainability (Radon MI)",
            status=MetricStatus.VERIFIED,
            earned_points=earned,
            max_points=self.RADON_POINTS,
            details=(
                f"Radon maintainability index {result.maintainability_index:.2f}/100 "
                f"scaled to {earned:.2f}/{self.RADON_POINTS:g} points."
            ),
        )

    def _test_category(self, result: ExecutionResult) -> ScoreCategory:
        if result.status != MetricStatus.VERIFIED:
            return self._unavailable_category(
                "Functionality & Tests",
                self.TEST_POINTS,
                result.status,
                "Test execution was not verified; no functionality points were awarded.",
            )
        if not result.executed:
            return self._unavailable_category(
                "Functionality & Tests",
                self.TEST_POINTS,
                MetricStatus.FAILED,
                "Execution is marked verified but no code was executed; no points were awarded.",
            )
        if result.tests_run <= 0:
            return self._unavailable_category(
                "Functionality & Tests",
                self.TEST_POINTS,
                MetricStatus.UNAVAILABLE,
                "No tests ran; this category is excluded from the score.",
            )
        reported_test_count = (
            result.tests_passed
            + result.tests_failed
            + result.tests_errors
            + result.tests_skipped
        )
        if reported_test_count != result.tests_run:
            return self._unavailable_category(
                "Functionality & Tests",
                self.TEST_POINTS,
                MetricStatus.FAILED,
                "Reported test totals are inconsistent; this category is excluded from the score.",
            )
        if result.tests_passed + result.tests_failed + result.tests_errors == 0:
            return self._unavailable_category(
                "Functionality & Tests",
                self.TEST_POINTS,
                MetricStatus.UNAVAILABLE,
                "No test executed; skipped and expected-failure tests do not provide "
                "functionality evidence.",
            )

        earned = self.TEST_POINTS * result.tests_passed / result.tests_run
        return ScoreCategory(
            name="Functionality & Tests",
            status=MetricStatus.VERIFIED,
            earned_points=earned,
            max_points=self.TEST_POINTS,
            details=(
                f"{result.tests_passed} of {result.tests_run} executed test(s) passed "
                f"({result.tests_skipped} skipped); "
                f"scored {earned:.2f}/{self.TEST_POINTS:g} points."
            ),
        )

    @staticmethod
    def _unavailable_category(
        name: str,
        max_points: float,
        status: MetricStatus,
        details: str,
    ) -> ScoreCategory:
        return ScoreCategory(
            name=name,
            status=status,
            earned_points=None,
            max_points=max_points,
            details=details,
        )

"""Typed data models separating verified analysis metrics from estimates and AI output."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MetricStatus(StrEnum):
    """Explicit provenance and availability status for each analysis stage."""

    VERIFIED = "verified"
    ESTIMATED = "estimated"
    UNAVAILABLE = "unavailable"
    DISABLED = "disabled"
    FAILED = "failed"


class Severity(StrEnum):
    """Normalized severity levels for static findings."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"
    WARNING = "warning"
    ERROR = "error"


class Language(StrEnum):
    """Supported source languages."""

    PYTHON = "python"
    C = "c"
    CPP = "cpp"
    JAVA = "java"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    HTML = "html"
    CSS = "css"
    SQL = "sql"
    GO = "go"
    RUST = "rust"
    PHP = "php"
    RUBY = "ruby"
    KOTLIN = "kotlin"
    SWIFT = "swift"
    DART = "dart"
    R = "r"
    SHELL = "shell"
    POWERSHELL = "powershell"
    LUA = "lua"
    CSHARP = "csharp"
    SCALA = "scala"
    GROOVY = "groovy"
    PERL = "perl"
    ELIXIR = "elixir"
    ERLANG = "erlang"
    CLOJURE = "clojure"
    HASKELL = "haskell"
    JULIA = "julia"
    OBJECTIVE_C = "objective-c"
    ASSEMBLY = "assembly"
    ZIG = "zig"
    SOLIDITY = "solidity"
    OCAML = "ocaml"
    FSHARP = "fsharp"
    VISUAL_BASIC = "visual-basic"
    MATLAB = "matlab"
    FORTRAN = "fortran"
    COBOL = "cobol"
    VLANG = "vlang"
    NIM = "nim"
    DLANG = "dlang"
    CRYSTAL = "crystal"
    RACKET = "racket"
    LISP = "lisp"


class SubmissionInput(BaseModel):
    """Validated user submission payload."""

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(default="submission.py", min_length=1)
    source_code: str = Field(..., min_length=1)
    test_code: str = Field(default="")
    language: Language = Field(default=Language.PYTHON)


class CodeIssue(BaseModel):
    """Single static analysis finding from AST or Ruff."""

    model_config = ConfigDict(extra="forbid")

    source: Literal["ast", "ruff", "compiler"]
    code: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)
    line: int | None = Field(default=None, ge=1)
    column: int | None = Field(default=None, ge=1)
    severity: Severity = Field(default=Severity.WARNING)
    category: str = Field(default="general")
    confidence: Literal["detected", "potential"] = Field(default="detected")


class ASTAnalysisResult(BaseModel):
    """Verified structural and syntax inspection produced via Python's ast module."""

    model_config = ConfigDict(extra="forbid")

    status: MetricStatus = Field(default=MetricStatus.VERIFIED)
    syntax_valid: bool
    syntax_error: str | None = None
    line_count: int = Field(default=0, ge=0)
    non_empty_lines: int = Field(default=0, ge=0)
    functions: list[str] = Field(default_factory=list)
    classes: list[str] = Field(default_factory=list)
    imports: list[str] = Field(default_factory=list)
    variables: list[str] = Field(default_factory=list)
    issues: list[CodeIssue] = Field(default_factory=list)


class RuffAnalysisResult(BaseModel):
    """Verified lint/static-bug findings produced by Ruff."""

    model_config = ConfigDict(extra="forbid")

    status: MetricStatus = Field(default=MetricStatus.VERIFIED)
    issues: list[CodeIssue] = Field(default_factory=list)
    error_message: str | None = None


class RadonFunctionMetric(BaseModel):
    """Cyclomatic complexity metric for an individual function or method."""

    model_config = ConfigDict(extra="forbid")

    name: str
    lineno: int = Field(..., ge=1)
    complexity: int = Field(..., ge=1)
    rank: str = Field(..., min_length=1)


class RadonAnalysisResult(BaseModel):
    """Verified maintainability and cyclomatic complexity metrics from Radon."""

    model_config = ConfigDict(extra="forbid")

    status: MetricStatus = Field(default=MetricStatus.VERIFIED)
    maintainability_index: float | None = Field(default=None, ge=0.0, le=100.0)
    mi_rank: str | None = None
    average_complexity: float | None = Field(default=None, ge=0.0)
    max_complexity: int | None = Field(default=None, ge=0)
    functions: list[RadonFunctionMetric] = Field(default_factory=list)
    error_message: str | None = None


class ComplexityEstimate(BaseModel):
    """Static heuristic Big-O estimate (informational only; never used to score)."""

    model_config = ConfigDict(extra="forbid")

    status: MetricStatus = Field(default=MetricStatus.ESTIMATED)
    estimated_time: str = Field(default="Unavailable")
    estimated_space: str = Field(default="Unavailable")
    max_loop_depth: int = Field(default=0, ge=0)
    has_recursion: bool = Field(default=False)
    reasoning: list[str] = Field(default_factory=list)
    disclaimer: str = Field(
        default=(
            "AST-based heuristic estimates only; they may not be accurate for every Python "
            "program, are not mathematically guaranteed, and are never scored."
        )
    )
    scored: Literal[False] = False


class DockerCommandDiagnostics(BaseModel):
    """Bounded, sanitized result of a Docker readiness or cleanup command."""

    model_config = ConfigDict(extra="forbid")

    return_code: int | None = None
    timed_out: bool = False
    stdout: str = ""
    stderr: str = ""
    error: str | None = None


class ExecutionResult(BaseModel):
    """Result of isolated Docker code/test execution (never executed on host)."""

    model_config = ConfigDict(extra="forbid")

    status: MetricStatus
    executed: bool = False
    tests_run: int = Field(default=0, ge=0)
    tests_passed: int = Field(default=0, ge=0)
    tests_failed: int = Field(default=0, ge=0)
    tests_errors: int = Field(default=0, ge=0)
    tests_skipped: int = Field(default=0, ge=0)
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    duration_ms: float | None = Field(default=None, ge=0.0)
    timed_out: bool = False
    reason: str | None = None
    readiness_diagnostics: DockerCommandDiagnostics | None = None
    cleanup_diagnostics: DockerCommandDiagnostics | None = None

    @property
    def successful(self) -> bool:
        """Return whether execution completed with a zero exit and every test passed."""
        reported_test_count = (
            self.tests_passed + self.tests_failed + self.tests_errors + self.tests_skipped
        )
        return (
            self.status == MetricStatus.VERIFIED
            and self.executed
            and self.exit_code == 0
            and reported_test_count == self.tests_run
            and self.tests_passed == self.tests_run
        )


class AICodeSuggestion(BaseModel):
    """Unverified AI-proposed code change; this code is never executed automatically."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)
    code: str = Field(..., min_length=1)


class ScoreCategory(BaseModel):
    """Transparent scoring breakdown for a single evaluation dimension."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    status: MetricStatus
    earned_points: float | None = Field(default=None, ge=0.0)
    max_points: float = Field(..., gt=0.0)
    details: str = Field(..., min_length=1)


class ScoreBreakdown(BaseModel):
    """Transparent score out of 100 built strictly from verified, non-overlapping signals."""

    model_config = ConfigDict(extra="forbid")

    earned_points: float = Field(..., ge=0.0, le=100.0)
    evaluated_max_points: float = Field(..., ge=0.0, le=100.0)
    overall_max_points: float = Field(default=100.0)
    is_partial: bool = False
    categories: list[ScoreCategory] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class AIReviewResult(BaseModel):
    """Advisory AI-generated review clearly separated from verified tool metrics."""

    model_config = ConfigDict(extra="forbid")

    status: MetricStatus
    is_ai_generated: Literal[True] = True
    model_name: str | None = None
    summary: str = ""
    code_explanation: str = ""
    strengths: list[str] = Field(default_factory=list)
    potential_bugs: list[str] = Field(default_factory=list)
    code_quality_issues: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)
    security_notes: list[str] = Field(default_factory=list)
    code_suggestions: list[AICodeSuggestion] = Field(default_factory=list)
    error_message: str | None = None
    api_error_code: int | None = Field(default=None, ge=100, le=599)
    api_error_status: str | None = None


class SecurityFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)
    line: int | None = Field(default=None, ge=1)
    severity: Severity = Field(default=Severity.WARNING)
    category: str = Field(default="security")
    confidence: Literal["detected", "potential"] = Field(default="potential")


class SecurityAnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: MetricStatus = Field(default=MetricStatus.UNAVAILABLE)
    findings: list[SecurityFinding] = Field(default_factory=list)
    files_scanned: int = Field(default=0, ge=0)
    error_message: str | None = None


class BugFinding(BaseModel):
    """Language-specific static bug warning with explicit heuristic provenance."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str = Field(..., min_length=1)
    language: Language
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    severity: Severity
    line: int = Field(..., ge=1)
    code_snippet: str
    confidence: Literal["confirmed", "high", "medium", "low"]
    suggested_fix: str = Field(..., min_length=1)
    source: Literal["compiler", "linter", "heuristic"] = "heuristic"


class BugAnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[BugFinding] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ReviewReport(BaseModel):
    """Complete analysis report combining verified results, estimates, and AI review."""

    model_config = ConfigDict(extra="forbid")

    submission_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    filename: str
    language: Language = Field(default=Language.PYTHON)
    source_code: str
    test_code: str = ""
    ast_result: ASTAnalysisResult
    ruff_result: RuffAnalysisResult
    radon_result: RadonAnalysisResult
    complexity_estimate: ComplexityEstimate
    execution_result: ExecutionResult
    score: ScoreBreakdown
    ai_review: AIReviewResult
    security_result: SecurityAnalysisResult = Field(default_factory=SecurityAnalysisResult)
    bug_analysis: BugAnalysisResult = Field(default_factory=BugAnalysisResult)
    universal_analysis: dict[str, object] = Field(default_factory=dict)

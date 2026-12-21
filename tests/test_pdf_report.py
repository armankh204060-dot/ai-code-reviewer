"""Tests for complete PDF review report generation."""

from __future__ import annotations

import base64
import zlib
from datetime import UTC, datetime

from src.models import (
    AICodeSuggestion,
    AIReviewResult,
    ASTAnalysisResult,
    BugAnalysisResult,
    BugFinding,
    CodeIssue,
    ComplexityEstimate,
    DockerCommandDiagnostics,
    ExecutionResult,
    MetricStatus,
    RadonAnalysisResult,
    ReviewReport,
    RuffAnalysisResult,
    ScoreBreakdown,
)
from src.reporting.pdf_report import generate_pdf_report


def make_report() -> ReviewReport:
    return ReviewReport(
        created_at=datetime(2026, 12, 4, tzinfo=UTC),
        filename="sample.py",
        source_code="def add(a, b):\n    return a + b\n",
        ast_result=ASTAnalysisResult(
            syntax_valid=True,
            line_count=2,
            non_empty_lines=2,
            issues=[
                CodeIssue(
                    source="ast",
                    code="AST_NOTE",
                    message="AST finding",
                    line=1,
                )
            ],
        ),
        ruff_result=RuffAnalysisResult(
            status=MetricStatus.VERIFIED,
            issues=[
                CodeIssue(
                    source="ruff",
                    code="F401",
                    message="Unused import",
                    line=1,
                )
            ],
        ),
        radon_result=RadonAnalysisResult(
            status=MetricStatus.VERIFIED,
            maintainability_index=92.5,
            mi_rank="A",
            average_complexity=1.0,
            max_complexity=1,
        ),
        complexity_estimate=ComplexityEstimate(
            estimated_time="O(1)",
            estimated_space="O(1)",
            reasoning=["No loops detected."],
        ),
        execution_result=ExecutionResult(
            status=MetricStatus.VERIFIED,
            executed=True,
            tests_run=3,
            tests_passed=1,
            tests_failed=1,
            tests_skipped=1,
            exit_code=1,
            stdout="1 failed, 1 passed",
            stderr="test failure detail",
            readiness_diagnostics=DockerCommandDiagnostics(
                return_code=0,
                stdout="27.0.3",
            ),
            cleanup_diagnostics=DockerCommandDiagnostics(
                return_code=17,
                stderr="cleanup denied",
            ),
        ),
        score=ScoreBreakdown(
            earned_points=70,
            evaluated_max_points=100,
            is_partial=False,
            categories=[],
        ),
        ai_review=AIReviewResult(
            status=MetricStatus.ESTIMATED,
            model_name="gemini-2.5-flash",
            summary="Review summary",
            code_explanation="Adds two values.",
            potential_bugs=["Possible overflow for very large values."],
            code_quality_issues=["No type hints."],
            improvements=["Add type hints."],
            security_notes=["AI security note."],
            code_suggestions=[
                AICodeSuggestion(
                    title="Typed addition",
                    rationale="Make the contract explicit.",
                    code="def add(a: int, b: int) -> int:\n    return a + b",
                )
            ],
        ),
        bug_analysis=BugAnalysisResult(
            findings=[
                BugFinding(
                    rule_id="JS_LOOSE_EQUALITY",
                    language="javascript",
                    title="Loose equality",
                    description="Type coercion may affect this branch.",
                    severity="low",
                    line=3,
                    code_snippet="if (x == 1)",
                    confidence="high",
                    suggested_fix="Use strict equality after confirming types.",
                )
            ]
        ),
    )


def test_pdf_contains_all_report_sections_and_is_downloadable_bytes() -> None:
    pdf = generate_pdf_report(make_report())
    page_text = _decode_page_text(pdf)

    assert pdf.startswith(b"%PDF-")
    assert pdf.rstrip().endswith(b"%%EOF")
    for section in (
        b"AI Code Reviewer Report",
        b"Score",
        b"AST Analyzer Findings",
        b"Ruff Findings",
        b"Radon Maintainability and Cyclomatic Complexity",
        b"Heuristic Time and Space Complexity Estimates",
        b"Radon does not",
        b"Big-O",
        b"Estimated time complexity",
        b"may not be accurate for every Python program",
        b"Test Execution",
        b"1 skipped",
        b"Docker readiness diagnostics",
        b"Docker cleanup diagnostics",
        b"cleanup denied",
        b"AI-Generated Review \\(Advisory\\)",
        b"Language-Specific Bug Heuristics",
        b"JS_LOOSE_EQUALITY",
        b"Use strict equality",
        b"Typed addition",
        b"-> int:",
        b"not executed",
    ):
        assert section in page_text
    assert b"-&gt;" not in page_text



def test_pdf_contains_universal_analysis_section_and_heuristic_details() -> None:
    report = make_report().model_copy(
        update={
            "universal_analysis": {
                "status": "estimated",
                "analysis_kind": "language-neutral lexical analysis",
                "language": "py",
                "coverage_note": "Cross-language metrics are heuristic.",
                "metrics": {
                    "total_lines": 42,
                    "approx_function_declarations": 3,
                    "potential_performance_findings": 1,
                },
                "findings": [
                    {
                        "id": "POTENTIAL_NESTED_LOOP",
                        "severity": "medium",
                        "line": 12,
                        "confidence": "potential",
                        "message": "Potential nested iteration detected.",
                    }
                ],
                "recommendations": [
                    "Inspect nested control flow and consider smaller functions."
                ],
                "score": None,
                "score_note": (
                    "No universal numeric score is calculated from heuristics."
                ),
            }
        }
    )

    pdf = generate_pdf_report(report)
    page_text = _decode_page_text(pdf)

    assert pdf.startswith(b"%PDF-")
    for section in (
        b"Universal Cross-Language Analysis",
        b"Code Metrics",
        b"Total Lines",
        b"42",
        b"Heuristic Findings",
        b"POTENTIAL_NESTED_LOOP",
        b"Potential nested iteration detected.",
        b"Improvement Recommendations",
        b"Inspect nested control flow",
        b"No universal numeric score",
        b"not confirmed bugs or vulnerabilities",
        b"Review findings",
        b"manually.",
    ):
        assert section in page_text, f"Missing PDF content: {section!r}"


def test_pdf_handles_disabled_ai_and_non_ascii_report_text() -> None:
    report = make_report().model_copy(
        update={
            "ai_review": AIReviewResult(
                status=MetricStatus.DISABLED,
                error_message="No key configured",
            ),
            "filename": "example-☃.py",
        }
    )

    pdf = generate_pdf_report(report)

    assert pdf.startswith(b"%PDF-")
    page_text = _decode_page_text(pdf)
    assert b"No key configured" in page_text
    assert b"\\u2603" in page_text


def _decode_page_text(pdf: bytes) -> bytes:
    page_streams: list[bytes] = []
    position = 0
    while True:
        marker = pdf.find(b"\nstream\n", position)
        if marker < 0:
            break
        stream_start = marker + len(b"\nstream\n")
        stream_end = pdf.find(b"endstream", stream_start)
        assert stream_end >= 0
        encoded = pdf[stream_start:stream_end].strip()
        compressed = base64.a85decode(b"<~" + encoded, adobe=True)
        page_streams.append(zlib.decompress(compressed))
        position = stream_end + len(b"endstream")
    return b"\n".join(page_streams)

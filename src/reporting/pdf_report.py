"""Download-ready PDF generation for complete review reports."""

from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, StyleSheet1, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.flowables import Flowable

from src.models import CodeIssue, ReviewReport

_MAX_SECTION_CHARS = 20_000
_ACCENT = colors.HexColor("#2457A7")


def generate_pdf_report(report: ReviewReport) -> bytes:
    """Render a complete review report as PDF bytes suitable for a download response."""
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.75 * inch,
        leftMargin=0.75 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
        title=f"Code Review - {report.filename}",
        author="AI Code Reviewer",
    )
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            "ReportTitle",
            parent=styles["Title"],
            textColor=_ACCENT,
            alignment=TA_CENTER,
            spaceAfter=12,
        )
    )
    styles.add(
        ParagraphStyle(
            "ReportHeading",
            parent=styles["Heading2"],
            textColor=_ACCENT,
            spaceBefore=12,
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            "ReportCode",
            parent=styles["Code"],
            fontName="Courier",
            fontSize=7,
            leading=9,
            backColor=colors.HexColor("#F3F5F8"),
            borderPadding=6,
            spaceBefore=4,
            spaceAfter=8,
        )
    )
    story = [
        Paragraph("AI Code Reviewer Report", styles["ReportTitle"]),
        Paragraph(f"File: {_paragraph_text(report.filename)}", styles["Normal"]),
        Paragraph(
            f"Created: {_paragraph_text(report.created_at.isoformat())}",
            styles["Normal"],
        ),
        Spacer(1, 10),
    ]

    _append_score(story, report, styles)
    _append_findings(
        story,
        (
            "AST Analyzer Findings"
            if report.language.value == "python"
            else f"{report.language.value.title()} Compiler Findings"
        ),
        report.ast_result.issues,
        report.ast_result.status.value,
        report.ast_result.syntax_error,
        styles,
    )
    _append_findings(
        story,
        "Ruff Findings",
        report.ruff_result.issues,
        report.ruff_result.status.value,
        report.ruff_result.error_message,
        styles,
    )
    _append_security(story, report, styles)
    _append_bug_findings(story, report, styles)
    _append_universal_analysis(story, report, styles)
    _append_radon(story, report, styles)

    _append_complexity(story, report, styles)
    _append_execution(story, report, styles)
    _append_ai_review(story, report, styles)

    document.build(story)
    return buffer.getvalue()


def _append_security(
    story: list[Flowable],
    report: ReviewReport,
    styles: StyleSheet1,
) -> None:
    result = report.security_result
    story.append(Paragraph("Deterministic Security Scan", styles["ReportHeading"]))
    story.append(
        Paragraph(
            f"Status: {_paragraph_text(result.status.value)}; "
            f"files scanned: {result.files_scanned}; "
            f"total findings: {len(result.findings)}",
            styles["Normal"],
        )
    )
    if result.error_message:
        story.append(Paragraph(_paragraph_text(result.error_message), styles["Normal"]))

    if not result.findings:
        story.append(Paragraph("No matching security patterns detected.", styles["Normal"]))
    else:
        for finding in result.findings:
            location = f"line {finding.line}" if finding.line else "location unavailable"
            story.append(
                Paragraph(
                    f"<b>{_paragraph_text(finding.code)}</b> "
                    f"({_paragraph_text(finding.severity.value)}, {location}): "
                    f"{_paragraph_text(finding.message)}",
                    styles["BodyText"],
                )
            )

    story.append(
        Paragraph(
            "Note: Pattern-based checks only. This is not a complete security audit. "
            "Findings require manual verification.",
            styles["Normal"],
        )
    )


def _append_universal_analysis(
    story: list[Flowable],
    report: ReviewReport,
    styles: StyleSheet1,
) -> None:
    """Append clearly labelled cross-language heuristic analysis to the PDF."""
    result = report.universal_analysis or {}

    story.append(
        Paragraph("Universal Cross-Language Analysis", styles["ReportHeading"])
    )

    if not result:
        story.append(
            Paragraph("Universal analysis data is not available.", styles["Normal"])
        )
        return

    status = str(result.get("status", "not available"))
    analysis_kind = str(result.get("analysis_kind", "not specified"))

    story.append(
        Paragraph(
            f"Status: {_paragraph_text(status)}; "
            f"Analysis type: {_paragraph_text(analysis_kind)}",
            styles["Normal"],
        )
    )

    coverage_note = result.get("coverage_note")
    if coverage_note:
        story.append(
            Paragraph(
                f"<b>Coverage:</b> {_paragraph_text(str(coverage_note))}",
                styles["BodyText"],
            )
        )

    metrics = result.get("metrics", {})
    if isinstance(metrics, dict) and metrics:
        story.append(Paragraph("Code Metrics", styles["Heading3"]))
        rows = [
            [
                Paragraph("<b>Metric</b>", styles["BodyText"]),
                Paragraph("<b>Value</b>", styles["BodyText"]),
            ]
        ]
        for key, value in list(metrics.items())[:30]:
            rows.append(
                [
                    Paragraph(
                        _paragraph_text(str(key).replace("_", " ").title()),
                        styles["BodyText"],
                    ),
                    Paragraph(_paragraph_text(str(value)), styles["BodyText"]),
                ]
            )

        table = Table(rows, colWidths=[3.5 * inch, 2.2 * inch], repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF7")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), _ACCENT),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D5DCE5")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(table)
        story.append(Spacer(1, 6))

    findings = result.get("findings", [])
    story.append(Paragraph("Heuristic Findings", styles["Heading3"]))

    if isinstance(findings, list) and findings:
        for finding in findings[:100]:
            if not isinstance(finding, dict):
                continue

            finding_id = str(finding.get("id", "HEURISTIC_SIGNAL"))
            severity = str(finding.get("severity", "unspecified"))
            line = finding.get("line", "unavailable")
            confidence = str(finding.get("confidence", "unspecified"))
            message = str(finding.get("message", "No description available."))

            story.append(
                Paragraph(
                    f"<b>{_paragraph_text(finding_id)}</b> "
                    f"({_paragraph_text(severity)}, line {_paragraph_text(str(line))}, "
                    f"{_paragraph_text(confidence)}): "
                    f"{_paragraph_text(message)}",
                    styles["BodyText"],
                )
            )
        if len(findings) > 100:
            story.append(
                Paragraph("Additional findings omitted from this PDF.", styles["Normal"])
            )
    else:
        story.append(
            Paragraph("No matching heuristic findings detected.", styles["Normal"])
        )

    recommendations = result.get("recommendations", [])
    story.append(Paragraph("Improvement Recommendations", styles["Heading3"]))

    if isinstance(recommendations, list) and recommendations:
        _append_list(
            story,
            [str(item) for item in recommendations[:50]],
            styles,
        )
    else:
        story.append(
            Paragraph("No additional recommendations reported.", styles["Normal"])
        )

    score_note = result.get("score_note")
    if score_note:
        story.append(
            Paragraph(
                f"<b>Scoring note:</b> {_paragraph_text(str(score_note))}",
                styles["BodyText"],
            )
        )

    story.append(
        Paragraph(
            "Important: These are language-neutral lexical heuristics, not confirmed "
            "bugs or vulnerabilities. They do not replace language-specific parsers, "
            "compilers, linters, security audits, or runtime profiling. "
            "Review findings manually.",
            styles["Normal"],
        )
    )


def _append_bug_findings(story: list[Flowable], report: ReviewReport, styles: StyleSheet1) -> None:
    result = report.bug_analysis
    story.append(Paragraph("Language-Specific Bug Heuristics", styles["ReportHeading"]))
    story.append(
        Paragraph(
            "These are heuristic warnings and require review; they are not confirmed bugs.",
            styles["Normal"],
        )
    )
    if not result.findings:
        story.append(Paragraph("No matching bug patterns detected.", styles["Normal"]))
    for finding in result.findings:
        story.append(
            _paragraph(
                f"<b>{_paragraph_text(finding.rule_id)}</b> "
                f"({_paragraph_text(finding.severity.value)}, line {finding.line}, "
                f"{_paragraph_text(finding.confidence)}): {_paragraph_text(finding.title)}. "
                f"{_paragraph_text(finding.description)} Suggested fix: "
                f"{_paragraph_text(finding.suggested_fix)}<br/>Code: "
                f"{_paragraph_text(finding.code_snippet)}",
                styles["BodyText"],
            )
        )
    for limitation in result.limitations:
        story.append(Paragraph(_paragraph_text(limitation), styles["Normal"]))


def _append_score(
    story: list[Flowable],
    report: ReviewReport,
    styles: StyleSheet1,
) -> None:
    score = report.score
    story.append(Paragraph("Score", styles["ReportHeading"]))
    story.append(
        Paragraph(
            f"<b>{score.earned_points:.2f} / {score.evaluated_max_points:.2f}</b> "
            f"evaluated points (overall maximum {score.overall_max_points:.2f})"
            f"{' - partial evaluation' if score.is_partial else ''}",
            styles["Normal"],
        )
    )
    rows = [
        [
            "Category",
            "Status",
            "Earned",
            "Maximum",
            "Details",
        ]
    ]
    for category in score.categories:
        earned = "Not scored" if category.earned_points is None else f"{category.earned_points:.2f}"
        rows.append(
            [
                _paragraph(category.name, styles["BodyText"]),
                _paragraph(category.status.value, styles["BodyText"]),
                _paragraph(earned, styles["BodyText"]),
                _paragraph(f"{category.max_points:.2f}", styles["BodyText"]),
                _paragraph(category.details, styles["BodyText"]),
            ]
        )
    table = Table(
        rows,
        colWidths=[1.25 * inch, 0.65 * inch, 0.7 * inch, 0.7 * inch, 2.95 * inch],
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _ACCENT),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#C8CFD8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F8FA")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.extend([table, Spacer(1, 8)])


def _append_findings(
    story: list[Flowable],
    title: str,
    issues: list[CodeIssue],
    status: str,
    error_message: str | None,
    styles: StyleSheet1,
) -> None:
    story.append(Paragraph(title, styles["ReportHeading"]))
    story.append(Paragraph(f"Analysis status: {_paragraph_text(status)}", styles["Normal"]))
    if error_message:
        story.append(Paragraph(_paragraph_text(error_message), styles["Normal"]))
    if not issues:
        story.append(Paragraph("No findings reported.", styles["Normal"]))
        return
    for issue in issues:
        location_parts = []
        if issue.line is not None:
            location_parts.append(f"line {issue.line}")
        if issue.column is not None:
            location_parts.append(f"column {issue.column}")
        location = ", ".join(location_parts) or "location unavailable"
        story.append(
            _paragraph(
                f"<b>{_paragraph_text(issue.code)}</b> "
                f"({_paragraph_text(issue.severity.value)}, {location}): "
                f"{_paragraph_text(issue.message)}",
                styles["BodyText"],
            )
        )


def _append_radon(
    story: list[Flowable],
    report: ReviewReport,
    styles: StyleSheet1,
) -> None:
    result = report.radon_result
    story.append(
        Paragraph(
            "Radon Maintainability and Cyclomatic Complexity",
            styles["ReportHeading"],
        )
    )
    story.append(
        Paragraph(
            f"Status: {_paragraph_text(result.status.value)}; "
            f"maintainability index: {_value(result.maintainability_index)}; "
            f"rank: {_value(result.mi_rank)}; "
            f"average cyclomatic complexity: {_value(result.average_complexity)}; "
            f"maximum cyclomatic complexity: {_value(result.max_complexity)}",
            styles["Normal"],
        )
    )
    if result.error_message:
        story.append(Paragraph(_paragraph_text(result.error_message), styles["Normal"]))
    if result.functions:
        metrics = ", ".join(
            f"{_pdf_text(function.name)} (line {function.lineno}, "
            f"cyclomatic complexity {function.complexity}, rank {function.rank})"
            for function in result.functions
        )
        story.append(Paragraph(f"Functions: {_paragraph_text(metrics)}", styles["BodyText"]))


def _append_complexity(
    story: list[Flowable],
    report: ReviewReport,
    styles: StyleSheet1,
) -> None:
    estimate = report.complexity_estimate
    story.append(
        Paragraph(
            "Heuristic Time and Space Complexity Estimates",
            styles["ReportHeading"],
        )
    )
    story.append(
        Paragraph(
            f"Estimated time complexity: {_paragraph_text(estimate.estimated_time)}; "
            f"estimated space complexity: {_paragraph_text(estimate.estimated_space)}; "
            f"maximum loop depth: {estimate.max_loop_depth}; "
            f"recursion detected: {estimate.has_recursion}. "
            "These heuristic estimates are separate from Radon's metrics; Radon does not "
            "calculate Big-O. "
            f"{_paragraph_text(estimate.disclaimer)}",
            styles["Normal"],
        )
    )
    _append_list(story, estimate.reasoning, styles)


def _append_execution(
    story: list[Flowable],
    report: ReviewReport,
    styles: StyleSheet1,
) -> None:
    result = report.execution_result
    story.append(Paragraph("Test Execution", styles["ReportHeading"]))
    story.append(
        Paragraph(
            f"Status: {_paragraph_text(result.status.value)}; "
            f"executed: {result.executed}; exit code: {_value(result.exit_code)}; "
            f"timed out: {result.timed_out}; duration: {_value(result.duration_ms)} ms. "
            f"Tests: {result.tests_run} run, {result.tests_passed} passed, "
            f"{result.tests_failed} failed, {result.tests_errors} errors, "
            f"{result.tests_skipped} skipped.",
            styles["Normal"],
        )
    )
    if result.reason:
        story.append(Paragraph(_paragraph_text(result.reason), styles["Normal"]))
    for label, diagnostics in (
        ("Docker readiness diagnostics", result.readiness_diagnostics),
        ("Docker cleanup diagnostics", result.cleanup_diagnostics),
    ):
        if diagnostics is None:
            continue
        story.append(Paragraph(label, styles["Heading3"]))
        story.append(
            Paragraph(
                f"Return code: {_value(diagnostics.return_code)}; "
                f"timed out: {diagnostics.timed_out}.",
                styles["Normal"],
            )
        )
        if diagnostics.error:
            story.append(Paragraph(_paragraph_text(diagnostics.error), styles["Normal"]))
        for output_label, output in (
            ("stdout", diagnostics.stdout),
            ("stderr", diagnostics.stderr),
        ):
            if output:
                story.append(Paragraph(output_label, styles["Normal"]))
                story.append(_code_block(output, styles))
    for label, output in (("stdout", result.stdout), ("stderr", result.stderr)):
        if output:
            story.append(Paragraph(label, styles["Heading3"]))
            story.append(_code_block(output, styles))


def _append_ai_review(
    story: list[Flowable],
    report: ReviewReport,
    styles: StyleSheet1,
) -> None:
    result = report.ai_review
    story.append(Paragraph("AI-Generated Review (Advisory)", styles["ReportHeading"]))
    story.append(
        Paragraph(
            "AI-generated findings and code suggestions are unverified and may be "
            "incorrect. They are separate from deterministic analyzer results; "
            "suggested code was not executed.",
            styles["Normal"],
        )
    )
    story.append(
        Paragraph(
            f"Status: {_paragraph_text(result.status.value)}; model: {_value(result.model_name)}",
            styles["Normal"],
        )
    )
    if result.error_message:
        story.append(Paragraph(_paragraph_text(result.error_message), styles["Normal"]))
    if result.summary:
        story.extend(
            [
                Paragraph("Summary", styles["Heading3"]),
                Paragraph(_paragraph_text(result.summary), styles["BodyText"]),
            ]
        )
    if result.code_explanation:
        story.extend(
            [
                Paragraph("Code Explanation", styles["Heading3"]),
                Paragraph(_paragraph_text(result.code_explanation), styles["BodyText"]),
            ]
        )
    for title, items in (
        ("Strengths", result.strengths),
        ("Potential Bugs (AI hypotheses)", result.potential_bugs),
        ("Code Quality Issues (AI hypotheses)", result.code_quality_issues),
        ("Improvement Opportunities", result.improvements),
        ("Security Notes (AI hypotheses)", result.security_notes),
    ):
        if items:
            story.append(Paragraph(title, styles["Heading3"]))
            _append_list(story, items, styles)
    for suggestion in result.code_suggestions:
        story.append(Paragraph(_paragraph_text(suggestion.title), styles["Heading3"]))
        story.append(Paragraph(_paragraph_text(suggestion.rationale), styles["BodyText"]))
        story.append(_code_block(suggestion.code, styles))


def _append_list(
    story: list[Flowable],
    items: list[str],
    styles: StyleSheet1,
) -> None:
    if not items:
        story.append(Paragraph("None reported.", styles["Normal"]))
        return
    for item in items:
        story.append(Paragraph(f"&bull; {_paragraph_text(item)}", styles["BodyText"]))


def _paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(text, style)


def _code_block(text: str, styles: StyleSheet1) -> Preformatted:
    safe_text = _pdf_text(text[:_MAX_SECTION_CHARS])
    if len(text) > _MAX_SECTION_CHARS:
        safe_text += "\n[report output truncated]"
    return Preformatted(
        safe_text,
        styles["ReportCode"],
        maxLineLength=100,
    )


def _paragraph_text(value: str) -> str:
    return escape(_pdf_text(value[:_MAX_SECTION_CHARS])).replace("\n", "<br/>")


def _pdf_text(value: str) -> str:
    return "".join(
        character if ord(character) < 128 else character.encode("unicode_escape").decode("ascii")
        for character in value
    )


def _value(value: object) -> str:
    return "Not available" if value is None else _paragraph_text(str(value))

"""Cross-language lexical analysis. All heuristic signals are explicitly labelled."""

from __future__ import annotations

import re
from pathlib import Path

FUNCTION = re.compile(
    r"(?m)^\s*(?:async\s+)?(?:function\s+\w+|def\s+\w+|fn\s+\w+|func\s+\w+|fun\s+\w+|\w+\s*\([^;{}]*\)\s*(?:\{|=>))"
)
TYPE = re.compile(
    r"(?m)^\s*(?:class|interface|struct|enum|trait|object|record|protocol|module)\s+\w+"
)
IMPORT = re.compile(
    r"(?m)^\s*(?:import\s+[^;]+;?|from\s+\S+\s+import\s+.+|#include\s*[<\"][^>\"]+[>\"]|using\s+[\w.]+;?)"
)
CONTROL = re.compile(r"\b(?:if|elif|for|while|case|catch|except|switch|match)\b|&&|\|\|")
SECRET = re.compile(
    r"(?i)(?:api[_-]?key|secret|password|passwd|token|private[_-]?key)\s*[:=]\s*(['\"][^'\"]{8,}['\"])"
)
RULES = (
    (
        "DYNAMIC_EVAL",
        re.compile(r"\b(?:eval|exec)\s*\("),
        "Dynamic evaluation can execute untrusted input.",
    ),
    (
        "SHELL_EXECUTION",
        re.compile(r"(?i)(?:os\.system\s*\(|shell\s*=\s*true|child_process\.exec\s*\()"),
        "Shell execution requires strict validation of untrusted arguments.",
    ),
    (
        "UNSAFE_DESERIALIZATION",
        re.compile(r"(?i)(?:pickle\.loads|yaml\.load\s*\(|unserialize\s*\()"),
        "Potentially unsafe deserialization; use safe loaders and validate data.",
    ),
)


class UniversalAnalyzer:
    def analyze(self, source: str, filename: str) -> dict:
        lines = source.splitlines()
        nonempty = [x for x in lines if x.strip()]
        comments = [x for x in lines if x.lstrip().startswith(("#", "//", "/*", "*", "--", "<!--"))]
        long_lines = [i for i, x in enumerate(lines, 1) if len(x) > 120]
        trailing = [i for i, x in enumerate(lines, 1) if x.rstrip() != x]
        controls = CONTROL.findall(source)
        findings = []
        for match in SECRET.finditer(source):
            findings.append(
                {
                    "id": "POSSIBLE_HARDCODED_SECRET",
                    "severity": "high",
                    "line": source.count("\n", 0, match.start()) + 1,
                    "confidence": "potential",
                    "message": (
                        "Possible hard-coded credential. Verify and move it "
                        "to a secret manager."
                    ),
                }
            )
        for rule, pattern, message in RULES:
            for match in pattern.finditer(source):
                findings.append(
                    {
                        "id": rule,
                        "severity": "medium",
                        "line": source.count("\n", 0, match.start()) + 1,
                        "confidence": "potential",
                        "message": message,
                    }
                )
        for line in long_lines[:100]:
            findings.append(
                {
                    "id": "LONG_LINE",
                    "severity": "low",
                    "line": line,
                    "confidence": "detected",
                    "message": "Line exceeds 120 characters; consider formatting.",
                }
            )
        for line in trailing[:100]:
            findings.append(
                {
                    "id": "TRAILING_WHITESPACE",
                    "severity": "low",
                    "line": line,
                    "confidence": "detected",
                    "message": "Trailing whitespace detected.",
                }
            )

        functions, types, imports = (
            FUNCTION.findall(source),
            TYPE.findall(source),
            IMPORT.findall(source),
        )

        # AICR_PERFORMANCE_MAINTAINABILITY_V3
        # Lexical warnings only: these patterns do not prove runtime complexity.
        performance_rules = [
            (
                "POTENTIAL_NESTED_LOOP",
                re.compile(
                    r"(?is)(?:for|while)\b[^\n{]*\{[\s\S]{0,1200}?"
                    r"(?:for|while)\b"
                ),
                (
                    "Potential nested iteration detected. Check whether the inner loop"
                    " repeats for every outer item."
                ),
            ),
            (
                "POTENTIAL_REPEATED_LINEAR_SEARCH",
                re.compile(
                    r"(?is)\b(?:for|while)\b[\s\S]{0,1000}?"
                    r"\b(?:contains|indexOf|find|includes)\s*\("
                ),
                (
                    "A search operation may occur inside a loop. Consider an indexed l"
                    "ookup or set/map where appropriate."
                ),
            ),
            (
                "POTENTIAL_REPEATED_STRING_CONCAT",
                re.compile(r"(?m)^\s*[A-Za-z_$][\w$]*\s*(?:\+=|\.\s*concat\s*\().*"),
                (
                    "Repeated string concatenation may create unnecessary allocations."
                    " Consider a builder or join operation."
                ),
            ),
            (
                "POTENTIAL_SYNC_WAIT",
                re.compile(
                    r"\b(?:sleep|Thread\.sleep|time\.sleep|"
                    r"waitFor|\.join)\s*\("
                ),
                (
                    "A blocking wait was detected. Verify that it does not block an as"
                    "ynchronous or request-processing path."
                ),
            ),
        ]

        for rule_id, pattern, message in performance_rules:
            for match in pattern.finditer(source):
                line_number = source.count("\n", 0, match.start()) + 1
                findings.append(
                    {
                        "id": rule_id,
                        "severity": "medium",
                        "line": line_number,
                        "confidence": "potential",
                        "message": message,
                    }
                )

        # Large source files and high control-flow density are review signals,
        # not proof of slow execution or poor design.
        if len(nonempty) > 500:
            findings.append(
                {
                    "id": "LARGE_SOURCE_FILE",
                    "severity": "low",
                    "line": 1,
                    "confidence": "potential",
                    "message": (
                        "Large source file detected. Consider separating "
                        "unrelated responsibilities."
                    ),
                }
            )

        if len(controls) > 30:
            findings.append(
                {
                    "id": "HIGH_CONTROL_FLOW_DENSITY",
                    "severity": "medium",
                    "line": 1,
                    "confidence": "potential",
                    "message": (
                        "Many control-flow tokens detected. Inspect deeply nested logic an"
                        "d consider smaller functions."
                    ),
                }
            )

        if len(functions) > 20 and len(nonempty) > 300:
            findings.append(
                {
                    "id": "MODULE_RESPONSIBILITY_REVIEW",
                    "severity": "low",
                    "line": 1,
                    "confidence": "potential",
                    "message": (
                        "The module contains many function declarations and lines. Review "
                        "cohesion and module boundaries."
                    ),
                }
            )

        recommendations = []
        if not comments and len(nonempty) > 40:
            recommendations.append(
                "Add concise documentation for public APIs and non-obvious logic."
            )
        if len(controls) > 20:
            recommendations.append(
                "Inspect nested control flow; consider guard clauses and smaller functions."
            )
        if long_lines:
            recommendations.append("Apply the formatter used by this language and repository.")
        if len(functions) > 12:
            recommendations.append(
                "Review function cohesion and split oversized modules where appropriate."
            )
        return {
            "status": "estimated",
            "analysis_kind": "language-neutral lexical analysis",
            "language": Path(filename).suffix.lower().lstrip(".") or "unknown",
            "coverage_note": (
                "These cross-language metrics are heuristic. They do not replace a"
                " language parser, compiler, linter or type checker."
            ),
            "metrics": {
                "total_lines": len(lines),
                "non_empty_lines": len(nonempty),
                "approx_comment_lines": len(comments),
                "approx_function_declarations": len(functions),
                "approx_type_declarations": len(types),
                "approx_import_declarations": len(imports),
                "control_flow_tokens_approx": len(controls),
                "long_lines_over_120": len(long_lines),
                "trailing_whitespace_lines": len(trailing),
                "maximum_line_length": max((len(x) for x in lines), default=0),
                "potential_performance_findings": sum(
                    1 for item in findings if item["id"].startswith("POTENTIAL_")
                ),
                "maintainability_review_findings": sum(
                    1
                    for item in findings
                    if item["id"]
                    in (
                        "LARGE_SOURCE_FILE",
                        "HIGH_CONTROL_FLOW_DENSITY",
                        "MODULE_RESPONSIBILITY_REVIEW",
                    )
                ),
            },
            "findings": findings,
            "recommendations": recommendations,
            "score": None,
            "score_note": (
                "No universal numeric score is calculated from heuristics; unavail"
                "able metrics are not treated as zero."
            ),
        }

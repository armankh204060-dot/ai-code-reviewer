"""Radon metrics integration for verified cyclomatic and maintainability metrics."""

from __future__ import annotations

import ast

from src.models import (
    MetricStatus,
    RadonAnalysisResult,
    RadonFunctionMetric,
)


class RadonAnalyzer:
    """Collect Radon's syntax-based metrics without importing or running submissions."""

    def analyze(self, source_code: str) -> RadonAnalysisResult:
        try:
            ast.parse(source_code)
        except (SyntaxError, ValueError) as exc:
            return RadonAnalysisResult(
                status=MetricStatus.UNAVAILABLE,
                error_message=f"Radon metrics unavailable for invalid Python: {exc}",
            )
        except RecursionError:
            return RadonAnalysisResult(
                status=MetricStatus.FAILED,
                error_message="Python source exceeded the parser's nesting limit.",
            )

        try:
            from radon.complexity import cc_rank, cc_visit
            from radon.metrics import mi_rank, mi_visit
        except ImportError as exc:
            return RadonAnalysisResult(
                status=MetricStatus.UNAVAILABLE,
                error_message=f"Radon is not available: {exc}",
            )

        try:
            blocks = cc_visit(source_code)
            maintainability_index = float(mi_visit(source_code, multi=True))
        except (SyntaxError, ValueError, TypeError, RecursionError) as exc:
            return RadonAnalysisResult(
                status=MetricStatus.FAILED,
                error_message=f"Radon could not analyze the source: {exc}",
            )

        functions = [
            RadonFunctionMetric(
                name=block.name,
                lineno=block.lineno,
                complexity=block.complexity,
                rank=cc_rank(block.complexity),
            )
            for block in blocks
        ]
        complexities = [function.complexity for function in functions]
        average_complexity = (
            sum(complexities) / len(complexities) if complexities else 0.0
        )
        return RadonAnalysisResult(
            status=MetricStatus.VERIFIED,
            maintainability_index=maintainability_index,
            mi_rank=mi_rank(maintainability_index),
            average_complexity=average_complexity,
            max_complexity=max(complexities, default=0),
            functions=functions,
        )

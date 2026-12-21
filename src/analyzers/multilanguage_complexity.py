"""Conservative, language-agnostic complexity heuristics for non-Python source.

This scanner does not parse a complete grammar. Results are explicitly estimates,
not proofs, and must never be used as a correctness or scoring signal.
"""

from __future__ import annotations

import re
from pathlib import Path

from src.models import ComplexityEstimate, MetricStatus

_LOOP_RE = re.compile(r"\b(for|while|foreach)\b|\.(?:forEach|map|filter)\s*\(", re.I)
_FUNCTION_PATTERNS = (
    re.compile(r"\b(?:function|func|fn|fun|def)\s+([A-Za-z_$][\w$]*)\s*\("),
    re.compile(
        r"\b(?:public|private|protected|static|async|export|const|let)\s+(?:async\s+)?([A-Za-z_$][\w$]*)\s*=\s*(?:function|\([^)]*\)\s*=>)"
    ),
)
_COMMENT_PATTERNS = (
    re.compile(r"//.*$"),
    re.compile(r"#.*$"),
    re.compile(r"--.*$"),
)


def _clean_line(line: str) -> str:
    """Remove common comments and quoted strings to reduce false keyword hits."""
    line = re.sub(r"'''[\s\S]*?'''|\"\"\"[\s\S]*?\"\"\"", " ", line)
    line = re.sub(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`[^`]*`", " ", line)
    for pattern in _COMMENT_PATTERNS:
        line = pattern.sub("", line)
    return line


class MultiLanguageComplexityEstimator:
    """Estimate Big-O trends for non-Python languages using lexical structure."""

    def estimate(self, source_code: str, filename: str) -> ComplexityEstimate:
        extension = Path(filename).suffix.lower()
        # AICR_COMPLEXITY_PREPROCESS_V3
        # Remove comments before counting loops; preserve line count and indentation.
        raw_lines = source_code.splitlines()
        lines = [_clean_line(line) for line in raw_lines]
        loop_lines = [
            i
            for i, line in enumerate(lines)
            if _LOOP_RE.search(line)
            and line.strip()
            and not line.lstrip().startswith(("#", "//", "--", "*"))
        ]
        max_depth = self._estimate_loop_depth(lines, loop_lines)

        functions: set[str] = set()
        for line in lines:
            for pattern in _FUNCTION_PATTERNS:
                functions.update(pattern.findall(line))
        all_code = "\n".join(lines)
        has_recursion = False
        for name in functions:
            occurrences = list(re.finditer(rf"(?<![\w$]){re.escape(name)}\s*\(", all_code))
            definitions = sum(
                len(pattern.findall(line))
                for line in lines
                for pattern in _FUNCTION_PATTERNS
                if name in pattern.findall(line)
            )
            if len(occurrences) > definitions:
                has_recursion = True
                break

        has_allocation = bool(
            re.search(
                r"\b(new|make|append|push|push_back|Array|List|Map|Set|vector|malloc|calloc)\b|\[\s*\]",
                "\n".join(lines),
                re.I,
            )
        )
        has_recursion = has_recursion or bool(
            re.search(r"\b(?:self|this)\s*\.\s*[A-Za-z_$][\w$]*\s*\(", "\n".join(lines))
        )
        has_unbounded_while = any(re.search(r"\bwhile\b", lines[i], re.I) for i in loop_lines)

        if has_recursion and max_depth >= 2:
            time_complexity = "O(2^n) (possible branching recursion; heuristic)"
        elif has_recursion:
            time_complexity = "O(n) to O(2^n) (recursion; input-dependent)"
        elif max_depth >= 2:
            time_complexity = f"O(n^{max_depth}) (nested-loop heuristic)"
        elif max_depth == 1:
            time_complexity = "O(n) (loop heuristic)"
        else:
            time_complexity = "O(1) (no clear loop/recursion pattern detected)"

        space_complexity = (
            "O(n) (allocation/collection pattern detected)"
            if has_allocation or has_recursion
            else "O(1) (no clear growing allocation detected)"
        )
        reasoning = [
            f"Language: {extension.lstrip('.').upper() or 'unknown'}; "
            f"scanned {len(lines)} lines using language-neutral lexical patterns.",
            f"Detected {len(loop_lines)} possible loop/iteration construct(s); "
            f"estimated maximum nesting depth: {max_depth}.",
            (
                "Nesting and Big-O labels are lexical estimates; braces, indentation, "
                "callbacks, comprehensions and language syntax can affect accuracy."
            ),
            "Function recursion was detected."
            if has_recursion
            else "No confident direct-recursion pattern was detected.",
            "Collection/allocation patterns were detected."
            if has_allocation
            else "No clear growing collection/allocation pattern was detected.",
            "while-loop termination depends on runtime data and cannot be proven by this scanner."
            if has_unbounded_while
            else (
                "Loop bounds are not proven; input-size assumptions may change the real complexity."
            ),
        ]
        return ComplexityEstimate(
            status=MetricStatus.ESTIMATED,
            estimated_time=time_complexity,
            estimated_space=space_complexity,
            max_loop_depth=max_depth,
            has_recursion=has_recursion,
            reasoning=reasoning,
            disclaimer=(
                "Language-neutral lexical heuristic for non-Python code. It is not a full parser, "
                "cannot prove loop bounds or input sizes, may miss language-specific constructs, "
                "and is informational only (never scored). Verify with profiling and code review."
            ),
        )

    @staticmethod
    def _estimate_loop_depth(lines: list[str], loop_lines: list[int]) -> int:
        """Approximate nesting from brace depth, falling back to indentation."""
        if not loop_lines:
            return 0
        brace_depth = 0
        depths: dict[int, int] = {}
        for index, line in enumerate(lines):
            depths[index] = brace_depth
            brace_depth = max(0, brace_depth + line.count("{") - line.count("}"))
        best = 1
        for inner in loop_lines:
            inner_line = lines[inner]
            inner_indent = len(inner_line) - len(inner_line.lstrip())
            brace_ancestors = sum(
                1
                for outer in loop_lines
                if outer < inner and "{" in lines[outer] and depths[inner] > depths[outer]
            )
            indent_ancestors = sum(
                1
                for outer in loop_lines
                if outer < inner and len(lines[outer]) - len(lines[outer].lstrip()) < inner_indent
            )
            best = max(best, 1 + brace_ancestors, 1 + indent_ancestors)
        return best

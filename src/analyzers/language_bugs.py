"""Conservative, registry-based language-specific bug heuristics.

These checks inspect source text only and never execute submitted code. Findings
are hypotheses unless a separate compiler or linter reports them.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from src.models import BugAnalysisResult, BugFinding, Language, Severity

Rule = Callable[[str, Language], list[BugFinding]]


def _finding(
    language: Language,
    rule: str,
    title: str,
    description: str,
    severity: Severity,
    line: int,
    source: str,
    fix: str,
    confidence: str = "medium",
) -> BugFinding:
    return BugFinding(
        rule_id=rule,
        language=language,
        title=title,
        description=description,
        severity=severity,
        line=line,
        code_snippet=source.strip()[:300],
        confidence=confidence,
        suggested_fix=fix,
        source="heuristic",
    )


def _active(line: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and not stripped.startswith(("#", "//", "/*", "*", "<!--", "--"))


def _empty_error_handling(source: str, language: Language) -> list[BugFinding]:
    patterns = {
        Language.PYTHON: re.compile(r"^\s*except(?:\s+[^:]+)?\s*:\s*(?:pass|\.\.\.)\s*(?:#.*)?$"),
        Language.JAVASCRIPT: re.compile(r"^\s*catch\s*(?:\([^)]*\))?\s*\{\s*\}\s*$"),
        Language.TYPESCRIPT: re.compile(r"^\s*catch\s*(?:\([^)]*\))?\s*\{\s*\}\s*$"),
        Language.JAVA: re.compile(r"^\s*catch\s*\([^)]*\)\s*\{\s*\}\s*$"),
        Language.CPP: re.compile(r"^\s*catch\s*\([^)]*\)\s*\{\s*\}\s*$"),
        Language.KOTLIN: re.compile(r"^\s*catch\s*\([^)]*\)\s*\{\s*\}\s*$"),
        Language.SWIFT: re.compile(r"^\s*catch\s*\{\s*\}\s*$"),
        Language.PHP: re.compile(r"^\s*catch\s*\([^)]*\)\s*\{\s*\}\s*$"),
    }
    # Brace-language empty handlers and Python's one-line/next-line empty handler.
    pattern = patterns.get(language)
    result: list[BugFinding] = []
    lines = source.splitlines()
    for i, line in enumerate(lines):
        matched = bool(pattern and pattern.search(line))
        if language == Language.PYTHON and re.match(r"^\s*except(?:\s+[^:]+)?\s*:\s*$", line):
            following = next((x.strip() for x in lines[i + 1 :] if x.strip()), "")
            matched = following in {"pass", "..."}
        if matched:
            result.append(
                _finding(
                    language,
                    "BUG_EMPTY_HANDLER",
                    "Empty error handler",
                    "The handler discards an error, which can hide failures and leave "
                    "state inconsistent.",
                    Severity.MEDIUM,
                    i + 1,
                    line,
                    "Handle the expected error, or log and re-raise it.",
                    "high",
                )
            )
    return result


def _unreachable(source: str, language: Language) -> list[BugFinding]:
    terminator = re.compile(r"^\s*(?:return\b|throw\b|raise\b|break\b|continue\b|panic!\s*\()")
    lines = source.splitlines()
    found = []
    for i, line in enumerate(lines[:-1]):
        if not _active(line) or not terminator.search(line):
            continue
        indent = len(line) - len(line.lstrip())
        for j in range(i + 1, len(lines)):
            candidate = lines[j]
            if not _active(candidate):
                continue
            next_indent = len(candidate) - len(candidate.lstrip())
            if next_indent < indent:
                break
            if next_indent == indent and not candidate.lstrip().startswith(("}", "else", "case ")):
                found.append(
                    _finding(
                        language,
                        "BUG_UNREACHABLE_AFTER_EXIT",
                        "Possible unreachable statement",
                        "A statement follows an unconditional function or loop exit "
                        "at the same indentation level.",
                        Severity.LOW,
                        j + 1,
                        candidate,
                        "Remove the statement or move it before the exit.",
                        "medium",
                    )
                )
            break
    return found


def _suspicious_comparison(source: str, language: Language) -> list[BugFinding]:
    findings = []
    for number, line in enumerate(source.splitlines(), 1):
        if not _active(line):
            continue
        match = re.search(r"(?<![=!<>])([\w.]+)\s*==\s*\1(?![=])", line)
        if match:
            findings.append(
                _finding(
                    language,
                    "BUG_SELF_COMPARISON",
                    "Suspicious self-comparison",
                    "The expression compares a value with itself and may make this "
                    "condition constant.",
                    Severity.MEDIUM,
                    number,
                    line,
                    "Compare against the intended variable or expected value.",
                    "high",
                )
            )
        if (
            language in {Language.JAVASCRIPT, Language.TYPESCRIPT}
            and not re.search(r"==\s*null\b|\bnull\s*==", line)
            and re.search(r"(?<![=!])==(?!=)", line)
        ):
            findings.append(
                _finding(
                    language,
                    "JS_LOOSE_EQUALITY",
                    "Loose equality comparison",
                    "Loose equality applies type coercion, which can produce "
                    "surprising branch results.",
                    Severity.LOW,
                    number,
                    line,
                    "Use strict equality (===) after checking the intended types.",
                    "high",
                )
            )
    return findings


def _shell_injection(source: str, language: Language) -> list[BugFinding]:
    if language not in {
        Language.SHELL,
        Language.POWERSHELL,
        Language.PHP,
        Language.RUBY,
        Language.PYTHON,
    }:
        return []
    finding_list = []
    for number, line in enumerate(source.splitlines(), 1):
        if not _active(line):
            continue
        risky = bool(
            language == Language.SHELL and re.search(r"\b(eval|sh|bash)\s+.*\$\{?\w+", line)
        )
        risky |= bool(
            language == Language.POWERSHELL
            and re.search(r"\b(Invoke-Expression|iex)\b.*\$\w+", line, re.I)
        )
        risky |= bool(
            language == Language.PHP
            and re.search(r"\b(system|exec|shell_exec|passthru)\s*\(.*\$", line)
        )
        risky |= bool(language == Language.RUBY and re.search(r"`.*#\{", line))
        risky |= bool(
            language == Language.PYTHON
            and re.search(r"subprocess\.(run|call|Popen)\s*\(.*shell\s*=\s*True", line)
        )
        if risky:
            finding_list.append(
                _finding(
                    language,
                    "BUG_DYNAMIC_SHELL_COMMAND",
                    "Dynamic shell command construction",
                    "Untrusted or variable input appears to be interpolated into a shell command.",
                    Severity.HIGH,
                    number,
                    line,
                    "Use argument arrays or a safe API; validate input and avoid "
                    "shell string interpolation.",
                    "medium",
                )
            )
    return finding_list


def _python_none_deref(source: str, language: Language) -> list[BugFinding]:
    if language != Language.PYTHON:
        return []
    # Only flag explicit None assignments followed by direct attribute access before reassignment.
    lines = source.splitlines()
    names = {m.group(1) for line in lines if (m := re.match(r"^\s*(\w+)\s*=\s*None\s*$", line))}
    findings = []
    for number, line in enumerate(lines, 1):
        for name in names:
            if re.search(rf"\b{re.escape(name)}\.[A-Za-z_]", line):
                findings.append(
                    _finding(
                        language,
                        "PY_NONE_DEREFERENCE",
                        "Possible None dereference",
                        f"'{name}' is explicitly assigned None and later accessed as an object.",
                        Severity.HIGH,
                        number,
                        line,
                        f"Check '{name} is not None' before accessing its attributes.",
                        "medium",
                    )
                )
    return findings


def _pointer_risk(source: str, language: Language) -> list[BugFinding]:
    if language not in {Language.C, Language.CPP}:
        return []
    result = []
    for number, line in enumerate(source.splitlines(), 1):
        if _active(line) and re.search(r"\*\s*\w+\s*=\s*NULL\s*;", line):
            # The initializer itself is safe; only report same-line dereference.
            if re.search(r"\*\s*\w+\s*=\s*NULL\s*;.*\*\s*\w+", line):
                result.append(
                    _finding(
                        language,
                        "CPP_NULL_POINTER_DEREFERENCE",
                        "Possible null pointer dereference",
                        "A pointer assigned NULL appears to be dereferenced on the same line.",
                        Severity.HIGH,
                        number,
                        line,
                        "Check the pointer before dereferencing it.",
                        "high",
                    )
                )
    return result


def _python_resource_handling(source: str, language: Language) -> list[BugFinding]:
    if language != Language.PYTHON:
        return []
    findings = []
    for number, line in enumerate(source.splitlines(), 1):
        if (
            _active(line)
            and re.search(r"\bopen\s*\(", line)
            and not re.search(r"\bwith\s+open\s*\(", line)
        ):
            findings.append(
                _finding(
                    language,
                    "PY_OPEN_WITHOUT_CONTEXT_MANAGER",
                    "File opened without a context manager",
                    "This open() call is not visibly managed by a with statement; "
                    "exceptions can bypass close().",
                    Severity.MEDIUM,
                    number,
                    line,
                    "Use 'with open(...) as handle:' so the file closes on every exit path.",
                    "medium",
                )
            )
    return findings


LANGUAGE_RULES: dict[Language, tuple[Rule, ...]] = {
    language: (
        _empty_error_handling,
        _unreachable,
        _suspicious_comparison,
        _shell_injection,
        _python_none_deref,
        _python_resource_handling,
        _pointer_risk,
    )
    for language in Language
}


class LanguageBugAnalyzer:
    """Run registered conservative bug heuristics for the selected language."""

    def analyze(self, source: str, language: Language) -> BugAnalysisResult:
        findings: list[BugFinding] = []
        for rule in LANGUAGE_RULES.get(language, ()):
            findings.extend(rule(source, language))
        limitations = [
            "Heuristic source-pattern checks only; no deep semantic or data-flow "
            "analysis is performed."
        ]
        return BugAnalysisResult(findings=findings, limitations=limitations)



# AICR_DIVISION_BY_ZERO_UPGRADE_V2
def _aicr_install_division_rule():
    import re

    from src.models import BugFinding, Severity

    original = LanguageBugAnalyzer.analyze
    if getattr(original, "_aicr_division_v2", False):
        return

    def make_finding(language, number, line):
        fields = getattr(BugFinding, "model_fields", {})
        if not fields:
            return None

        values = {
            "rule_id": "PY_POSSIBLE_DIVISION_BY_ZERO",
            "code": "PY_POSSIBLE_DIVISION_BY_ZERO",
            "category": "bug",
            "language": language,
            "title": "Possible division by zero",
            "message": "The denominator uses len(...), which may be zero for an empty collection.",
            "description": (
                    "Division by len(collection) can raise ZeroDivisionError "
                    "when the collection is empty."
                ),
            "severity": getattr(Severity, "MEDIUM", list(Severity)[0]),
            "line": number,
            "column": 1,
            "code_snippet": line.strip()[:300],
            "confidence": "medium",
            "source": "heuristic",
            "suggested_fix": "Check that the collection is not empty before dividing.",
            "recommendation": "Check that the collection is not empty before dividing.",
        }

        data = {}
        for name, field in fields.items():
            if name in values:
                data[name] = values[name]
            elif field.is_required():
                return None

        try:
            return BugFinding(**data)
        except Exception:
            return None

    def enhanced(self, source, language):
        result = original(self, source, language)
        findings = list(getattr(result, "findings", []) or [])
        existing = {
            (getattr(item, "rule_id", getattr(item, "code", "")), getattr(item, "line", None))
            for item in findings
        }

        lines = str(source).splitlines()
        pattern = re.compile(r"/\s*len\s*\(\s*[A-Za-z_]\w*\s*\)")

        for number, line in enumerate(lines, 1):
            clean = line.strip()
            if not clean or clean.startswith(("#", "//", "/*", "*")):
                continue

            if not pattern.search(line):
                continue

            key = ("PY_POSSIBLE_DIVISION_BY_ZERO", number)
            if key in existing:
                continue

            finding = make_finding(language, number, line)
            if finding is not None:
                findings.append(finding)
                existing.add(key)

        return result.model_copy(update={"findings": findings})

    enhanced._aicr_division_v2 = True
    LanguageBugAnalyzer.analyze = enhanced


_aicr_install_division_rule()

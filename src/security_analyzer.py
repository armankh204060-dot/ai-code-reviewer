from __future__ import annotations

import ast
import re

from src.models import (
    MetricStatus,
    SecurityAnalysisResult,
    SecurityFinding,
    Severity,
)

SECRET_PATTERNS = [
    (
        r"""(?i)(api[_-]?key|secret|password|token)\s*=\s*['"][^'"]{8,}['"]""",
        "HARDCODED_SECRET",
        "Possible hardcoded secret or credential",
        Severity.ERROR,
    ),
    (
        r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----",
        "PRIVATE_KEY_EXPOSED",
        "Private key may be exposed",
        Severity.ERROR,
    ),
    (
        r"\bAKIA[0-9A-Z]{16}\b",
        "AWS_ACCESS_KEY",
        "Possible AWS access key detected",
        Severity.ERROR,
    ),
]

DANGEROUS_PATTERNS = [
    (r"\beval\s*\(", "USE_OF_EVAL", "Use of eval() can execute unsafe input"),
    (r"\bexec\s*\(", "USE_OF_EXEC", "Use of exec() can execute arbitrary code"),
    (r"\bpickle\.loads\s*\(", "UNSAFE_PICKLE", "Unsafe pickle deserialization"),
    (r"\bos\.system\s*\(", "OS_COMMAND_EXECUTION", "OS command execution detected"),
    (
        r"\bsubprocess\.(call|run|Popen)\s*\(.*shell\s*=\s*True",
        "SHELL_INJECTION_RISK",
        "Shell execution may introduce command injection risk",
    ),
    (
        r"\bverify\s*=\s*False\b",
        "SSL_VERIFICATION_DISABLED",
        "SSL certificate verification is disabled",
    ),
    (
        r"""\b(?:execute|executemany)\s*\(\s*f["']""",
        "SQL_INJECTION_FSTRING",
        "SQL query uses an f-string; parameterized queries are safer",
    ),
    (
        r"""\b(?:execute|executemany)\s*\(\s*["'][^"']*(?:SELECT|INSERT|UPDATE|DELETE)[^"']*["']\s*\+""",
        "SQL_INJECTION_CONCAT",
        "SQL query appears to concatenate input; use parameterized queries",
    ),
    (
        r"\.innerHTML\s*=",
        "XSS_INNERHTML",
        "Assigning untrusted content to innerHTML may cause XSS",
    ),
    (
        r"\bdocument\.write\s*\(",
        "XSS_DOCUMENT_WRITE",
        "document.write() with untrusted content may cause XSS",
    ),
    (
        r"\bdangerouslySetInnerHTML\s*=",
        "XSS_DANGEROUS_HTML",
        "dangerouslySetInnerHTML may render untrusted HTML",
    ),
    (
        r"\b(?:open|send_file|FileResponse)\s*\(\s*(?:request\.(?:args|query_params|GET)|req\.(?:query|params)|params\[)",
        "PATH_TRAVERSAL_RISK",
        "File path may come directly from request input; validate and restrict paths",
    ),
    (
        r"\bhashlib\.(?:md5|sha1)\s*\(",
        "WEAK_HASH_ALGORITHM",
        "MD5/SHA1 is unsuitable for security-sensitive hashing",
    ),
]


class SecurityAnalyzer:
    """Pattern-based security checks. Findings are potential risks, not proof."""

    def analyze(self, source_code: str, filename: str) -> SecurityAnalysisResult:
        findings: list[SecurityFinding] = []
        seen: set[tuple[int, str]] = set()

        def add_finding(line: int, code: str, message: str, severity: Severity) -> None:
            key = (line, code)
            if key in seen:
                return
            seen.add(key)
            findings.append(
                SecurityFinding(
                    code=code,
                    message=message,
                    line=max(1, line),
                    severity=severity,
                    category="security",
                    confidence="potential",
                )
            )

        for line_number, line in enumerate(source_code.splitlines(), start=1):
            for pattern, code, message, severity in SECRET_PATTERNS:
                if re.search(pattern, line):
                    add_finding(line_number, code, message, severity)

            for pattern, code, message in DANGEROUS_PATTERNS:
                if re.search(pattern, line, re.IGNORECASE):
                    add_finding(line_number, code, message, Severity.WARNING)

        if filename.lower().endswith(".py"):
            try:
                tree = ast.parse(source_code)
                for node in ast.walk(tree):
                    if not isinstance(node, ast.Call):
                        continue

                    name = ""
                    if isinstance(node.func, ast.Name):
                        name = node.func.id
                    elif isinstance(node.func, ast.Attribute):
                        name = node.func.attr

                    if name in {"eval", "exec"}:
                        add_finding(
                            node.lineno,
                            f"PYTHON_{name.upper()}",
                            f"Use of {name}() detected; review untrusted input handling",
                            Severity.WARNING,
                        )
            except SyntaxError:
                pass

        return SecurityAnalysisResult(
            status=MetricStatus.VERIFIED,
            findings=findings,
            files_scanned=1,
            error_message=None,
        )


def scan_source(source_code: str, filename: str = "submitted_code.py") -> dict:
    """Compatibility helper returning a simple dictionary."""
    result = SecurityAnalyzer().analyze(source_code, filename)
    return {
        "files_scanned": result.files_scanned,
        "total_issues": len(result.findings),
        "high_severity_issues": sum(
            item.severity == Severity.ERROR for item in result.findings
        ),
        "findings": [item.model_dump() for item in result.findings],
    }

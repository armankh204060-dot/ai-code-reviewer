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



# AICR_SECURITY_UPGRADE_V2
def _aicr_install_security_rules():
    import re

    from src.models import SecurityFinding, Severity

    original = SecurityAnalyzer.analyze
    if getattr(original, "_aicr_security_v2", False):
        return

    def make_severity():
        for name in ("HIGH", "CRITICAL", "MEDIUM", "WARNING"):
            if hasattr(Severity, name):
                return getattr(Severity, name)
        return list(Severity)[0]

    def make_finding(values):
        fields = getattr(SecurityFinding, "model_fields", {})
        if not fields:
            return None
        data = {}
        for name, field in fields.items():
            if name in values:
                data[name] = values[name]
            elif field.is_required():
                return None
        try:
            return SecurityFinding(**data)
        except Exception:
            return None

    def enhanced(self, source_code, filename):
        result = original(self, source_code, filename)
        lines = str(source_code).splitlines()
        findings = list(getattr(result, "findings", []) or [])
        existing = set()

        for item in findings:
            existing.add((
                str(getattr(item, "code", getattr(item, "rule_id", ""))),
                getattr(item, "line", None)
            ))

        rules = [
            (
                "SHELL_TRUE",
                re.compile(r"\bsubprocess\.(?:run|Popen|call|check_call|check_output)\s*\("),
                re.compile(r"\bshell\s*=\s*True\b"),
                "HIGH",
                "Command execution uses shell=True. Untrusted input may cause command injection.",
                "Use shell=False and pass command arguments as a list. Validate untrusted input."
            ),
            (
                "UNSAFE_PICKLE",
                re.compile(r"\bpickle\.(?:load|loads)\s*\("),
                None,
                "HIGH",
                "Unsafe pickle deserialization detected. "
            "Untrusted pickle data can execute arbitrary code.",
                "Do not load untrusted pickle data. Prefer a safe data format such as JSON."
            ),
            (
                "SQL_STRING_BUILD",
                re.compile(r"\b(?:SELECT|INSERT|UPDATE|DELETE)\b", re.IGNORECASE),
                re.compile(r"(?:\+\s*[A-Za-z_]\w*|f[\"']|%\s*[A-Za-z_(]|\.format\s*\()"),
                "HIGH",
                "Possible SQL injection: SQL text appears to be built "
            "using string interpolation or concatenation.",
                "Use parameterized SQL queries instead of concatenating user-controlled values."
            ),
            (
                "WEAK_HASH",
                re.compile(r"\bhashlib\.(?:md5|sha1)\s*\("),
                None,
                "MEDIUM",
                "Weak MD5/SHA-1 hashing detected. These are unsuitable for password storage.",
                "For password storage use a dedicated password hashing "
            "algorithm such as Argon2 or scrypt."
            ),
        ]

        for number, line in enumerate(lines, 1):
            clean = line.strip()
            if not clean or clean.startswith(("#", "//", "/*", "*")):
                continue

            for code, trigger, required, level, message, fix in rules:
                if not trigger.search(line):
                    continue

                if required is not None:
                    if code == "SHELL_TRUE":
                        window = "\n".join(lines[max(0, number - 2):min(len(lines), number + 7)])
                        if not required.search(window):
                            continue
                    elif not required.search(line):
                        continue

                if (code, number) in existing:
                    continue

                finding = make_finding({
                    "code": code,
                    "rule_id": code,
                    "category": "security",
                    "title": code.replace("_", " ").title(),
                    "message": message,
                    "description": message,
                    "severity": getattr(Severity, level, make_severity()),
                    "line": number,
                    "column": 1,
                    "code_snippet": clean[:300],
                    "confidence": "medium",
                    "source": "heuristic",
                    "suggested_fix": fix,
                    "recommendation": fix,
                })

                if finding is not None:
                    findings.append(finding)
                    existing.add((code, number))

        return result.model_copy(update={"findings": findings})

    enhanced._aicr_security_v2 = True
    SecurityAnalyzer.analyze = enhanced


_aicr_install_security_rules()

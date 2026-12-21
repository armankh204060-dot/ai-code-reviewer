"""Bounded compiler diagnostics for supported non-Python languages."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from src.models import CodeIssue, Severity

COMMANDS = {
    ".c": ("gcc", ["-Wall", "-Wextra", "-Wpedantic", "-fsyntax-only"]),
    ".h": ("gcc", ["-x", "c", "-Wall", "-Wextra", "-Wpedantic", "-fsyntax-only"]),
    ".cpp": ("g++", ["-Wall", "-Wextra", "-Wpedantic", "-fsyntax-only"]),
    ".cc": ("g++", ["-Wall", "-Wextra", "-Wpedantic", "-fsyntax-only"]),
    ".cxx": ("g++", ["-Wall", "-Wextra", "-Wpedantic", "-fsyntax-only"]),
    ".hpp": ("g++", ["-x", "c++", "-Wall", "-Wextra", "-Wpedantic", "-fsyntax-only"]),
    ".js": ("node", ["--check"]),
    ".java": ("javac", ["-proc:none", "-d"]),
    ".rs": ("rustc", ["--emit=metadata", "-o"]),
    # Optional toolchains: checks are syntax/parse-oriented unless noted.
    ".go": ("gofmt", ["-e", "-d"]),
    ".php": ("php", ["-l"]),
    ".rb": ("ruby", ["-c"]),
    ".sh": ("bash", ["-n"]),
    ".swift": ("swiftc", ["-parse"]),
    ".lua": ("luac", ["-p"]),
    ".kt": ("kotlinc", []),
    ".ts": ("tsc", ["--noEmit", "--pretty", "false", "--skipLibCheck"]),
    ".tsx": ("tsc", ["--noEmit", "--pretty", "false", "--skipLibCheck", "--jsx", "preserve"]),
    ".ps1": ("pwsh", []),
    ".dart": ("dart", ["analyze"]),
    ".r": ("Rscript", ["--vanilla", "-e", "parse(file=commandArgs(trailingOnly=TRUE)[1])", "--"]),
}

GCC_PATTERN = re.compile(
    r"(?m)^.*?:(\d+):(\d+):\s*(warning|error|note):\s*(.+)$"
)
JAVA_PATTERN = re.compile(
    r"(?m)^.*?:(\d+):\s*(warning|error):\s*(.+)$"
)
RUST_HEADER = re.compile(
    r"(?m)^(warning|error)(?:\[[^\]]+\])?:\s*(.+)$"
)
LOCATION_PATTERN = re.compile(r"(?m)^\s*-->\s+.*?:(\d+):(\d+)")
NODE_LOCATION = re.compile(r"(?m)^.*?:(\d+)\s*$")
GENERIC_LOCATION = re.compile(r"(?m)^.*?:(\d+)(?::(\d+))?:\s*(?:(warning|error):\s*)?(.+)$", re.I)
PHP_LOCATION = re.compile(r"(?i)on line (\d+)")
SHELL_LOCATION = re.compile(r"(?i): line (\d+):")
TSC_PATTERN = re.compile(
    r"(?m)^.*?\((\d+),(\d+)\):\s*(error|warning)\s+(TS\d+):\s*(.+)$"
)
DART_PATTERN = re.compile(
    r"(?m)^\s*(error|warning)\s*-\s*.*?:(\d+):(\d+)\s*-\s*(.+)$",
    re.I,
)


class CompilerAnalyzer:
    """Run bounded syntax checks without executing submitted programs."""

    def _parse_diagnostics(
        self, output: str, executable: str, filename: str
    ) -> list[CodeIssue]:
        issues: list[CodeIssue] = []

        if executable in {"gcc", "g++"}:
            for match in GCC_PATTERN.finditer(output):
                line, column, level, message = match.groups()
                issues.append(
                    self._issue(
                        f"COMPILER_{level.upper()}",
                        message,
                        int(line),
                        int(column),
                        level,
                    )
                )

        elif executable == "javac":
            if any(marker in output for marker in (
                "package jakarta.", "package org.springframework.",
                "package javax.", "cannot find symbol",
            )) and ("package " in output and "does not exist" in output
                    or "cannot find symbol" in output):
                return []
            for match in JAVA_PATTERN.finditer(output):
                line, level, message = match.groups()
                issues.append(
                    self._issue(
                        f"JAVAC_{level.upper()}",
                        message,
                        int(line),
                        None,
                        level,
                    )
                )

        elif executable == "rustc":
            headers = list(RUST_HEADER.finditer(output))
            for index, match in enumerate(headers):
                end = headers[index + 1].start() if index + 1 < len(headers) else len(output)
                block = output[match.end():end]
                location = LOCATION_PATTERN.search(block)
                line = int(location.group(1)) if location else None
                column = int(location.group(2)) if location else None
                level, message = match.groups()
                if level == "error" and message.startswith("aborting due to"):
                    continue
                issues.append(
                    self._issue(
                        f"RUSTC_{level.upper()}",
                        message,
                        line,
                        column,
                        level,
                    )
                )

        elif executable == "node" and output.strip():
            location = NODE_LOCATION.search(output)
            line = int(location.group(1)) if location else None
            message_match = re.search(r"(?m)^SyntaxError:\s*(.+)$", output)
            message = message_match.group(1) if message_match else output.strip()
            issues.append(
                self._issue("NODE_SYNTAX_ERROR", message, line, None, "error")
            )

        elif executable == "tsc":
            for match in TSC_PATTERN.finditer(output):
                line, column, level, code, message = match.groups()
                issues.append(self._issue(
                    code, message, int(line), int(column), level.lower(),
                ))

        elif executable == "dart":
            for match in DART_PATTERN.finditer(output):
                level, line, column, message = match.groups()
                issues.append(self._issue(
                    "DART_" + level.upper(), message, int(line), int(column), level.lower(),
                ))

        elif executable in {"gofmt", "swiftc", "kotlinc"}:
            for match in GENERIC_LOCATION.finditer(output):
                line, column, level, message = match.groups()
                level = (level or "error").lower()
                issues.append(self._issue(
                    f"{executable.upper()}_{level.upper()}", message,
                    int(line), int(column) if column else None, level,
                ))

        elif executable == "php" and (
            "parse error" in output.lower()
            or "errors parsing" in output.lower()
        ):
            line_match = PHP_LOCATION.search(output)
            issues.append(self._issue(
                "PHP_SYNTAX_ERROR", output.strip(),
                int(line_match.group(1)) if line_match else None, None, "error",
            ))

        elif executable == "ruby" and output.strip() and "Syntax OK" not in output:
            line_match = re.search(r":(\d+):", output)
            issues.append(self._issue(
                "RUBY_SYNTAX_ERROR", output.strip(),
                int(line_match.group(1)) if line_match else None, None, "error",
            ))

        elif executable == "bash" and output.strip():
            line_match = SHELL_LOCATION.search(output)
            issues.append(self._issue(
                "SHELL_SYNTAX_ERROR", output.strip(),
                int(line_match.group(1)) if line_match else None, None, "error",
            ))

        elif executable in {"luac", "Rscript"} and output.strip():
            line_match = re.search(r":(\d+):", output)
            issues.append(self._issue(
                f"{executable.upper()}_PARSE_ERROR", output.strip(),
                int(line_match.group(1)) if line_match else None, None, "error",
            ))

        return issues

    @staticmethod
    def _issue(
        code: str,
        message: str,
        line: int | None,
        column: int | None,
        level: str,
    ) -> CodeIssue:
        severity = (
            Severity.ERROR if level == "error"
            else Severity.INFO if level == "note"
            else Severity.WARNING
        )
        return CodeIssue(
            source="compiler",
            code=code,
            message=message.strip()[:2000] or "Compiler diagnostic.",
            line=line,
            column=column if column is not None and column >= 1 else None,
            severity=severity,
            category="compiler",
            confidence="detected",
        )

    def analyze(self, source: str, filename: str) -> dict:
        extension = Path(filename).suffix.lower()
        config = COMMANDS.get(extension)

        if config is None:
            return {
                "available": False,
                "valid": False,
                "message": f"No syntax checker configured for {extension}.",
                "issues": [],
            }

        executable, arguments = config
        binary = shutil.which(executable)

        if binary is None:
            return {
                "available": False,
                "valid": False,
                "message": f"{executable} is not installed.",
                "issues": [],
            }

        safe_name = Path(filename).name
        if not safe_name or safe_name in {".", ".."}:
            return {
                "available": False,
                "valid": False,
                "message": "Invalid filename.",
                "issues": [],
            }

        try:
            with tempfile.TemporaryDirectory(prefix="ai-review-") as directory:
                source_path = Path(directory) / safe_name
                source_path.write_text(source, encoding="utf-8")

                if executable == "javac":
                    command = [binary, *arguments, directory, str(source_path)]
                elif executable == "rustc":
                    output_path = str(Path(directory) / "submission.rmeta")
                    command = [binary, *arguments, output_path, str(source_path)]
                elif executable == "kotlinc":
                    output_path = str(Path(directory) / "submission.jar")
                    command = [binary, str(source_path), "-d", output_path]
                elif executable == "tsc":
                    command = [binary, *arguments, str(source_path)]
                elif executable == "Rscript":
                    command = [binary, *arguments, str(source_path)]
                elif executable == "pwsh":
                    # Fixed parser-only script; submitted PowerShell is never invoked.
                    parser_script = (
                        "$tokens=$null; $errors=$null; "
                        "[System.Management.Automation.Language.Parser]::ParseFile("
                        "$args[0], [ref]$tokens, [ref]$errors) | Out-Null; "
                        "if ($errors.Count) { $errors | ForEach-Object "
            "{ Write-Error $_.Message }; exit 1 }"
                    )
                    command = [
            binary,
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            parser_script,
            str(source_path),
        ]
                else:
                    command = [binary, *arguments, str(source_path)]

                result = subprocess.run(
                    command,
                    cwd=directory,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=15,
                    check=False,
                    shell=False,
                )

                raw_output = (result.stderr + "\n" + result.stdout).strip()
                sanitized = re.sub(
                    re.escape(directory) + r"[\\/]",
                    "",
                    raw_output,
                )
                issues = self._parse_diagnostics(
                    sanitized, executable, safe_name
                )

                if executable == "javac" and any(
                    marker in sanitized
                    for marker in ("package ", "cannot find symbol")
                ) and ("does not exist" in sanitized or "cannot find symbol" in sanitized):
                    return {
                        "available": False,
                        "valid": False,
                        "message": (
                            "Java syntax check is unavailable because required dependencies "
                            "could not be resolved. Maven and Gradle builds are not run."
                        ),
                        "issues": [],
                    }

                if result.returncode != 0 and not issues:
                    issues.append(
                        self._issue(
                            "COMPILER_ERROR",
                            sanitized[:2000] or "Compiler reported an error.",
                            None,
                            None,
                            "error",
                        )
                    )

                message = sanitized[:12000] or (
                    "Syntax and compilation check passed."
                    if result.returncode == 0
                    else "Compiler reported an error."
                )

                return {
                    "available": True,
                    "valid": result.returncode == 0,
                    "message": message,
                    "issues": issues,
                }

        except subprocess.TimeoutExpired:
            return {
                "available": True,
                "valid": False,
                "message": "Compiler check timed out after 15 seconds.",
                "issues": [
                    self._issue(
                        "COMPILER_TIMEOUT",
                        "Compiler check timed out after 15 seconds.",
                        None,
                        None,
                        "error",
                    )
                ],
            }
        except OSError as exc:
            return {
                "available": False,
                "valid": False,
                "message": f"Compiler check failed: {exc}",
                "issues": [],
            }

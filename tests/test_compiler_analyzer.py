from unittest.mock import patch

import pytest

from src.languages.compiler_analyzer import CompilerAnalyzer
from src.models import Severity


@pytest.fixture
def analyzer():
    return CompilerAnalyzer()


@pytest.mark.parametrize(
    "filename",
    [
        "sample.c",
        "sample.h",
        "sample.cpp",
        "sample.cc",
        "sample.cxx",
        "sample.hpp",
        "sample.js",
        "Main.java",
        "sample.rs",
    ],
)
def test_supported_extensions(analyzer, filename):
    assert analyzer.analyze("", filename)["message"] != (
        f"No syntax checker configured for {filename}"
    )


def test_unsupported_extension(analyzer):
    result = analyzer.analyze("code", "sample.py")
    assert result["available"] is False
    assert result["issues"] == []


def test_missing_compiler(analyzer):
    with patch(
        "src.languages.compiler_analyzer.shutil.which",
        return_value=None,
    ):
        result = analyzer.analyze("int main() {}", "sample.c")

    assert result["available"] is False
    assert "not installed" in result["message"]


def test_gcc_diagnostic_parsing(analyzer):
    output = (
        "sample.c:4:8: error: expected expression\n"
        "sample.c:5:3: warning: unused variable\n"
    )
    issues = analyzer._parse_diagnostics(output, "gcc", "sample.c")

    assert len(issues) == 2
    assert issues[0].severity == Severity.ERROR
    assert issues[0].line == 4
    assert issues[0].column == 8
    assert issues[1].severity == Severity.WARNING


def test_java_diagnostic_parsing(analyzer):
    output = "Main.java:7: error: illegal start of expression\n"
    issues = analyzer._parse_diagnostics(output, "javac", "Main.java")

    assert len(issues) == 1
    assert issues[0].line == 7
    assert issues[0].severity == Severity.ERROR


def test_node_diagnostic_parsing(analyzer):
    output = (
        "sample.js:3\n"
        "SyntaxError: Unexpected token\n"
    )
    issues = analyzer._parse_diagnostics(output, "node", "sample.js")

    assert len(issues) == 1
    assert issues[0].line == 3
    assert issues[0].severity == Severity.ERROR


def test_rust_diagnostic_parsing(analyzer):
    output = (
        "error[E0308]: mismatched types\n"
        "  --> sample.rs:4:9\n"
        "   |\n"
        "4  | let x = true;\n"
        "   |         ^^^^\n"
        "error: aborting due to 1 previous error\n"
    )
    issues = analyzer._parse_diagnostics(output, "rustc", "sample.rs")

    assert len(issues) == 1
    assert issues[0].line == 4
    assert issues[0].column == 9
    assert issues[0].severity == Severity.ERROR


def test_compiler_timeout(analyzer):
    with patch(
        "src.languages.compiler_analyzer.shutil.which",
        return_value="gcc",
    ), patch(
        "src.languages.compiler_analyzer.subprocess.run",
        side_effect=__import__("subprocess").TimeoutExpired("gcc", 10),
    ):
        result = analyzer.analyze("int main() {}", "sample.c")

    assert result["available"] is True
    assert result["valid"] is False
    assert result["issues"][0].code == "COMPILER_TIMEOUT"


def test_compiler_error_fallback(analyzer):
    with patch(
        "src.languages.compiler_analyzer.shutil.which",
        return_value="gcc",
    ), patch(
        "src.languages.compiler_analyzer.subprocess.run",
        return_value=type(
            "Result",
            (),
            {"returncode": 1, "stderr": "", "stdout": ""},
        )(),
    ):
        result = analyzer.analyze("invalid", "sample.c")

    assert result["valid"] is False
    assert result["issues"][0].code == "COMPILER_ERROR"


@pytest.mark.parametrize(
    ("filename", "executable"),
    [
        ("sample.go", "gofmt"),
        ("sample.php", "php"),
        ("sample.rb", "ruby"),
        ("sample.sh", "bash"),
        ("sample.swift", "swiftc"),
        ("sample.lua", "luac"),
        ("sample.kt", "kotlinc"),
        ("sample.ts", "tsc"),
        ("sample.tsx", "tsc"),
        ("sample.ps1", "pwsh"),
        ("sample.dart", "dart"),
        ("sample.r", "Rscript"),
    ],
)
def test_extended_toolchains_are_registered(analyzer, filename, executable):
    from src.languages.compiler_analyzer import COMMANDS

    assert COMMANDS[__import__("pathlib").Path(filename).suffix][0] == executable
    with patch("src.languages.compiler_analyzer.shutil.which", return_value=None):
        result = analyzer.analyze("sample", filename)
    assert result["available"] is False
    assert "not installed" in result["message"]


def test_php_success_output_is_not_reported_as_an_error(analyzer):
    assert analyzer._parse_diagnostics(
        "No syntax errors detected in sample.php", "php", "sample.php"
    ) == []


def test_shell_diagnostic_line_is_extracted(analyzer):
    issues = analyzer._parse_diagnostics(
        "sample.sh: line 8: syntax error near unexpected token", "bash", "sample.sh"
    )
    assert len(issues) == 1
    assert issues[0].line == 8
    assert issues[0].severity == Severity.ERROR


def test_typescript_diagnostic_parsing_includes_line_and_column(analyzer):
    issues = analyzer._parse_diagnostics(
        "sample.ts(1,14): error TS1110: Type expected.", "tsc", "sample.ts"
    )
    assert len(issues) == 1
    assert issues[0].code == "TS1110"
    assert issues[0].line == 1
    assert issues[0].column == 14
    assert issues[0].severity == Severity.ERROR

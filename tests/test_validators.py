
"""Unit tests for input validation utilities."""

from __future__ import annotations

import pytest

from src.models import Language
from src.validators import (
    InputValidationError,
    validate_filename,
    validate_source_code,
    validate_submission,
    validate_test_code,
)


def test_validate_filename_accepts_valid_python_names() -> None:
    """Valid Python filenames and stems without extension should normalize cleanly."""
    assert validate_filename("solution.py") == "solution.py"
    assert validate_filename("  my_module-1  ") == "my_module-1.py"


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        "   ",
        "../secret.py",
        "dir/file.py",
        "dir\\file.py",
        ".hidden.py",
        "bad name!.py",
    ],
)
def test_validate_filename_rejects_unsafe_names(bad_name: str) -> None:
    """Unsafe filenames must be rejected."""
    with pytest.raises(InputValidationError):
        validate_filename(bad_name)


@pytest.mark.parametrize(
    ("filename", "expected_language"),
    [
        ("main.cpp", Language.CPP),
        ("App.java", Language.JAVA),
        ("script.js", Language.JAVASCRIPT),
        ("index.ts", Language.TYPESCRIPT),
        ("script.sh", Language.SHELL),
    ],
)
def test_validate_filename_accepts_supported_languages(
    filename: str,
    expected_language: Language,
) -> None:
    """Supported programming languages should be detected correctly."""
    submission = validate_submission("sample code", filename=filename)
    assert submission.language == expected_language


def test_validate_source_code_normalizes_line_endings() -> None:
    """CRLF line endings should normalize to LF."""
    result = validate_source_code("x = 1\r\nprint(x)\r\n")
    assert result == "x = 1\nprint(x)\n"


def test_validate_source_code_rejects_empty_null_and_oversized() -> None:
    """Empty input, null bytes, and oversized payloads must be rejected."""
    with pytest.raises(InputValidationError):
        validate_source_code("   \n\t  ")

    with pytest.raises(InputValidationError):
        validate_source_code("x = 1\x00")

    with pytest.raises(InputValidationError):
        validate_source_code("x = 1\n" * 100, max_bytes=50)


def test_validate_test_code_allows_empty_but_rejects_null_and_oversized() -> None:
    """Optional test code can be empty, but still enforces safety and size limits."""
    assert validate_test_code("") == ""

    with pytest.raises(InputValidationError):
        validate_test_code("assert True\x00")

    with pytest.raises(InputValidationError):
        validate_test_code("def test_a(): pass\n" * 10, max_bytes=30)


def test_validate_submission_returns_structured_input() -> None:
    """Full submission validation returns normalized SubmissionInput."""
    submission = validate_submission(
        source_code="def square(n):\r\n    return n * n\r\n",
        test_code="def test_square():\r\n    assert square(3) == 9\r\n",
        filename="math_utils",
    )

    assert submission.filename == "math_utils.py"
    assert submission.language == Language.PYTHON
    assert "\r" not in submission.source_code
    assert "\r" not in submission.test_code

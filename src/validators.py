"""Input validation utilities for submitted Python code, test suites, and filenames."""

from __future__ import annotations

import re
from pathlib import Path

from src.models import Language, SubmissionInput

_LANGUAGE_BY_EXTENSION = {
    ".py": Language.PYTHON,
    ".c": Language.C,
    ".h": Language.CPP,
    ".cpp": Language.CPP,
    ".cc": Language.CPP,
    ".cxx": Language.CPP,
    ".hpp": Language.CPP,
    ".java": Language.JAVA,
    ".js": Language.JAVASCRIPT,
    ".jsx": Language.JAVASCRIPT,
    ".ts": Language.TYPESCRIPT,
    ".tsx": Language.TYPESCRIPT,
    ".html": Language.HTML,
    ".css": Language.CSS,
    ".sql": Language.SQL,
    ".go": Language.GO,
    ".rs": Language.RUST,
    ".php": Language.PHP,
    ".rb": Language.RUBY,
    ".kt": Language.KOTLIN,
    ".swift": Language.SWIFT,
    ".dart": Language.DART,
    ".r": Language.R,
    ".sh": Language.SHELL,
    ".ps1": Language.POWERSHELL,
    ".lua": Language.LUA,
}

_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


class InputValidationError(ValueError):
    """Raised when user-submitted input fails safety or format validation."""

    def __init__(self, field: str, message: str) -> None:
        self.field = field
        self.message = message
        super().__init__(f"{field}: {message}")


def validate_filename(filename: str) -> str:
    """Validate and normalize a Python submission filename without path traversal."""
    if not isinstance(filename, str):
        raise InputValidationError("filename", "Filename must be a string.")

    cleaned = filename.strip()
    if not cleaned:
        raise InputValidationError("filename", "Filename cannot be empty.")

    if "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise InputValidationError(
            "filename", "Filename must be a plain file name without directory paths."
        )

    if cleaned.startswith("."):
        raise InputValidationError(
            "filename", "Hidden filenames starting with '.' are not allowed."
        )

    if not _SAFE_FILENAME_RE.match(cleaned):
        raise InputValidationError(
            "filename",
            "Filename may only contain letters, numbers, underscores, hyphens, and dots.",
        )

    from src.languages.detector import detect_language

    suffix = Path(cleaned).suffix.lower()

    if suffix == "":
        cleaned = f"{cleaned}.py"

    try:
        detect_language(cleaned)
    except ValueError as exc:
        raise InputValidationError(
            "filename", "This programming language is not supported."
        ) from exc

    return cleaned


def _validate_code_text(
    text: str,
    *,
    field: str,
    max_bytes: int,
    allow_empty: bool,
) -> str:
    """Validate code text type, null bytes, emptiness, and UTF-8 byte length."""
    if not isinstance(text, str):
        raise InputValidationError(field, f"{field} must be a string.")

    if "\x00" in text:
        raise InputValidationError(field, f"{field} cannot contain null bytes.")

    normalized = text.replace("\r\n", "\n").replace("\r", "\n")

    if not allow_empty and not normalized.strip():
        raise InputValidationError(field, "Source code cannot be empty or whitespace only.")

    byte_length = len(normalized.encode("utf-8"))
    if byte_length > max_bytes:
        raise InputValidationError(
            field,
            f"{field} exceeds maximum allowed size ({byte_length} > {max_bytes} bytes).",
        )

    return normalized


def validate_source_code(source_code: str, *, max_bytes: int = 65_536) -> str:
    """Validate submitted Python source code."""
    return _validate_code_text(
        source_code,
        field="source_code",
        max_bytes=max_bytes,
        allow_empty=False,
    )


def validate_test_code(test_code: str, *, max_bytes: int = 65_536) -> str:
    """Validate optional user-submitted pytest test code."""
    return _validate_code_text(
        test_code,
        field="test_code",
        max_bytes=max_bytes,
        allow_empty=True,
    )


def validate_submission(
    source_code: str,
    test_code: str = "",
    filename: str = "submission.py",
    *,
    max_code_bytes: int = 65_536,
    max_tests_bytes: int = 65_536,
) -> SubmissionInput:
    """Validate all submission inputs and return a structured SubmissionInput."""
    safe_filename = validate_filename(filename)
    safe_source = validate_source_code(source_code, max_bytes=max_code_bytes)
    safe_tests = validate_test_code(test_code, max_bytes=max_tests_bytes)

    language = _LANGUAGE_BY_EXTENSION[Path(safe_filename).suffix.lower()]

    return SubmissionInput(
        filename=safe_filename,
        source_code=safe_source,
        test_code=safe_tests,
        language=language,
    )

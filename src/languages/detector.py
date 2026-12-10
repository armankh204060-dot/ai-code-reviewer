
"""Language detection utilities for AI Code Reviewer."""

from pathlib import Path

SUPPORTED_LANGUAGES = {
    ".py": "Python",
    ".c": "C",
    ".h": "C/C++ Header",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".java": "Java",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".html": "HTML",
    ".css": "CSS",
    ".sql": "SQL",
    ".go": "Go",
    ".rs": "Rust",
    ".php": "PHP",
    ".rb": "Ruby",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".dart": "Dart",
    ".r": "R",
    ".sh": "Shell",
    ".ps1": "PowerShell",
    ".lua": "Lua",
}


def detect_language(filename: str) -> str:
    """Detect a programming language from a filename extension."""
    extension = Path(filename).suffix.lower()
    language = SUPPORTED_LANGUAGES.get(extension)
    if language is None:
        raise ValueError(f"Unsupported file extension: {extension or 'none'}")
    return language


def get_supported_extensions() -> list[str]:
    """Return all supported file extensions."""
    return sorted(SUPPORTED_LANGUAGES)

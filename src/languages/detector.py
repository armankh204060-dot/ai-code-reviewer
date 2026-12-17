"""Language detection utilities backed by the central capability registry."""

from pathlib import Path

from src.languages.registry import SUPPORTED_LANGUAGES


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

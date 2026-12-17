"""Language detection, capability metadata, and static syntax checks."""

from src.languages.detector import detect_language, get_supported_extensions
from src.languages.registry import get_language_capabilities, get_language_profile

__all__ = [
    "detect_language",
    "get_supported_extensions",
    "get_language_capabilities",
    "get_language_profile",
]

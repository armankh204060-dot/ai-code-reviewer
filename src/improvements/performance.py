"""Memory-safe performance helpers for review operations."""

import hashlib


def content_digest(content: str) -> str:
    """Return a SHA-256 digest without retaining submitted source in memory."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def clear_performance_cache() -> None:
    """Compatibility no-op: source-code caching is intentionally disabled."""


def performance_cache_info() -> dict[str, int]:
    """Return zeroed cache statistics for compatibility with existing callers."""
    return {
        "hits": 0,
        "misses": 0,
        "size": 0,
        "max_size": 0,
    }

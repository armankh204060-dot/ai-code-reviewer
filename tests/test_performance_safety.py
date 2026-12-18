"""Tests for memory-safe performance helpers."""

import hashlib

from src.improvements.performance import (
    clear_performance_cache,
    content_digest,
    performance_cache_info,
)


def test_content_digest_matches_sha256():
    assert content_digest("hello") == hashlib.sha256(b"hello").hexdigest()


def test_content_digest_is_deterministic():
    assert content_digest("sample") == content_digest("sample")


def test_different_content_has_different_digest():
    assert content_digest("first") != content_digest("second")


def test_cache_is_disabled_and_reports_zero_retention():
    clear_performance_cache()
    assert performance_cache_info() == {
        "hits": 0,
        "misses": 0,
        "size": 0,
        "max_size": 0,
    }

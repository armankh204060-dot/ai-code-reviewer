"""Tests for non-destructive source code comparison."""

from src.improvements.comparison import compare_code, compare_reviews


def test_compare_code_identical_sources():
    result = compare_code("x = 1\n", "x = 1\n")
    assert result["similarity"] == 100
    assert result["added"] == 0
    assert result["removed"] == 0
    assert result["diff"] == ""


def test_compare_code_detects_added_and_removed_lines():
    result = compare_code("x = 1\ny = 2\n", "x = 1\nz = 3\n")
    assert result["added"] == 1
    assert result["removed"] == 1
    assert "original" in result["diff"]
    assert "updated" in result["diff"]


def test_compare_code_handles_empty_versions():
    result = compare_code("", "new_line = True")
    assert result["added"] == 1
    assert result["removed"] == 0
    assert result["old_lines"] == 0
    assert result["new_lines"] == 1


def test_existing_review_comparison_still_works():
    result = compare_reviews({"score": 40}, {"score": 75})
    assert result["score"]["change"] == 35

"""End-to-end smoke tests for the improvement modules."""
from src.improvements.autofix import generate_safe_patch
from src.improvements.comparison import compare_reviews
from src.improvements.metrics import analyze_metrics
from src.improvements.performance import content_digest
from src.improvements.security import inspect_python


def test_metrics():
    result = analyze_metrics("def hello():\n    return 1\n")
    assert result["valid"] and result["functions"] == 1

def test_autofix_is_non_destructive():
    result = generate_safe_patch("x = 1  ")
    assert result["success"] and result["applied"] is False

def test_comparison():
    result = compare_reviews({"score": 50}, {"score": 70})
    assert result["score"]["change"] == 20

def test_performance_digest():
    assert content_digest("hello") == content_digest("hello")

def test_security():
    assert inspect_python("eval('1')")[0]["rule"] == "dynamic-execution"

def test_autofix_rejects_invalid_python():
    from src.improvements.autofix import generate_safe_patch

    result = generate_safe_patch("def broken(:\n    pass")
    assert result["success"] is False
    assert result["applied"] is False


def test_autofix_creates_original_backup(tmp_path):
    from src.improvements.autofix import apply_safe_patch

    target = tmp_path / "sample.py"
    original = "x = 1  "
    target.write_text(original, encoding="utf-8")

    result = apply_safe_patch(original, str(target))

    assert result["success"] is True
    assert result["applied"] is True
    assert target.read_text(encoding="utf-8") == "x = 1\n"
    assert target.with_suffix(".py.autofix.bak").read_text(encoding="utf-8") == original


def test_autofix_refuses_existing_backup(tmp_path):
    from src.improvements.autofix import apply_safe_patch

    target = tmp_path / "sample.py"
    target.write_text("original", encoding="utf-8")
    target.with_suffix(".py.autofix.bak").write_text("old backup", encoding="utf-8")

    result = apply_safe_patch("x = 1  ", str(target))

    assert result["success"] is False
    assert target.read_text(encoding="utf-8") == "original"


def test_autofix_does_not_change_valid_unchanged_file(tmp_path):
    from src.improvements.autofix import apply_safe_patch

    target = tmp_path / "clean.py"
    original = "x = 1\n"
    target.write_text(original, encoding="utf-8")

    result = apply_safe_patch(original, str(target))

    assert result["success"] is True
    assert result["applied"] is False
    assert target.read_text(encoding="utf-8") == original

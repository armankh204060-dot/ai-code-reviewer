"""Review-to-review comparison without changing stored reviews."""
from typing import Any


def compare_reviews(old: dict[str, Any], new: dict[str, Any]) -> dict:
    def number(data, key):
        try:
            return float(data.get(key, 0) or 0)
        except (TypeError, ValueError):
            return 0.0

    keys = ("score", "issues", "complexity", "security_issues")
    result = {}
    for key in keys:
        before, after = number(old, key), number(new, key)
        result[key] = {
            "before": before,
            "after": after,
            "change": round(after - before, 2),
        }
    return result

def compare_code(old_code: str, new_code: str) -> dict[str, Any]:
    """Return a non-destructive line-by-line comparison of two code versions."""
    import difflib

    old_lines = old_code.splitlines()
    new_lines = new_code.splitlines()

    matcher = difflib.SequenceMatcher(
        None,
        old_lines,
        new_lines,
        autojunk=False,
    )

    added = 0
    removed = 0
    for operation, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if operation == "insert":
            added += new_end - new_start
        elif operation == "delete":
            removed += old_end - old_start
        elif operation == "replace":
            removed += old_end - old_start
            added += new_end - new_start

    diff = "\\n".join(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile="original",
            tofile="updated",
            lineterm="",
        )
    )

    return {
        "similarity": round(matcher.ratio() * 100, 2),
        "added": added,
        "removed": removed,
        "old_lines": len(old_lines),
        "new_lines": len(new_lines),
        "diff": diff,
    }


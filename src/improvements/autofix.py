"""Safe, non-destructive Python auto-fix suggestions."""
import ast
import difflib
import py_compile
import tempfile
from pathlib import Path


def validate_python(source: str) -> dict:
    try:
        ast.parse(source)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.py"
            path.write_text(source, encoding="utf-8")
            py_compile.compile(str(path), doraise=True)
        return {"valid": True, "error": None}
    except (SyntaxError, py_compile.PyCompileError) as exc:
        return {"valid": False, "error": str(exc)}


def generate_safe_patch(source: str) -> dict:
    validation = validate_python(source)
    if not validation["valid"]:
        return {
            "success": False,
            "error": validation["error"],
            "patch": "",
            "applied": False,
        }

    lines = source.splitlines(keepends=True)
    fixed = [
        line.rstrip() + ("\n" if line.endswith(("\n", "\r")) else "")
        for line in lines
    ]

    if source and not source.endswith("\n"):
        fixed[-1] += "\n"

    suggested = "".join(fixed)
    result = validate_python(suggested)

    if not result["valid"]:
        return {
            "success": False,
            "error": result["error"],
            "patch": "",
            "applied": False,
        }

    patch = "".join(difflib.unified_diff(
        lines,
        fixed,
        fromfile="original.py",
        tofile="suggested.py",
    ))

    return {
        "success": True,
        "changed": source != suggested,
        "original": source,
        "suggested": suggested,
        "patch": patch,
        "validation": result,
        "applied": False,
    }


def apply_safe_patch(source: str, destination: str) -> dict:
    result = generate_safe_patch(source)

    if not result["success"]:
        return result

    if not result["changed"]:
        return {"success": True, "changed": False, "applied": False}

    target = Path(destination).resolve()

    if target.exists() and target.is_symlink():
        return {"success": False, "error": "Symlink destinations are not allowed."}

    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists():
        backup = target.with_suffix(target.suffix + ".autofix.bak")
        if backup.exists():
            return {"success": False, "error": "Backup already exists; refusing to overwrite."}
        backup.write_bytes(target.read_bytes())

    temporary = target.with_name(target.name + ".autofix.tmp")

    try:
        temporary.write_text(result["suggested"], encoding="utf-8")
        check = validate_python(temporary.read_text(encoding="utf-8"))
        if not check["valid"]:
            raise ValueError(check["error"])
        temporary.replace(target)
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        return {"success": False, "error": str(exc), "applied": False}

    return {
        "success": True,
        "changed": True,
        "applied": True,
        "destination": str(target),
        "backup": str(backup) if target.exists() and backup.exists() else None,
    }

"""Security checks for source files and deployment configuration."""
import ast
from pathlib import Path

DANGEROUS_CALLS = {"eval", "exec", "compile", "__import__"}

def inspect_python(source: str) -> list[dict]:
    findings = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [{"severity": "ERROR", "rule": "syntax", "detail": str(exc)}]

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else ""
            if name in DANGEROUS_CALLS:
                findings.append({
                    "severity": "WARNING",
                    "rule": "dynamic-execution",
                    "line": node.lineno,
                    "detail": f"Review use of {name}().",
                })
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if any(word in node.value.lower() for word in ("api_key=", "password=", "secret=")):
                findings.append({
                    "severity": "WARNING",
                    "rule": "possible-hardcoded-secret",
                    "line": getattr(node, "lineno", 0),
                    "detail": "Possible hard-coded secret. Verify manually.",
                })
    return findings

def inspect_deployment(root: str = ".") -> dict:
    base = Path(root)
    expected = ["Dockerfile", "docker-compose.yml", ".dockerignore", ".env.example"]
    return {name: (base / name).is_file() for name in expected}

"""Repository-level Python dependency analysis without importing or executing source."""

from __future__ import annotations

import ast
import sys
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath


@dataclass(frozen=True)
class Dependency:
    source_file: str
    target_module: str
    target_file: str


@dataclass(frozen=True)
class UnresolvedImport:
    source_file: str
    module: str
    line: int


@dataclass
class RepositoryAnalysis:
    files_scanned: int = 0
    python_files_scanned: int = 0
    non_python_files: int = 0
    syntax_errors: list[dict[str, str]] = field(default_factory=list)
    internal_dependencies: list[Dependency] = field(default_factory=list)
    external_dependencies: list[str] = field(default_factory=list)
    unresolved_internal_imports: list[UnresolvedImport] = field(default_factory=list)

    @property
    def dependency_count(self) -> int:
        return len(self.internal_dependencies)

    def as_dict(self) -> dict:
        return {
            "files_scanned": self.files_scanned,
            "python_files_scanned": self.python_files_scanned,
            "non_python_files": self.non_python_files,
            "syntax_errors": self.syntax_errors,
            "internal_dependencies": [asdict(item) for item in self.internal_dependencies],
            "external_dependencies": self.external_dependencies,
            "unresolved_internal_imports": [
                asdict(item) for item in self.unresolved_internal_imports
            ],
            "dependency_count": self.dependency_count,
        }


def _module_for_path(path: str) -> str | None:
    pure = PurePosixPath(path.replace("\\", "/"))
    if pure.suffix.lower() != ".py" or pure.is_absolute() or ".." in pure.parts:
        return None
    parts = list(pure.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) if parts else None


def _resolve_relative(module: str, level: int, imported: str | None) -> str:
    package_parts = module.split(".")[:-1]
    keep = max(0, len(package_parts) - level + 1)
    base = package_parts[:keep]
    if imported:
        base.extend(imported.split("."))
    return ".".join(base)


def analyze_repository(files: list[tuple[str, str]]) -> RepositoryAnalysis:
    """Map Python imports to repository files; source is parsed but never imported."""
    result = RepositoryAnalysis(files_scanned=len(files))
    python_sources: dict[str, tuple[str, str]] = {}
    module_to_file: dict[str, str] = {}
    package_names: set[str] = set()

    for path, source in files:
        module = _module_for_path(path)
        if module is None:
            result.non_python_files += 1
            continue
        result.python_files_scanned += 1
        python_sources[path] = (module, source)
        module_to_file[module] = path
        parts = module.split(".")
        for index in range(1, len(parts) + 1):
            package_names.add(".".join(parts[:index]))

    stdlib = set(getattr(sys, "stdlib_module_names", set()))
    external: set[str] = set()
    dependencies: set[tuple[str, str, str]] = set()
    unresolved: set[tuple[str, str, int]] = set()

    for path, (current_module, source) in python_sources.items():
        try:
            tree = ast.parse(source, filename=path)
        except (SyntaxError, ValueError) as exc:
            message = exc.msg if isinstance(exc, SyntaxError) else str(exc)
            result.syntax_errors.append({"file": path, "message": message})
            continue

        for node in ast.walk(tree):
            imported_modules: list[tuple[str, int, bool, bool]] = []
            if isinstance(node, ast.Import):
                imported_modules.extend(
                    (alias.name, node.lineno, False, False) for alias in node.names
                )
            elif isinstance(node, ast.ImportFrom):
                base = _resolve_relative(current_module, node.level, node.module)
                if base:
                    imported_modules.append((base, node.lineno, node.level > 0, True))
                for alias in node.names:
                    candidate = f"{base}.{alias.name}" if base and alias.name != "*" else ""
                    if candidate in module_to_file:
                        imported_modules.append((candidate, node.lineno, node.level > 0, True))

            for imported, line, is_relative, exact_only in imported_modules:
                target = imported
                if not exact_only:
                    while target and target not in module_to_file:
                        target = target.rpartition(".")[0]
                if target in module_to_file:
                    if module_to_file[target] != path:
                        dependencies.add((path, target, module_to_file[target]))
                    continue

                top_level = imported.split(".", 1)[0]
                if top_level in stdlib or top_level == "__future__":
                    continue
                if is_relative or top_level in package_names:
                    unresolved.add((path, imported, line))
                else:
                    external.add(top_level)

    result.internal_dependencies = [
        Dependency(source_file=source, target_module=module, target_file=target)
        for source, module, target in sorted(dependencies)
    ]
    result.external_dependencies = sorted(external)
    result.unresolved_internal_imports = [
        UnresolvedImport(source_file=source, module=module, line=line)
        for source, module, line in sorted(unresolved)
    ]
    result.syntax_errors.sort(key=lambda item: item["file"])
    return result

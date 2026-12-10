"""Safe structural analysis of Python source using the standard-library AST parser."""

from __future__ import annotations

import ast

from src.models import ASTAnalysisResult, CodeIssue, MetricStatus, Severity


class _StructureVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.functions: set[str] = set()
        self.classes: set[str] = set()
        self.imports: set[str] = set()
        self.variables: set[str] = set()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.functions.add(node.name)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.functions.add(node.name)
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.classes.add(node.name)
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        self.imports.update(alias.name for alias in node.names)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        self.imports.update(
            f"{module}.{alias.name}".lstrip(".") for alias in node.names
        )

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Store):
            self.variables.add(node.id)


class ASTAnalyzer:
    """Parse source without executing it and report verified structural facts."""

    def analyze(self, source_code: str) -> ASTAnalysisResult:
        line_count = len(source_code.splitlines())
        non_empty_lines = sum(bool(line.strip()) for line in source_code.splitlines())

        try:
            tree = ast.parse(source_code)
        except SyntaxError as exc:
            line = exc.lineno if exc.lineno and exc.lineno > 0 else None
            column = exc.offset if exc.offset and exc.offset > 0 else None
            message = f"Invalid Python syntax: {exc.msg}"
            issue = CodeIssue(
                source="ast",
                code="AST_SYNTAX_ERROR",
                message=message,
                line=line,
                column=column,
                severity=Severity.ERROR,
                category="syntax",
                confidence="detected",
            )
            return ASTAnalysisResult(
                status=MetricStatus.VERIFIED,
                syntax_valid=False,
                syntax_error=message,
                line_count=line_count,
                non_empty_lines=non_empty_lines,
                issues=[issue],
            )
        except ValueError as exc:
            message = f"Unable to parse Python source: {exc}"
            issue = CodeIssue(
                source="ast",
                code="AST_PARSE_ERROR",
                message=message,
                severity=Severity.ERROR,
                category="syntax",
                confidence="detected",
            )
            return ASTAnalysisResult(
                status=MetricStatus.FAILED,
                syntax_valid=False,
                syntax_error=message,
                line_count=line_count,
                non_empty_lines=non_empty_lines,
                issues=[issue],
            )
        except RecursionError:
            message = "Python source exceeded the parser's nesting limit."
            issue = CodeIssue(
                source="ast",
                code="AST_PARSE_LIMIT",
                message=message,
                severity=Severity.ERROR,
                category="analysis",
                confidence="detected",
            )
            return ASTAnalysisResult(
                status=MetricStatus.FAILED,
                syntax_valid=False,
                syntax_error=message,
                line_count=line_count,
                non_empty_lines=non_empty_lines,
                issues=[issue],
            )

        visitor = _StructureVisitor()
        visitor.visit(tree)
        return ASTAnalysisResult(
            status=MetricStatus.VERIFIED,
            syntax_valid=True,
            line_count=line_count,
            non_empty_lines=non_empty_lines,
            functions=sorted(visitor.functions),
            classes=sorted(visitor.classes),
            imports=sorted(visitor.imports),
            variables=sorted(visitor.variables),
        )

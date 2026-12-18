"""Advanced static code metrics for Python source."""

import ast

BRANCH_NODES = (
    ast.If, ast.For, ast.AsyncFor, ast.While,
    ast.ExceptHandler, ast.IfExp, ast.Assert,
)

class FunctionMetrics(ast.NodeVisitor):
    def __init__(self):
        self.complexity = 1
        self.max_nesting = 0
        self.nesting = 0

    def visit_FunctionDef(self, node):
        return

    def visit_AsyncFunctionDef(self, node):
        return

    def visit_Lambda(self, node):
        return

    def visit_If(self, node):
        self.complexity += 1
        self._nested(node)

    def visit_For(self, node):
        self.complexity += 1
        self._nested(node)

    def visit_AsyncFor(self, node):
        self.complexity += 1
        self._nested(node)

    def visit_While(self, node):
        self.complexity += 1
        self._nested(node)

    def visit_IfExp(self, node):
        self.complexity += 1
        self.generic_visit(node)

    def visit_BoolOp(self, node):
        self.complexity += max(0, len(node.values) - 1)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node):
        self.complexity += 1
        self._nested(node)

    def _nested(self, node):
        self.nesting += 1
        self.max_nesting = max(self.max_nesting, self.nesting)
        for child in node.body:
            self.visit(child)
        for child in getattr(node, "orelse", []):
            self.visit(child)
        self.nesting -= 1


def analyze_metrics(source: str) -> dict:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return {"valid": False, "error": str(exc)}

    functions = [
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]

    function_results = []
    documented = 0
    total_complexity = 0

    for function in functions:
        analyzer = FunctionMetrics()
        for statement in function.body:
            analyzer.visit(statement)

        length = (function.end_lineno or function.lineno) - function.lineno + 1
        has_docstring = ast.get_docstring(function) is not None
        documented += int(has_docstring)
        total_complexity += analyzer.complexity

        function_results.append({
            "name": function.name,
            "line": function.lineno,
            "lines": length,
            "cyclomatic_complexity": analyzer.complexity,
            "nesting_depth": analyzer.max_nesting,
            "has_docstring": has_docstring,
        })

    lines = len(source.splitlines())
    average_complexity = round(total_complexity / max(1, len(functions)), 2)

    return {
        "valid": True,
        "lines": lines,
        "functions": len(functions),
        "classes": len(classes),
        "imports": len(imports),
        "branch_count": sum(
            isinstance(node, BRANCH_NODES) for node in ast.walk(tree)
        ),
        "average_function_length": round(
            sum(item["lines"] for item in function_results) / max(1, len(functions)), 2
        ),
        "average_cyclomatic_complexity": average_complexity,
        "documented_functions": documented,
        "docstring_coverage_percent": round(
            documented * 100 / max(1, len(functions)), 2
        ),
        "long_functions": [
            item for item in function_results if item["lines"] > 50
        ],
        "high_complexity_functions": [
            item for item in function_results
            if item["cyclomatic_complexity"] > 10
        ],
        "deeply_nested_functions": [
            item for item in function_results if item["nesting_depth"] > 4
        ],
        "function_details": function_results,
    }

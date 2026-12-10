"""Conservative AST heuristics for informational time/space complexity estimates."""

from __future__ import annotations

import ast

from src.models import ComplexityEstimate, MetricStatus


class _ComplexityVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.loop_depth = 0
        self.max_loop_depth = 0
        self.has_while_loop = False
        self.has_recursion = False
        self.has_collection_growth = False
        self.function_stack: list[str] = []

    def _enter_loop(self) -> None:
        self.loop_depth += 1
        self.max_loop_depth = max(self.max_loop_depth, self.loop_depth)

    def visit_For(self, node: ast.For) -> None:
        self._enter_loop()
        try:
            self.generic_visit(node)
        finally:
            self.loop_depth -= 1

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self._enter_loop()
        try:
            self.generic_visit(node)
        finally:
            self.loop_depth -= 1

    def visit_While(self, node: ast.While) -> None:
        self.has_while_loop = True
        self._enter_loop()
        try:
            self.generic_visit(node)
        finally:
            self.loop_depth -= 1

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        self.visit(node.args)
        if node.returns is not None:
            self.visit(node.returns)

        previous_loop_depth = self.loop_depth
        self.loop_depth = 0
        self.function_stack.append(node.name)
        try:
            for statement in node.body:
                self.visit(statement)
        finally:
            self.function_stack.pop()
            self.loop_depth = previous_loop_depth

    def _visit_comprehension(self, node: ast.ListComp | ast.SetComp | ast.GeneratorExp) -> None:
        self.has_collection_growth |= not isinstance(node, ast.GeneratorExp)
        entered = 0
        try:
            for generator in node.generators:
                self.visit(generator.iter)
                self._enter_loop()
                entered += 1
                self.visit(generator.target)
                for condition in generator.ifs:
                    self.visit(condition)
            self.visit(node.elt)
        finally:
            self.loop_depth -= entered

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._visit_comprehension(node)

    def visit_SetComp(self, node: ast.SetComp) -> None:
        self._visit_comprehension(node)

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self._visit_comprehension(node)

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self.has_collection_growth = True
        entered = 0
        try:
            for generator in node.generators:
                self.visit(generator.iter)
                self._enter_loop()
                entered += 1
                self.visit(generator.target)
                for condition in generator.ifs:
                    self.visit(condition)
            self.visit(node.key)
            self.visit(node.value)
        finally:
            self.loop_depth -= entered

    def visit_Call(self, node: ast.Call) -> None:
        if self.function_stack:
            current_function = self.function_stack[-1]
            if isinstance(node.func, ast.Name) and node.func.id == current_function:
                self.has_recursion = True
            elif (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == current_function
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in {"self", "cls"}
            ):
                self.has_recursion = True

        if isinstance(node.func, ast.Attribute) and node.func.attr in {
            "add",
            "append",
            "extend",
            "insert",
            "update",
        }:
            self.has_collection_growth = True
        self.generic_visit(node)


class ComplexityEstimator:
    """Estimate complexity from AST shape; never treat an estimate as a proof or score."""

    def estimate(self, source_code: str) -> ComplexityEstimate:
        try:
            tree = ast.parse(source_code)
        except (SyntaxError, ValueError) as exc:
            return ComplexityEstimate(
                status=MetricStatus.UNAVAILABLE,
                estimated_time="Unavailable: invalid Python syntax",
                estimated_space="Unavailable: invalid Python syntax",
                reasoning=[f"Cannot estimate complexity because parsing failed: {exc}"],
            )
        except RecursionError:
            return ComplexityEstimate(
                status=MetricStatus.UNAVAILABLE,
                estimated_time="Unavailable: parser nesting limit exceeded",
                estimated_space="Unavailable: parser nesting limit exceeded",
                reasoning=[
                    "Cannot estimate complexity because the parser nesting limit was exceeded."
                ],
            )

        visitor = _ComplexityVisitor()
        visitor.visit(tree)
        reasoning: list[str] = []

        if visitor.has_recursion:
            estimated_time = "Unknown (recursive growth depends on the recurrence)"
            estimated_space = "Unknown (recursive stack depth depends on the input)"
            reasoning.append(
                "Direct self-recursion was detected; its recurrence and stopping behavior "
                "cannot be proven from this syntax-only estimate."
            )
        elif visitor.has_while_loop:
            estimated_time = "Unknown (a while-loop iteration bound cannot be proven)"
            reasoning.append(
                "A while-loop was detected; static syntax alone cannot establish "
                "its iteration bound."
            )
            estimated_space = self._estimate_space(visitor, reasoning)
        elif visitor.max_loop_depth:
            depth = visitor.max_loop_depth
            exponent = f"n^{depth}" if depth > 1 else "n"
            estimated_time = f"O({exponent}) (heuristic estimate)"
            reasoning.append(
                f"Maximum observed loop/comprehension nesting is {depth}; the estimate assumes "
                "each bound scales with input size."
            )
            estimated_space = self._estimate_space(visitor, reasoning)
        else:
            estimated_time = "O(1) (heuristic estimate)"
            reasoning.append(
                "No loop or direct recursion was detected; calls to other functions or libraries "
                "may still dominate runtime."
            )
            estimated_space = self._estimate_space(visitor, reasoning)

        return ComplexityEstimate(
            status=MetricStatus.ESTIMATED,
            estimated_time=estimated_time,
            estimated_space=estimated_space,
            max_loop_depth=visitor.max_loop_depth,
            has_recursion=visitor.has_recursion,
            reasoning=reasoning,
        )

    @staticmethod
    def _estimate_space(
        visitor: _ComplexityVisitor,
        reasoning: list[str],
    ) -> str:
        if visitor.has_collection_growth:
            reasoning.append(
                "A growing collection operation or comprehension was detected; its size is "
                "reported as a heuristic."
            )
            return "O(n) auxiliary space (heuristic estimate)"

        reasoning.append(
            "No obvious growing collection operation was detected; hidden allocations are not "
            "included in this estimate."
        )
        return "O(1) auxiliary space (heuristic estimate)"

from src.analyzers.multilanguage_complexity import MultiLanguageComplexityEstimator
from src.models import MetricStatus


def test_estimates_single_loop_for_javascript():
    result = MultiLanguageComplexityEstimator().estimate(
        "function sum(a) {\n for (let i = 0; i < a.length; i++) { total += a[i]; }\n}",
        "sum.js",
    )
    assert result.status == MetricStatus.ESTIMATED
    assert result.max_loop_depth == 1
    assert result.estimated_time.startswith("O(n)")


def test_estimates_nested_loops_for_cpp():
    source = "int main() {\n for(int i=0;i<n;i++) {\n  for(int j=0;j<n;j++) { work(); }\n }\n}"
    result = MultiLanguageComplexityEstimator().estimate(source, "main.cpp")
    assert result.max_loop_depth >= 2
    assert "O(n^2)" in result.estimated_time


def test_estimate_marks_all_results_as_heuristic_and_not_scored():
    result = MultiLanguageComplexityEstimator().estimate("let x = 1;", "main.ts")
    assert result.status == MetricStatus.ESTIMATED
    assert result.scored is False
    assert "not a full parser" in result.disclaimer


def test_comments_and_strings_do_not_create_loop_hits():
    result = MultiLanguageComplexityEstimator().estimate(
        '// for (;;) { fake }\nconst text = "while (true)";\n', "app.js"
    )
    assert result.max_loop_depth == 0
    assert result.estimated_time.startswith("O(1)")

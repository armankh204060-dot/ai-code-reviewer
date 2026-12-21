from src.analyzers.language_bugs import LANGUAGE_RULES, LanguageBugAnalyzer
from src.models import Language, Severity


def test_registry_covers_every_supported_language():
    assert set(LANGUAGE_RULES) == set(Language)
    assert len(LANGUAGE_RULES) >= 20


def test_python_reports_explicit_none_dereference_and_empty_handler():
    result = LanguageBugAnalyzer().analyze(
        "value = None\nvalue.name\ntry:\n    run()\nexcept ValueError:\n    pass\n",
        Language.PYTHON,
    )
    by_rule = {finding.rule_id: finding for finding in result.findings}
    assert by_rule["PY_NONE_DEREFERENCE"].line == 2
    assert by_rule["BUG_EMPTY_HANDLER"].line == 5
    assert all(finding.source == "heuristic" for finding in result.findings)


def test_javascript_loose_equality_and_unreachable_statement():
    result = LanguageBugAnalyzer().analyze(
        "function check(x) {\n  return x == 1;\n  alert(x);\n}\n",
        Language.JAVASCRIPT,
    )
    assert {finding.rule_id for finding in result.findings} == {
        "JS_LOOSE_EQUALITY",
        "BUG_UNREACHABLE_AFTER_EXIT",
    }
    assert all(finding.severity in Severity for finding in result.findings)


def test_shell_expansion_is_reported_but_literal_command_is_not():
    analyzer = LanguageBugAnalyzer()
    assert not analyzer.analyze("echo hello\n", Language.SHELL).findings
    finding = analyzer.analyze('eval "$user_input"\n', Language.SHELL).findings[0]
    assert finding.rule_id == "BUG_DYNAMIC_SHELL_COMMAND"
    assert finding.line == 1


def test_nonmatching_comparison_and_comments_do_not_create_findings():
    result = LanguageBugAnalyzer().analyze(
        "// value == value\nif (left === right) { return; }\n",
        Language.JAVASCRIPT,
    )
    assert not result.findings
    intentional_null_check = LanguageBugAnalyzer().analyze(
        "if (value == null) { return; }", Language.JAVASCRIPT
    )
    assert not intentional_null_check.findings


def test_python_resource_warning_avoids_with_open():
    analyzer = LanguageBugAnalyzer()
    raw_open = analyzer.analyze("handle = open(path)\n", Language.PYTHON)
    safe_open = analyzer.analyze("with open(path) as handle:\n    read(handle)\n", Language.PYTHON)
    assert any(f.rule_id == "PY_OPEN_WITHOUT_CONTEXT_MANAGER" for f in raw_open.findings)
    assert not any(f.rule_id == "PY_OPEN_WITHOUT_CONTEXT_MANAGER" for f in safe_open.findings)


def test_c_null_pointer_warning_requires_same_line_dereference():
    analyzer = LanguageBugAnalyzer()
    assert not analyzer.analyze("int *p = NULL;\n", Language.C).findings
    assert analyzer.analyze("int *p = NULL; *p = 3;\n", Language.C).findings[0].rule_id == (
        "CPP_NULL_POINTER_DEREFERENCE"
    )

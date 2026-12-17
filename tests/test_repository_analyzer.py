from src.repository_analyzer import analyze_repository


def test_maps_internal_python_imports_and_external_packages():
    files = [
        ("app.py", "import os\nimport requests\nfrom src.services.user import get_user\n"),
        ("src/__init__.py", ""),
        ("src/services/__init__.py", ""),
        ("src/services/user.py", "def get_user():\n    return True\n"),
        ("README.md", "# project\n"),
    ]

    result = analyze_repository(files)

    assert result.files_scanned == 5
    assert result.python_files_scanned == 4
    assert result.non_python_files == 1
    assert result.external_dependencies == ["requests"]
    assert any(
        item.source_file == "app.py" and item.target_file == "src/services/user.py"
        for item in result.internal_dependencies
    )
    assert not result.syntax_errors


def test_detects_relative_imports_and_unresolved_local_modules():
    files = [
        ("pkg/__init__.py", ""),
        ("pkg/main.py", "from .utils import helper\nfrom .missing import value\n"),
        ("pkg/utils.py", "def helper():\n    return 1\n"),
    ]

    result = analyze_repository(files)

    assert any(item.target_file == "pkg/utils.py" for item in result.internal_dependencies)
    assert any(
        item.source_file == "pkg/main.py" and item.module == "pkg.missing"
        for item in result.unresolved_internal_imports
    )


def test_reports_python_syntax_errors_without_executing_source():
    result = analyze_repository([
        ("broken.py", "def broken(:\n    pass\n"),
        ("safe.py", "raise RuntimeError('must not execute')\n"),
    ])

    assert len(result.syntax_errors) == 1
    assert result.syntax_errors[0]["file"] == "broken.py"
    assert result.python_files_scanned == 2


def test_non_python_repository_is_reported_without_false_python_metrics():
    result = analyze_repository([
        ("src/app.js", "import x from 'x';"),
        ("README.md", "hello"),
    ])

    assert result.files_scanned == 2
    assert result.python_files_scanned == 0
    assert result.non_python_files == 2
    assert result.internal_dependencies == []

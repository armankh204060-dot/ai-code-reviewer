from src.languages.detector import detect_language, get_supported_extensions
from src.languages.registry import get_language_capabilities, get_language_profile
from src.models import Language
from src.validators import validate_filename


def test_registry_is_the_single_source_for_extension_detection():
    assert detect_language("file.tsx") == "TypeScript"
    assert validate_filename("file.tsx") == "file.tsx"
    assert get_language_profile("file.tsx").language_value == Language.TYPESCRIPT.value
    assert ".go" in get_supported_extensions()


def test_capabilities_distinguish_optional_tools_from_supported_languages():
    capabilities = get_language_capabilities()
    assert any(row["language"] == "HTML" and row["syntax_tool"] is None for row in capabilities)
    assert any(row["language"] == "Python" and row["python_ast"] is True for row in capabilities)
    assert len(get_supported_extensions()) >= 26

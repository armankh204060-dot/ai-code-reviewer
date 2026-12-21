"""Central capability registry for supported source-language extensions.

A language being accepted by the application does not imply that every optional
compiler/linter is installed. Capability labels keep verified checks separate
from heuristic or unavailable analysis.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageProfile:
    name: str
    language_value: str
    extensions: tuple[str, ...]
    syntax_tool: str | None = None
    syntax_check_kind: str = "unavailable"
    python_ast: bool = False
    python_lint: bool = False
    complexity_kind: str = "heuristic-unavailable"


_PROFILES = (
    LanguageProfile("Python", "python", (".py",), "python", "ast", True, True, "ast-heuristic"),
    LanguageProfile("C", "c", (".c",), "gcc", "syntax"),
    LanguageProfile("C/C++ Header", "cpp", (".h",), "gcc", "syntax"),
    LanguageProfile("C++", "cpp", (".cpp", ".cc", ".cxx", ".hpp"), "g++", "syntax"),
    LanguageProfile("Java", "java", (".java",), "javac", "compile"),
    LanguageProfile("JavaScript", "javascript", (".js",), "node", "syntax"),
    LanguageProfile("JavaScript", "javascript", (".jsx",), None),
    LanguageProfile("TypeScript", "typescript", (".ts", ".tsx"), "tsc", "typecheck"),
    LanguageProfile("HTML", "html", (".html",), None),
    LanguageProfile("CSS", "css", (".css",), None),
    LanguageProfile("SQL", "sql", (".sql",), None),
    LanguageProfile("Go", "go", (".go",), "gofmt", "parse"),
    LanguageProfile("Rust", "rust", (".rs",), "rustc", "metadata"),
    LanguageProfile("PHP", "php", (".php",), "php", "syntax"),
    LanguageProfile("Ruby", "ruby", (".rb",), "ruby", "syntax"),
    LanguageProfile("Kotlin", "kotlin", (".kt",), "kotlinc", "compile"),
    LanguageProfile("Swift", "swift", (".swift",), "swiftc", "parse"),
    LanguageProfile("Dart", "dart", (".dart",), "dart", "analyze"),
    LanguageProfile("R", "r", (".r",), "Rscript", "parse"),
    LanguageProfile("Shell", "shell", (".sh",), "bash", "syntax"),
    LanguageProfile("PowerShell", "powershell", (".ps1",), "pwsh", "parse"),
    LanguageProfile("Lua", "lua", (".lua",), "luac", "parse"),
    LanguageProfile('C#', 'csharp', ('.cs',)),
    LanguageProfile('Scala', 'scala', ('.scala',)),
    LanguageProfile('Groovy', 'groovy', ('.groovy', '.gradle')),
    LanguageProfile('Perl', 'perl', ('.pl', '.pm')),
    LanguageProfile('Elixir', 'elixir', ('.ex', '.exs')),
    LanguageProfile('Erlang', 'erlang', ('.erl', '.hrl')),
    LanguageProfile('Clojure', 'clojure', ('.clj', '.cljs', '.cljc')),
    LanguageProfile('Haskell', 'haskell', ('.hs', '.lhs')),
    LanguageProfile('Julia', 'julia', ('.jl',)),
    LanguageProfile('Objective-C', 'objective-c', ('.mm',)),
    LanguageProfile('Assembly', 'assembly', ('.asm', '.s')),
    LanguageProfile('Zig', 'zig', ('.zig',)),
    LanguageProfile('Solidity', 'solidity', ('.sol',)),
    LanguageProfile('OCaml', 'ocaml', ('.ml', '.mli')),
    LanguageProfile('F#', 'fsharp', ('.fs', '.fsi', '.fsx')),
    LanguageProfile('Visual Basic', 'visual-basic', ('.vb',)),
    LanguageProfile('MATLAB', 'matlab', ('.m',)),
    LanguageProfile('Fortran', 'fortran', ('.f', '.for', '.f90', '.f95')),
    LanguageProfile('COBOL', 'cobol', ('.cob', '.cbl')),
    LanguageProfile('V', 'vlang', ('.v',)),
    LanguageProfile('Nim', 'nim', ('.nim',)),
    LanguageProfile('D', 'dlang', ('.d',)),
    LanguageProfile('Crystal', 'crystal', ('.cr',)),
    LanguageProfile('Racket', 'racket', ('.rkt',)),
    LanguageProfile('Lisp', 'lisp', ('.lisp', '.lsp')),
)

LANGUAGE_PROFILES: dict[str, LanguageProfile] = {
    extension: profile
    for profile in _PROFILES
    for extension in profile.extensions
}

SUPPORTED_LANGUAGES: dict[str, str] = {
    extension: profile.name for extension, profile in LANGUAGE_PROFILES.items()
}


def get_language_profile(filename: str) -> LanguageProfile | None:
    """Return the capability profile for a filename extension."""
    from pathlib import Path

    return LANGUAGE_PROFILES.get(Path(filename).suffix.lower())


def get_language_capabilities() -> list[dict[str, str | bool | None]]:
    """Return a stable, UI/API-friendly summary of configured capabilities."""
    return [
        {
            "language": profile.name,
            "language_value": profile.language_value,
            "extensions": ", ".join(profile.extensions),
            "syntax_tool": profile.syntax_tool,
            "syntax_check_kind": profile.syntax_check_kind,
            "python_ast": profile.python_ast,
            "python_lint": profile.python_lint,
            "complexity_kind": profile.complexity_kind,
        }
        for profile in _PROFILES
    ]

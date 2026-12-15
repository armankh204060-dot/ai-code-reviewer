"""Premium Streamlit dashboard for the AI Code Reviewer."""

from __future__ import annotations

import hashlib
import html
import shutil
import sqlite3
from pathlib import Path

import streamlit as st
from streamlit.runtime.uploaded_file_manager import UploadedFile

from src.application import CodeReviewApplication
from src.config import AppConfig, load_config
from src.github_repo import GitHubRepositoryError, download_repository_sources
from src.models import AIReviewResult, CodeIssue, Language, MetricStatus, ReviewReport
from src.reporting import generate_pdf_report
from src.validators import InputValidationError

_DEFAULT_SOURCE = ""
_DEFAULT_FILENAME = "submission.py"

_PAGES = (
    "Dashboard",
    "Code Analyzer",
    "AI Review",
    "Execution Center",
    "Code Quality",
    "Review History",
    "Settings",
)

_PAGE_ICONS = {
    "Dashboard": ":material/dashboard:",
    "Code Analyzer": ":material/code:",
    "AI Review": ":material/auto_awesome:",
    "Execution Center": ":material/terminal:",
    "Code Quality": ":material/monitoring:",
    "Review History": ":material/history:",
    "Settings": ":material/settings:",
}


def main() -> None:
    st.set_page_config(
        page_title="AI Code Reviewer",
        page_icon="🔎",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _apply_theme()

    if "pending_navigation" in st.session_state:
        st.session_state["navigation"] = st.session_state.pop(
            "pending_navigation"
        )

    try:
        config = load_config()
        application = CodeReviewApplication(config)
    except (OSError, sqlite3.Error, ValueError):
        st.error(
            "The application could not load its settings or local review history."
        )
        st.info(
            "Check the environment configuration and APP_DB_PATH, then restart."
        )
        return

    page = _render_sidebar(config)

    if page == "Dashboard":
        _render_dashboard(application)
    elif page == "Code Analyzer":
        _render_analyzer(application, config)
    elif page == "AI Review":
        _render_ai_page()
    elif page == "Execution Center":
        _render_execution_page()
    elif page == "Code Quality":
        _render_quality_page()
    elif page == "Review History":
        _render_history(application)
    else:
        _render_settings(config)

def _render_sidebar(config: AppConfig) -> str:
    page = st.session_state.get("navigation")
    if page not in _PAGES:
        page = "Dashboard"
        st.session_state["navigation"] = page

    with st.sidebar:
        st.markdown(
            '<div class="aicr-brand"><span class="aicr-logo-mark">AI</span>'
            "<span>Code Reviewer</span></div>",
            unsafe_allow_html=True,
        )
        st.caption("DEVELOPER INTELLIGENCE")
        st.divider()

        st.markdown(
            '<div class="aicr-section-label">Workspace</div>',
            unsafe_allow_html=True,
        )

        for destination in _PAGES:
            if st.button(
                destination,
                key=_navigation_key(destination),
                icon=_PAGE_ICONS[destination],
                type="primary" if page == destination else "secondary",
                width="stretch",
            ):
                st.session_state["navigation"] = destination
                st.rerun()

        st.divider()
        st.caption("AI-powered code analysis workspace")

    return page


def _navigation_key(page: str) -> str:
    return f"nav-{page.lower().replace(' ', '-')}"


def _render_dashboard(application: CodeReviewApplication) -> None:
    hero_copy, hero_card = st.columns([1.7, 1])

    with hero_copy:
        st.markdown(
            '<div class="aicr-eyebrow">Your engineering workspace</div>',
            unsafe_allow_html=True,
        )
        st.title("Welcome to your code review workspace")
        st.write(
            "Turn source code into clear, actionable insights. Analyze quality, "
            "review potential risks, and run tests in an isolated sandbox."
        )

    with hero_card:
        st.markdown(
            '<div class="aicr-hero-aside">'
            '<div class="aicr-eyebrow">BUILT FOR CONFIDENT SHIPMENTS</div>'
            "<strong>Analyze&nbsp; · &nbsp;Understand&nbsp; · &nbsp;Improve</strong>"
            "<span>Deterministic checks first. Advisory AI when configured.</span>"
            "</div>",
            unsafe_allow_html=True,
        )

    try:
        metrics = application.dashboard_metrics()
        records = application.history(limit=5)
    except (OSError, sqlite3.Error, ValueError):
        st.error("Saved review statistics are unavailable right now.")
        st.info("Your analysis features remain available from Code Analyzer.")
        return

    st.write("")
    columns = st.columns(4)

    columns[0].metric(
        "▦ Total reviews",
        metrics["total_reviews"],
    )
    columns[1].metric(
        "Bug hypotheses",
        metrics["potential_bugs"],
        help="Count of AI-generated bug hypotheses in saved reports; these are advisory.",
    )
    columns[2].metric(
        "Average quality score",
        f"{metrics['average_score']:.1f} / 100",
    )
    columns[3].metric(
        "Successful runs",
        metrics["successful_executions"],
    )

    st.write("")
    action, note = st.columns([1, 2])

    with action:
        if st.button(
            "Start a new review",
            type="primary",
            width="stretch",
        ):
            st.session_state["pending_navigation"] = "Code Analyzer"
            st.rerun()

    with note:
        st.caption(
            "Static analysis works without Gemini or Docker configuration."
        )

    st.divider()
    st.subheader("Recent review activity")

    if not records:
        _render_empty_state(
            "Your review history starts here",
            "Submit a source file to see real review activity and quality metrics.",
        )
        return

    st.dataframe(
        [
            {
                "File": record.filename,
                "Reviewed": record.created_at.strftime("%b %d, %Y · %H:%M"),
                "Score": (
                    f"{record.earned_points:.1f} / "
                    f"{record.evaluated_max_points:.1f}"
                ),
                "Execution": record.report.execution_result.status.value.title(),
            }
            for record in records
        ],
        hide_index=True,
        width="stretch",
    )

def _render_analyzer(
    application: CodeReviewApplication,
    config: AppConfig,
) -> None:
    st.markdown(
        '<div class="aicr-eyebrow">'
        "STATIC ANALYSIS · OPTIONAL SANDBOX · ADVISORY AI"
        "</div>",
        unsafe_allow_html=True,
    )

    st.title("Code Analyzer")
    st.write(
        "Submit source code for analysis across supported languages. "
        "Uploaded code is never executed on the host."
    )

    _render_github_repository_review(application, config)

    language_col, upload_col = st.columns([1, 1.6])

    with language_col:
        language = st.selectbox(
            "Language",
            options=list(Language),
            format_func=lambda value: value.value.title(),
            disabled=len(Language) == 1,
            help="Python is currently the only language supported by the analysis backend.",
        )

    with upload_col:
        upload = st.file_uploader(
            "Drop a source file here",
            type=[
                "py", "c", "h", "cpp", "cc", "cxx", "hpp",
                "java", "js", "jsx", "ts", "tsx",
                "html", "css", "sql", "go", "rs", "php",
                "rb", "kt", "swift", "dart", "r", "sh",
                "ps1", "lua",
            ],
            max_upload_size=max(
                1,
                (config.max_code_bytes + 1_048_575) // 1_048_576,
            ),
            help=f"Maximum source size: {config.max_code_bytes:,} bytes.",
        )

    _apply_upload(upload, config)

    filename = st.session_state.get(
        "submission_filename",
        _DEFAULT_FILENAME,
    )

    if "uploaded_file_fingerprint" not in st.session_state:
        extensions = {
            "python": "py",
            "c": "c",
            "cpp": "cpp",
            "java": "java",
            "javascript": "js",
            "typescript": "ts",
            "html": "html",
            "css": "css",
            "sql": "sql",
            "go": "go",
            "rust": "rs",
            "php": "php",
            "ruby": "rb",
            "kotlin": "kt",
            "swift": "swift",
            "dart": "dart",
            "r": "r",
            "shell": "sh",
            "powershell": "ps1",
            "lua": "lua",
        }

        filename = (
            f"submission.{extensions.get(language.value, 'txt')}"
        )
        st.session_state["submission_filename"] = filename

    st.divider()
    st.subheader("Source editor")

    with st.container(border=True):
        st.markdown(
            '<div class="aicr-editor-topbar">'
            f"<strong>{html.escape(filename)}</strong>"
            f"<span>{html.escape(language.value.upper())}"
            "&nbsp; · &nbsp;UTF-8</span></div>",
            unsafe_allow_html=True,
        )

        placeholders = {
            Language.PYTHON: (
                "def example():\n"
                "    return 'Hello, world!'\n"
            ),
            Language.C: (
                '#include <stdio.h>\n'
                "int main() {\n"
                '    printf("Hello, world!");\n'
                "    return 0;\n"
                "}\n"
            ),
            Language.CPP: (
                "#include <iostream>\n"
                "using namespace std;\n"
                "int main() {\n"
                '    cout << "Hello, world!";\n'
                "    return 0;\n"
                "}\n"
            ),
            Language.JAVA: (
                "public class Main {\n"
                "    public static void main(String[] args) {\n"
                '        System.out.println("Hello, world!");\n'
                "    }\n"
                "}\n"
            ),
            Language.JAVASCRIPT: (
                "function example() {\n"
                '    console.log("Hello, world!");\n'
                "}\n"
            ),
            Language.TYPESCRIPT: (
                "function example(): void {\n"
                '    console.log("Hello, world!");\n'
                "}\n"
            ),
            Language.HTML: (
                "<!DOCTYPE html>\n"
                "<html>\n"
                "<body>\n"
                "    <h1>Hello, world!</h1>\n"
                "</body>\n"
                "</html>\n"
            ),
            Language.CSS: (
                "body {\n"
                "    font-family: Arial, sans-serif;\n"
                "    margin: 0;\n"
                "}\n"
            ),
            Language.SQL: "SELECT * FROM students;\n",
            Language.GO: (
                'package main\nimport "fmt"\n'
                "func main() {\n"
                '    fmt.Println("Hello, world!")\n'
                "}\n"
            ),
            Language.RUST: (
                "fn main() {\n"
                '    println!("Hello, world!");\n'
                "}\n"
            ),
            Language.PHP: '<?php\necho "Hello, world!";\n',
            Language.RUBY: 'puts "Hello, world!"\n',
            Language.KOTLIN: (
                "fun main() {\n"
                '    println("Hello, world!")\n'
                "}\n"
            ),
            Language.SWIFT: 'print("Hello, world!")\n',
            Language.DART: (
                "void main() {\n"
                '    print("Hello, world!");\n'
                "}\n"
            ),
            Language.R: 'message("Hello, world!")\n',
            Language.SHELL: 'echo "Hello, world!"\n',
            Language.POWERSHELL: 'Write-Output "Hello, world!"\n',
            Language.LUA: 'print("Hello, world!")\n',
        }

        editor_source = st.text_area(
            "Source code",
            height=380,
            key="source_code_input",
            placeholder=placeholders.get(
                language,
                "// Write your code here",
            ),
        )

        source_bytes = len(editor_source.encode("utf-8"))

        st.caption(
            f"{len(editor_source.splitlines())} lines · "
            f"{source_bytes:,} bytes · "
            f"maximum {config.max_code_bytes:,} bytes"
        )

    with st.expander(
        "Optional pytest tests · executed only inside Docker"
    ):
        st.text_area(
            "Test suite",
            height=180,
            key="test_code_input",
            placeholder=(
                "def test_example():\n"
                "    assert example() == 'Hello, world!'\n"
            ),
        )

    with st.expander("Syntax-highlighted preview"):
        if editor_source.strip():
            st.code(editor_source, language=language.value)
        else:
            st.caption("Your source preview will appear here.")

    st.write("")
    st.subheader("Review options")

    execution_col, ai_col = st.columns(2)

    with execution_col:
        with st.container(border=True):
            st.markdown("**Isolated execution**")

            # Keep this as the first checkbox in the UI.
            docker_requested = st.checkbox(
                "Run in the Docker sandbox",
                value=False,
                disabled=not config.docker_enabled,
                help=(
                    "Execution is available only when DOCKER_ENABLED=true. "
                    "The sandbox disables networking, uses a read-only "
                    "filesystem, drops Linux capabilities, and applies "
                    "resource limits. There is no host-execution fallback."
                ),
            )

            st.caption(
                "Network disabled · read-only filesystem · no host fallback"
                if config.docker_enabled
                else (
                    "Disabled by configuration; submitted code "
                    "will not be executed."
                )
            )

    with ai_col:
        with st.container(border=True):
            st.markdown("**Gemini advisory review**")

            st.markdown(
                '<span class="aicr-pill aicr-pill--estimated">'
                + (
                    "Key configured · findings are advisory"
                    if config.has_gemini_api_key
                    else "Not configured · static analysis remains available"
                )
                + "</span>",
                unsafe_allow_html=True,
            )

            st.caption(
                f"Model: {html.escape(config.gemini_model)} · "
                f"request limit: {config.gemini_timeout_seconds}s"
            )

    st.write("")

    if st.button(
        "Analyze code",
        type="primary",
        key="analyze_button",
        width="stretch",
    ):
        try:
            with st.spinner(
                "Running static analysis and preparing your report…"
            ):
                outcome = application.review(
                    st.session_state.get(
                        "source_code_input",
                        _DEFAULT_SOURCE,
                    ),
                    st.session_state.get("test_code_input", ""),
                    filename,
                    run_in_sandbox=docker_requested,
                )
        except InputValidationError as exc:
            st.error(exc.message)
            return

        st.session_state["current_report"] = outcome.report

        if outcome.saved_record is not None:
            st.success("Review complete and saved to local history.")

        if outcome.persistence_error:
            st.warning(outcome.persistence_error)

    report = _current_report()

    if report:
        _render_report(report)

def _render_github_repository_review(
    application: CodeReviewApplication,
    config: AppConfig,
) -> None:
    """Review a bounded set of source files from a GitHub repository."""

    with st.expander(
        "GitHub Repository Analyzer · multi-file review",
        expanded=False,
    ):
        st.caption(
            "Public repository URL ya private repository ke liye "
            "read-only GitHub token. Code download hota hai, execute nahi "
            "hota. Maximum 20 files / 3 MB source."
        )

        repo_url = st.text_input(
            "GitHub repository URL",
            placeholder="https://github.com/owner/repository",
            key="github_repo_url",
        )

        token = st.text_input(
            "GitHub token (private repo only)",
            type="password",
            help=(
                "Fine-grained token mein selected repository ke liye "
                "Contents: Read-only permission do. Token save nahi hota."
            ),
            key="github_repo_token",
        )

        if st.button(
            "Fetch & Analyze Repository",
            type="primary",
            key="github_repo_analyze",
        ):
            if not repo_url.strip():
                st.warning("Pehle GitHub repository URL enter karo.")
                return

            try:
                with st.spinner(
                    "Repository download aur source files filter ho rahi hain…"
                ):
                    source_files, stats = download_repository_sources(
                        repo_url,
                        token,
                    )

                st.info(
                    f"Included: {stats['included']} files · "
                    f"Skipped: {stats['skipped']} · "
                    f"Source size: {stats['bytes']:,} bytes"
                )

                completed = 0
                failures = 0
                progress = st.progress(0.0)

                for index, (filename, source) in enumerate(
                    source_files,
                    start=1,
                ):
                    try:
                        outcome = application.review(
                            source,
                            filename=filename,
                            run_in_sandbox=False,
                        )

                        report = outcome.report
                        score = report.score
                        earned = getattr(score, "earned_points", 0.0)
                        maximum = getattr(
                            score,
                            "evaluated_max_points",
                            0.0,
                        )

                        st.markdown(
                            f"**{filename}** · "
                            f"{report.language.value.title()}"
                        )

                        st.caption(
                            f"Quality score: {earned:.1f}/{maximum:.1f} · "
                            f"History: "
                            f"{'saved' if outcome.saved_record else 'not saved'}"
                        )

                        with st.expander(
                            f"View analysis: {filename}"
                        ):
                            _render_report(report)

                        completed += 1

                    except Exception as exc:
                        failures += 1
                        st.warning(
                            f"{filename}: analysis failed "
                            f"({type(exc).__name__})."
                        )

                    progress.progress(index / len(source_files))

                st.success(
                    f"Repository review finished: {completed} analyzed, "
                    f"{failures} failed. Individual reports are saved "
                    "in Review History when storage succeeds."
                )

            except GitHubRepositoryError as exc:
                st.error(str(exc))

            except Exception as exc:
                st.error(
                    "Repository analysis could not complete "
                    f"({type(exc).__name__})."
                )


def _apply_upload(
    upload: UploadedFile | None,
    config: AppConfig,
) -> None:
    if upload is None:
        st.session_state.setdefault(
            "source_code_input",
            _DEFAULT_SOURCE,
        )
        st.session_state.setdefault(
            "submission_filename",
            _DEFAULT_FILENAME,
        )
        return

    if upload.size > config.max_code_bytes:
        st.error(
            f"Uploaded file exceeds the "
            f"{config.max_code_bytes:,}-byte limit."
        )
        return

    content = upload.getvalue()
    fingerprint = hashlib.sha256(content).hexdigest()

    if st.session_state.get("uploaded_file_fingerprint") == fingerprint:
        return

    try:
        source_code = content.decode("utf-8")
    except UnicodeDecodeError:
        st.error("The uploaded file must be valid UTF-8 source.")
        return

    st.session_state["source_code_input"] = source_code
    st.session_state["submission_filename"] = upload.name
    st.session_state["uploaded_file_fingerprint"] = fingerprint


def _current_report() -> ReviewReport | None:
    report = st.session_state.get("current_report")
    return report if isinstance(report, ReviewReport) else None


def _render_ai_page() -> None:
    st.markdown(
        '<div class="aicr-eyebrow">Gemini · advisory findings</div>',
        unsafe_allow_html=True,
    )

    st.title("AI Review")

    report = _current_report()

    if report is None:
        _empty_report_prompt(
            "Run an analysis to see its AI review."
        )
        return

    _render_ai_review(report.ai_review)


def _render_execution_page() -> None:
    st.markdown(
        '<div class="aicr-eyebrow">Isolated execution</div>',
        unsafe_allow_html=True,
    )

    st.title("Execution Center")

    report = _current_report()

    if report is None:
        _empty_report_prompt(
            "Run an analysis to see Docker execution details."
        )
        return

    _render_execution(report)

def _render_history(application: CodeReviewApplication) -> None:
    st.markdown(
        '<div class="aicr-eyebrow">Local SQLite review archive</div>',
        unsafe_allow_html=True,
    )
    st.title("Review History")

    try:
        records = application.history(limit=1000)
    except (OSError, sqlite3.Error, ValueError):
        st.error("Local review history could not be loaded.")
        return

    if not records:
        _render_empty_state(
            "No reviews saved yet",
            "Your reports stay in local SQLite history after analysis.",
            action_label="Start your first review",
        )
        return

    st.caption("Search and filters apply to the 1,000 most recent saved reviews.")

    search = st.text_input("Search by filename", placeholder="e.g. service.py")
    execution_filter = st.selectbox(
        "Execution result",
        ("Any", "Successful", "Failed", "Not executed"),
    )

    matching = [
        record
        for record in records
        if search.casefold() in record.filename.casefold()
        and _matches_execution_filter(record.report, execution_filter)
    ]

    if not matching:
        _render_empty_state(
            "No matching reviews",
            "Try a broader filename search or a different execution filter.",
        )
        return

    st.dataframe(
        [
            {
                "File": record.filename,
                "Reviewed": record.created_at.strftime("%b %d, %Y · %H:%M"),
                "Score": (
                    f"{record.earned_points:.1f} / "
                    f"{record.evaluated_max_points:.1f}"
                ),
                "Execution": record.report.execution_result.status.value.title(),
            }
            for record in matching
        ],
        hide_index=True,
        width="stretch",
    )

    labels = {
        record.id: (
            f"{record.filename} · {record.created_at:%Y-%m-%d %H:%M} · "
            f"{record.earned_points:.1f} pts"
        )
        for record in matching
    }

    selected_id = st.selectbox(
        "Select a saved review",
        options=list(labels),
        format_func=lambda review_id: labels[review_id],
    )

    selected = next(record for record in matching if record.id == selected_id)
    st.session_state["current_report"] = selected.report
    st.success(f"Loaded review for {selected.filename}.")

    st.download_button(
        "Download PDF report",
        data=generate_pdf_report(selected.report),
        file_name=f"{Path(selected.filename).stem}-review.pdf",
        mime="application/pdf",
        key=f"history-pdf-{selected.id}",
    )

    with st.expander("Show stored source code"):
        st.caption("Source is stored locally with the review and is hidden until expanded.")
        st.code(selected.report.source_code, language="python")

        if selected.report.test_code:
            st.markdown("**Stored tests**")
            st.code(selected.report.test_code, language="python")


def _matches_execution_filter(
    report: ReviewReport,
    selection: str,
) -> bool:
    result = report.execution_result

    if selection == "Successful":
        return result.successful

    if selection == "Failed":
        return result.executed and (
            result.status == MetricStatus.FAILED
            or result.exit_code not in (None, 0)
            or result.tests_failed > 0
            or result.tests_errors > 0
        )

    if selection == "Not executed":
        return not result.executed

    return True


def _render_settings(config: AppConfig) -> None:
    st.markdown(
        '<div class="aicr-eyebrow">Runtime configuration</div>',
        unsafe_allow_html=True,
    )
    st.title("Settings")

    st.write(
        "Configuration values are read from environment variables; "
        "credentials are never shown."
    )

    gemini_col, docker_col = st.columns(2)

    with gemini_col:
        st.subheader("Gemini")
        st.metric(
            "API key",
            "Configured" if config.has_gemini_api_key else "Not configured",
        )
        st.write(f"Model: `{config.gemini_model}`")
        st.write(f"Request timeout: **{config.gemini_timeout_seconds} seconds**")
        st.caption(
            "AI findings and suggested code are advisory and are not executed."
        )

    with docker_col:
        st.subheader("Docker sandbox")
        docker_cli = shutil.which("docker")

        st.metric(
            "Docker CLI",
            "Available" if docker_cli else "Not found",
        )

        st.write(
            "Sandbox execution: **Enabled by configuration**"
            if config.docker_enabled
            else "Sandbox execution: **Disabled (fail-closed)**"
        )
        st.write(f"Image: `{config.docker_image}`")
        st.write(
            f"Execution limit: **{config.sandbox_timeout_seconds} seconds**"
        )
        st.write(
            f"Resource limits: {config.sandbox_memory_limit} memory · "
            f"{config.sandbox_cpu_limit} CPU · "
            f"{config.sandbox_pids_limit} processes"
        )
        st.caption(
            "Docker daemon readiness is checked only when an execution is requested."
        )

    st.divider()
    st.subheader("Application")
    st.write("AI Code Reviewer · local SQLite history · Python static analysis")
    st.caption("Uploaded or pasted source is never executed on the host.")


def _render_report(report: ReviewReport) -> None:
    score = report.score

    st.divider()

    with st.container(border=True):
        st.markdown(
            '<div class="aicr-eyebrow">Review complete</div>',
            unsafe_allow_html=True,
        )
        st.header(f"Latest report · {report.filename}")

        cols = st.columns(3)

        cols[0].metric(
            "Evaluated score",
            f"{score.earned_points:.1f} / {score.evaluated_max_points:.1f}",
        )
        cols[1].metric(
            "Overall maximum",
            f"{score.overall_max_points:.0f}",
        )
        cols[2].metric(
            "Evaluation",
            "Partial" if score.is_partial else "Complete",
        )

        score_ratio = (
            0.0
            if score.evaluated_max_points <= 0
            else min(
                max(
                    score.earned_points / score.evaluated_max_points,
                    0.0,
                ),
                1.0,
            )
        )

        st.progress(
            score_ratio,
            text=f"{score_ratio * 100:.0f}% of the evaluated score",
        )

        st.download_button(
            "Download PDF report",
            data=generate_pdf_report(report),
            file_name=f"{Path(report.filename).stem}-review.pdf",
            mime="application/pdf",
            key=f"download-{report.submission_id or report.created_at.isoformat()}",
        )

    tabs = st.tabs(
        ["Overview", "Complexity estimates", "Execution", "AI review"]
    )

    with tabs[0]:
        _render_score_categories(report)

        col_ast, col_ruff = st.columns(2)

        with col_ast:
            _render_findings(
                (
                    "AST analyzer"
                    if report.language.value == "python"
                    else "Compiler syntax check"
                ),
                report.ast_result.issues,
                report.ast_result.status,
                report.ast_result.syntax_error,
            )

            if report.language.value == "python":
                st.caption(
                    f"Syntax valid: {report.ast_result.syntax_valid}; "
                    f"functions: {len(report.ast_result.functions)}; "
                    f"classes: {len(report.ast_result.classes)}."
                )
            else:
                st.caption(
                    "Compiler syntax check: "
                    f"{'Valid' if report.ast_result.syntax_valid else 'Invalid'}."
                )

        with col_ruff:
            _render_findings(
                "Ruff",
                report.ruff_result.issues,
                report.ruff_result.status,
                report.ruff_result.error_message,
            )

        security = report.security_result

        st.subheader("Security Scan")
        _render_status_pill(security.status)

        high_count = sum(
            finding.severity.value == "error"
            for finding in security.findings
        )

        col_total, col_high = st.columns(2)
        col_total.metric("Total findings", len(security.findings))
        col_high.metric("High severity", high_count)

        if security.error_message:
            st.warning(security.error_message)

        if not security.findings:
            st.success("No matching security patterns detected.")
        else:
            for finding in security.findings:
                location = (
                    f"Line {finding.line}"
                    if finding.line
                    else "Location unavailable"
                )
                st.warning(
                    f"{finding.severity.value.upper()} | "
                    f"{finding.code} | {location} — {finding.message}"
                )

        st.caption(
            "Pattern-based security checks only. This is not a complete "
            "security audit. Findings require manual verification."
        )

    with tabs[1]:
        estimate = report.complexity_estimate

        st.subheader("Heuristic time and space estimates")
        st.caption(estimate.disclaimer)
        st.caption(
            "These AST-based estimates are separate from Radon's metrics; "
            "Radon does not calculate Big-O."
        )

        cols = st.columns(2)
        cols[0].metric(
            "Time complexity (heuristic estimate)",
            estimate.estimated_time,
        )
        cols[1].metric(
            "Space complexity (heuristic estimate)",
            estimate.estimated_space,
        )

        st.write(
            f"Maximum loop depth: {estimate.max_loop_depth} · "
            f"Recursion detected: {estimate.has_recursion}"
        )

        for reason in estimate.reasoning:
            st.write(f"- {reason}")

        st.subheader("Radon maintainability and cyclomatic-complexity metrics")
        st.write(f"Status: **{report.radon_result.status.value}**")
        st.write(
            f"Maintainability index: "
            f"{_display(report.radon_result.maintainability_index)}"
        )
        st.write(
            f"Average cyclomatic complexity: "
            f"{_display(report.radon_result.average_complexity)}"
        )
        st.write(
            f"Maximum cyclomatic complexity: "
            f"{_display(report.radon_result.max_complexity)}"
        )

    with tabs[2]:
        _render_execution(report)

    with tabs[3]:
        _render_ai_review(report.ai_review)


def _render_execution(report: ReviewReport) -> None:
    result = report.execution_result

    st.subheader("Docker sandbox execution")
    _render_status_pill(result.status)

    st.write(
        f"Executed: **{result.executed}** · "
        f"Exit code: {_display(result.exit_code)}"
    )
    st.write(
        f"Tests: {result.tests_run} run, "
        f"{result.tests_passed} passed, "
        f"{result.tests_failed} failed, "
        f"{result.tests_errors} errors, "
        f"{result.tests_skipped} skipped."
    )
    st.write(
        f"Timed out: {result.timed_out} · "
        f"Duration: {_display(result.duration_ms)} ms"
    )

    if result.reason:
        if result.status in {
            MetricStatus.UNAVAILABLE,
            MetricStatus.FAILED,
        }:
            st.error(result.reason)
        else:
            st.info(result.reason)

    for title, diagnostics in (
        ("Docker readiness diagnostics", result.readiness_diagnostics),
        ("Docker cleanup diagnostics", result.cleanup_diagnostics),
    ):
        if diagnostics is None:
            continue

        with st.expander(title):
            st.caption(
                f"Return code: {_display(diagnostics.return_code)} · "
                f"Timed out: {diagnostics.timed_out}"
            )

            if diagnostics.error:
                st.warning(diagnostics.error)

            if diagnostics.stdout:
                st.markdown("**Standard output**")
                st.code(diagnostics.stdout)

            if diagnostics.stderr:
                st.markdown("**Standard error**")
                st.code(diagnostics.stderr)

    if result.stdout:
        with st.expander("Sandbox stdout"):
            st.code(result.stdout)

    if result.stderr:
        with st.expander("Sandbox stderr"):
            st.code(result.stderr)


def _render_score_categories(report: ReviewReport) -> None:
    st.subheader("Score breakdown")

    cols = st.columns(max(1, len(report.score.categories)))

    for column, category in zip(
        cols,
        report.score.categories,
        strict=False,
    ):
        earned = (
            "N/A"
            if category.earned_points is None
            else f"{category.earned_points:.1f}/{category.max_points:.0f}"
        )
        column.metric(
            category.name,
            earned,
            delta=category.status.value,
        )

    for note in report.score.notes:
        st.caption(note)


def _render_findings(
    title: str,
    issues: list[CodeIssue],
    status: MetricStatus,
    error_message: str | None,
) -> None:
    st.subheader(title)
    _render_status_pill(status)

    if error_message:
        st.warning(error_message)

    _render_issue_list(issues)


def _render_issue_list(issues: list[CodeIssue]) -> None:
    if not issues:
        st.write("No findings reported.")
        return

    for issue in issues:
        location_parts = []

        if issue.line is not None:
            location_parts.append(f"line {issue.line}")

        if issue.column is not None:
            location_parts.append(f"column {issue.column}")

        location = ", ".join(location_parts) or "location unavailable"

        st.write(
            f"**{issue.severity.value.upper()} · {issue.code} · "
            f"{location}** — {issue.message}"
        )


def _render_ai_review(review: AIReviewResult) -> None:
    st.subheader("Gemini advisory review")

    error_code = (
        f" · HTTP {review.api_error_code}"
        if review.api_error_code
        else ""
    )
    error_status = (
        f" · {review.api_error_status}"
        if review.api_error_status
        else ""
    )

    _render_status_pill(
        review.status,
        f"{review.status.value}{error_code}{error_status}",
    )

    st.caption(
        f"Model: {_display(review.model_name)} · "
        "AI findings are hypotheses and may be incorrect."
    )

    if review.error_message:
        st.info(review.error_message)

    if review.summary:
        st.write(review.summary)

    if review.code_explanation:
        st.markdown("**Code explanation**")
        st.write(review.code_explanation)

    for title, items in (
        ("Strengths", review.strengths),
        ("Potential bugs (AI hypotheses)", review.potential_bugs),
        ("Code quality issues (AI hypotheses)", review.code_quality_issues),
        ("Improvement opportunities", review.improvements),
        ("Security notes (AI hypotheses)", review.security_notes),
    ):
        if items:
            st.markdown(f"**{title}**")
            for item in items:
                st.write(f"- {item}")

    for suggestion in review.code_suggestions:
        st.markdown(f"**Suggestion: {suggestion.title}**")
        st.write(suggestion.rationale)
        st.code(suggestion.code, language="python")

    if review.code_suggestions:
        st.caption("Suggested code is not executed automatically.")


def _empty_report_prompt(message: str) -> None:
    _render_empty_state(
        "No analysis selected",
        message,
        action_label="Open Code Analyzer",
    )


def _render_status_pill(
    status: MetricStatus,
    label: str | None = None,
) -> None:
    pill_text = label or status.value.replace("_", " ").title()

    st.markdown(
        f'<span class="aicr-pill aicr-pill--{html.escape(status.value)}">'
        f"{html.escape(pill_text)}</span>",
        unsafe_allow_html=True,
    )


def _render_empty_state(
    title: str,
    message: str,
    *,
    action_label: str | None = None,
) -> None:
    st.markdown(
        '<div class="aicr-empty-state"><strong>'
        f"{html.escape(title)}</strong>"
        f"<p>{html.escape(message)}</p></div>",
        unsafe_allow_html=True,
    )

    if action_label and st.button(
        action_label,
        key=f"empty-action-{action_label.lower().replace(' ', '-')}",
        type="secondary",
    ):
        st.session_state["pending_navigation"] = "Code Analyzer"
        st.rerun()


def _display(value: object) -> str:
    return "Not available" if value is None else str(value)


if __name__ == "__main__":
    main()


def _render_quality_page() -> None:
    st.title("Code Quality")
    st.write(
        "Review code quality metrics, maintainability, complexity, "
        "and potential improvement areas."
    )

    report = _current_report()

    if report is None:
        _empty_report_prompt(
            "Run a code review to see quality metrics and analysis."
        )
        return

    _render_score_categories(report)

    st.divider()
    st.subheader("Code quality findings")
    _render_findings(report)

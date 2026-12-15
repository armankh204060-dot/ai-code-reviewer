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
        st.session_state["navigation"] = st.session_state.pop("pending_navigation")

    try:
        config = load_config()
        application = CodeReviewApplication(config)
    except (OSError, sqlite3.Error, ValueError):
        st.error("The application could not load its settings or local review history.")
        st.info("Check the environment configuration and APP_DB_PATH, then restart.")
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


def _apply_theme() -> None:
    st.markdown(
        """
        <style>
        :root {
            color-scheme: dark;
            --aicr-bg: #080d18;
            --aicr-panel: rgba(17, 25, 43, .9);
            --aicr-panel-raised: rgba(24, 34, 57, .92);
            --aicr-border: rgba(143, 164, 205, .16);
            --aicr-border-bright: rgba(143, 164, 205, .26);
            --aicr-text: #edf2ff;
            --aicr-muted: #9aa8bf;
            --aicr-purple: #9d8aff;
            --aicr-blue: #6d8dff;
            --aicr-cyan: #67dbea;
            --aicr-green: #4fd1a1;
            --aicr-amber: #f0bf68;
            --aicr-red: #ff7b8b;
        }
        [data-testid="stAppViewContainer"] {
            background:
                radial-gradient(ellipse at 10% -8%, rgba(104, 78, 201, .19), transparent 35%),
                radial-gradient(ellipse at 92% 3%, rgba(34, 151, 174, .11), transparent 29%),
                var(--aicr-bg);
            color: var(--aicr-text);
        }
        [data-testid="stHeader"] { background: transparent; }
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #10182a 0%, #0a101d 100%);
            border-right: 1px solid var(--aicr-border);
        }
        [data-testid="stSidebar"] * { color: var(--aicr-text); }
        .block-container { max-width: 1480px; padding: 2.15rem 2.5rem 3.25rem; }
        h1, h2, h3 {
            letter-spacing: -.035em;
            color: var(--aicr-text);
        }
        h1 { font-size: clamp(2rem, 3.1vw, 2.65rem) !important; line-height: 1.12; }
        h2 { font-size: clamp(1.35rem, 2vw, 1.7rem) !important; }
        h3 { font-size: 1.08rem !important; }
        p, label, li, [data-testid="stMarkdownContainer"] {
            color: var(--aicr-text);
        }
        [data-testid="stCaptionContainer"], .stCaption {
            color: var(--aicr-muted) !important;
        }
        [data-testid="stMarkdownContainer"] p { line-height: 1.65; }
        [data-testid="stMetric"] {
            position: relative;
            overflow: hidden;
            min-height: 122px;
            background: linear-gradient(145deg, rgba(23, 33, 56, .96), rgba(15, 23, 40, .9));
            border: 1px solid var(--aicr-border);
            border-radius: 17px;
            padding: 1.05rem 1.15rem;
            box-shadow: 0 15px 38px rgba(0, 0, 0, .2);
            backdrop-filter: blur(12px);
            transition: transform .18s ease, border-color .18s ease, box-shadow .18s ease;
        }
        [data-testid="stMetric"]:hover {
            transform: translateY(-2px);
            border-color: var(--aicr-border-bright);
            box-shadow: 0 18px 42px rgba(0, 0, 0, .25);
        }
        [data-testid="stMetricLabel"], [data-testid="stMetricValue"],
        [data-testid="stMetricValue"] * { color: var(--aicr-text) !important; }
        [data-testid="stMetricLabel"] {
            color: var(--aicr-muted) !important;
            font-size: .79rem;
            line-height: 1.35;
            white-space: normal;
        }
        [data-testid="stMetricValue"],
        [data-testid="stMetricValue"] * {
            font-size: clamp(1.35rem, 1.8vw, 1.9rem) !important;
            line-height: 1.2;
        }
        div.stButton > button {
            min-height: 2.55rem;
            border: 1px solid var(--aicr-border-bright);
            border-radius: 11px;
            background: rgba(21, 31, 52, .78);
            color: var(--aicr-text);
            font-weight: 560;
            transition: background .18s ease, border-color .18s ease, transform .18s ease;
        }
        div.stButton > button:hover {
            border-color: rgba(133, 154, 255, .58);
            background: rgba(45, 54, 86, .86);
            color: #fff;
            transform: translateY(-1px);
        }
        div.stButton > button[kind="primary"] {
            border: 0;
            background: linear-gradient(105deg, #755be5, #347bd5);
            color: white;
            font-weight: 680;
            box-shadow: 0 9px 24px rgba(91, 82, 205, .22);
        }
        div.stButton > button[kind="primary"]:hover {
            background: linear-gradient(105deg, #856ff0, #438de7);
        }
        [data-testid="stSidebar"] div.stButton > button[kind="secondary"] {
            justify-content: flex-start;
            min-height: 2.7rem;
            padding: 0 .85rem;
            border: 1px solid transparent;
            background: transparent;
            color: #aab6cb;
            text-align: left;
        }
        [data-testid="stSidebar"] div.stButton > button[kind="secondary"]:hover {
            border-color: var(--aicr-border);
            background: rgba(255, 255, 255, .045);
            color: white;
        }
        [data-testid="stSidebar"] div.stButton > button[kind="primary"] {
            justify-content: flex-start;
            min-height: 2.7rem;
            padding: 0 .85rem;
            border: 1px solid rgba(147, 132, 255, .34);
            background: linear-gradient(105deg, rgba(112, 82, 217, .34), rgba(37, 111, 165, .21));
            color: #f4f2ff;
            text-align: left;
            box-shadow: inset 3px 0 0 #9c8bff, 0 8px 20px rgba(0, 0, 0, .12);
        }
        [data-testid="stTextArea"] textarea, [data-testid="stTextInput"] input {
            background: rgba(8, 14, 26, .95);
            border-color: var(--aicr-border-bright);
            border-radius: 10px;
            color: #e6edff;
        }
        [data-testid="stTextArea"] textarea {
            font-family: "Cascadia Code", "JetBrains Mono", Consolas, monospace;
            font-size: .9rem;
            line-height: 1.62;
            tab-size: 4;
            caret-color: var(--aicr-cyan);
        }
        [data-testid="stTextArea"] textarea:focus,
        [data-testid="stTextInput"] input:focus {
            border-color: rgba(113, 142, 255, .75);
            box-shadow: 0 0 0 1px rgba(113, 142, 255, .25);
        }
        [data-testid="stDataFrame"], [data-testid="stExpander"] {
            border-color: var(--aicr-border);
            border-radius: 12px;
        }
        [data-testid="stVerticalBlockBorderWrapper"] {
            border-color: var(--aicr-border);
            border-radius: 15px;
            background: linear-gradient(145deg, rgba(20, 30, 50, .78), rgba(13, 21, 37, .82));
            box-shadow: 0 12px 30px rgba(0, 0, 0, .13);
        }
        [data-testid="stExpander"] {
            background: rgba(18, 27, 46, .72);
        }
        [data-testid="stExpander"] summary:hover { color: var(--aicr-cyan); }
        [data-testid="stFileUploaderDropzone"] {
            border: 1px dashed rgba(125, 150, 203, .42);
            border-radius: 14px;
            background: rgba(13, 21, 37, .62);
            transition: border-color .18s ease, background .18s ease;
        }
        [data-testid="stFileUploaderDropzone"]:hover {
            border-color: rgba(103, 219, 234, .62);
            background: rgba(23, 36, 58, .78);
        }
        [data-testid="stTabs"] button[aria-selected="true"] {
            color: #b7adff !important;
            border-bottom-color: #9682ff !important;
        }
        [data-testid="stAlert"] { border-radius: 12px; }
        [data-testid="stProgress"] > div > div {
            background: linear-gradient(90deg, var(--aicr-purple), var(--aicr-cyan));
        }
        .aicr-brand {
            display: flex;
            align-items: center;
            gap: .65rem;
            font-size: 1.02rem;
            font-weight: 760;
            letter-spacing: -.02em;
            color: #f4f6ff;
            padding: .35rem 0 .15rem;
        }
        .aicr-logo-mark {
            display: inline-flex;
            width: 2rem;
            height: 2rem;
            align-items: center;
            justify-content: center;
            border: 1px solid rgba(184, 170, 255, .42);
            border-radius: 10px;
            background: linear-gradient(145deg, rgba(134, 105, 242, .38), rgba(49, 165, 201, .22));
            color: #e9e3ff;
            box-shadow: 0 5px 16px rgba(89, 72, 179, .22);
        }
        .aicr-eyebrow {
            color: #8edbe8;
            font-size: .72rem;
            font-weight: 700;
            letter-spacing: .16em;
            text-transform: uppercase;
            margin-bottom: .45rem;
        }
        .aicr-hero-aside {
            min-height: 150px;
            height: 100%;
            display: flex;
            flex-direction: column;
            justify-content: center;
            padding: 1.2rem 1.35rem;
            border: 1px solid rgba(145, 159, 220, .2);
            border-radius: 18px;
            background:
                radial-gradient(circle at 82% 18%, rgba(103, 219, 234, .15), transparent 36%),
                linear-gradient(145deg, rgba(33, 41, 70, .83), rgba(16, 25, 43, .91));
            box-shadow: 0 18px 40px rgba(0, 0, 0, .18);
        }
        .aicr-hero-aside strong { font-size: .95rem; }
        .aicr-hero-aside span { color: var(--aicr-muted); font-size: .83rem; }
        .aicr-status-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: .6rem;
            padding: .45rem .1rem;
            color: #b7c2d7;
            font-size: .78rem;
        }
        .aicr-status-label { display: flex; align-items: center; gap: .5rem; }
        .aicr-status-dot {
            width: .48rem;
            height: .48rem;
            border-radius: 50%;
            background: var(--aicr-green);
            box-shadow: 0 0 10px rgba(79, 209, 161, .4);
        }
        .aicr-status-dot--off {
            background: #748198;
            box-shadow: none;
        }
        .aicr-status-value { color: var(--aicr-muted); }
        .aicr-sidebar-footer {
            margin-top: 1rem;
            padding-top: .9rem;
            border-top: 1px solid var(--aicr-border);
            color: #77859d;
            font-size: .72rem;
        }
        .aicr-sidebar-footer span { float: right; color: #a8b2c5; }
        .aicr-editor-topbar {
            display: flex;
            justify-content: space-between;
            gap: .75rem;
            margin-bottom: .8rem;
            color: #a8b6ce;
            font-family: "Cascadia Code", Consolas, monospace;
            font-size: .75rem;
        }
        .aicr-editor-topbar strong { color: #dce5f7; font-weight: 600; }
        .aicr-pill {
            display: inline-flex;
            align-items: center;
            gap: .4rem;
            padding: .28rem .65rem;
            border: 1px solid var(--aicr-border-bright);
            border-radius: 999px;
            background: rgba(21, 31, 52, .75);
            color: #d9e3f7;
            font-size: .75rem;
            font-weight: 650;
        }
        .aicr-pill--verified { border-color: rgba(79, 209, 161, .35); color: #8ee4c3; }
        .aicr-pill--estimated { border-color: rgba(157, 138, 255, .38); color: #c1b5ff; }
        .aicr-pill--unavailable, .aicr-pill--disabled { color: #b7c1d3; }
        .aicr-pill--failed { border-color: rgba(255, 123, 139, .38); color: #ff9aa7; }
        .aicr-empty-state {
            padding: 1.4rem 1.5rem;
            border: 1px dashed rgba(143, 164, 205, .27);
            border-radius: 16px;
            background: rgba(15, 23, 39, .55);
        }
        .aicr-empty-state strong { color: #e7edfc; }
        .aicr-empty-state p { margin: .35rem 0 0; color: var(--aicr-muted); }
        .aicr-section-label {
            color: #b4bfd4;
            font-size: .75rem;
            font-weight: 700;
            letter-spacing: .09em;
            text-transform: uppercase;
            margin-bottom: .65rem;
        }
        @media (max-width: 760px) {
            .block-container { padding: 1.2rem 1rem 2.2rem; }
            .aicr-hero-aside { min-height: 110px; margin-top: .8rem; }
            [data-testid="stMetric"] { min-height: 105px; padding: .8rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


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
        st.markdown('<div class="aicr-section-label">Workspace</div>', unsafe_allow_html=True)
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
        gemini_value = "Key configured" if config.has_gemini_api_key else "Not configured"
        gemini_dot = "" if config.has_gemini_api_key else " aicr-status-dot--off"
        st.markdown(
            '<div class="aicr-status-row"><span class="aicr-status-label">'
            f'<span class="aicr-status-dot{gemini_dot}"></span>Gemini AI</span>'
            f'<span class="aicr-status-value">{html.escape(gemini_value)}</span></div>',
            unsafe_allow_html=True,
        )
        docker_value = "Enabled" if config.docker_enabled else "Off · fail-closed"
        docker_dot = "" if config.docker_enabled else " aicr-status-dot--off"
        st.markdown(
            '<div class="aicr-status-row"><span class="aicr-status-label">'
            f'<span class="aicr-status-dot{docker_dot}"></span>Docker sandbox</span>'
            f'<span class="aicr-status-value">{html.escape(docker_value)}</span></div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="aicr-sidebar-footer">AI Code Reviewer<span>v0.1.0</span></div>',
            unsafe_allow_html=True,
        )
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
            "Turn source code into clear, actionable insights. Analyze quality, review "
            "potential risks, and run tests in an isolated sandbox."
        )
    with hero_card:
        st.markdown(
            '<div class="aicr-hero-aside"><div class="aicr-eyebrow">'
            "BUILT FOR CONFIDENT SHIPMENTS</div>"
            "<strong>Analyze&nbsp; · &nbsp;Understand&nbsp; · &nbsp;Improve</strong>"
            "<span>Deterministic checks first. Advisory AI when configured.</span></div>",
            unsafe_allow_html=True,
        )
    try:
        metrics = application.dashboard_metrics()
        records = application.history(limit=5)
    except (OSError, sqlite3.Error, ValueError):
        st.error("Saved review statistics are unavailable right now.")
        st.info("Your analysis features remain available from Code Analyzer.")
        return

    columns = st.columns(4)
    columns[0].metric("▦ Total reviews", metrics["total_reviews"])
    columns[1].metric(
        "⚠ Bug hypotheses",
        metrics["potential_bugs"],
        help="Count of AI-generated bug hypotheses in saved reports; these are advisory.",
    )
    columns[2].metric(
        "◉ Avg. quality score",
        f"{metrics['average_score']:.1f} / 100",
    )
    columns[3].metric("✓ Successful runs", metrics["successful_executions"])

    action, note = st.columns([1, 2])
    with action:
        if st.button("Start a new review", type="primary", width="stretch"):
            st.session_state["pending_navigation"] = "Code Analyzer"
            st.rerun()
    with note:
        st.caption("Static analysis works without Gemini or Docker configuration.")

    st.subheader("Recent review activity")
    if not records:
        _render_empty_state(
            "Your review history starts here",
            "Submit a Python file to see real review activity and quality metrics.",
        )
        return
    st.dataframe(
        [
            {
                "File": record.filename,
                "Reviewed": record.created_at.strftime("%b %d, %Y · %H:%M"),
                "Score": f"{record.earned_points:.1f} / {record.evaluated_max_points:.1f}",
                "Execution": record.report.execution_result.status.value.title(),
            }
            for record in records
        ],
        hide_index=True,
        width="stretch",
    )


def _render_analyzer(application: CodeReviewApplication, config: AppConfig) -> None:
    st.markdown(
        '<div class="aicr-eyebrow">Static analysis · optional sandbox · advisory AI</div>',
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
            "Drop a Python file here",
            type=[
            "py", "c", "h", "cpp", "cc", "cxx", "hpp",
            "java", "js", "jsx", "ts", "tsx",
            "html", "css", "sql", "go", "rs", "php",
            "rb", "kt", "swift", "dart", "r", "sh",
            "ps1", "lua",
        ],
            max_upload_size=max(1, (config.max_code_bytes + 1_048_575) // 1_048_576),
            help=f"Maximum source size: {config.max_code_bytes:,} bytes.",
        )
    _apply_upload(upload, config)

    filename = st.session_state.get("submission_filename", _DEFAULT_FILENAME)
    if "uploaded_file_fingerprint" not in st.session_state:
        extensions = {
            "python": "py", "c": "c", "cpp": "cpp", "java": "java",
            "javascript": "js", "typescript": "ts", "html": "html",
            "css": "css", "sql": "sql", "go": "go", "rust": "rs",
            "php": "php", "ruby": "rb", "kotlin": "kt", "swift": "swift",
            "dart": "dart", "r": "r", "shell": "sh",
            "powershell": "ps1", "lua": "lua",
        }
        filename = f"submission.{extensions.get(language.value, 'txt')}"
        st.session_state["submission_filename"] = filename
    st.markdown("#### Source editor")
    with st.container(border=True):
        st.markdown(
            '<div class="aicr-editor-topbar"><strong>'
            f"{html.escape(filename)}</strong><span>{html.escape(language.value.upper())}&nbsp; · &nbsp;UTF-8</span></div>",  # noqa: E501
            unsafe_allow_html=True,
        )
        placeholders = {
            Language.PYTHON: "def example():\n    return 'Hello, world!'\n",
            Language.C: '#include <stdio.h>\nint main() {\n    printf("Hello, world!");\n    return 0;\n}\n',  # noqa: E501
            Language.CPP: '#include <iostream>\nusing namespace std;\nint main() {\n    cout << "Hello, world!";\n    return 0;\n}\n',  # noqa: E501
            Language.JAVA: 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello, world!");\n    }\n}\n',  # noqa: E501
            Language.JAVASCRIPT: 'function example() {\n    console.log("Hello, world!");\n}\n',
            Language.TYPESCRIPT: 'function example(): void {\n    console.log("Hello, world!");\n}\n',  # noqa: E501
            Language.HTML: '<!DOCTYPE html>\n<html>\n<body>\n    <h1>Hello, world!</h1>\n</body>\n</html>\n',  # noqa: E501
            Language.CSS: 'body {\n    font-family: Arial, sans-serif;\n    margin: 0;\n}\n',
            Language.SQL: 'SELECT * FROM students;\n',
            Language.GO: 'package main\nimport "fmt"\nfunc main() {\n    fmt.Println("Hello, world!")\n}\n',  # noqa: E501
            Language.RUST: 'fn main() {\n    println!("Hello, world!");\n}\n',
            Language.PHP: '<?php\necho "Hello, world!";\n',
            Language.RUBY: 'puts "Hello, world!"\n',
            Language.KOTLIN: 'fun main() {\n    println("Hello, world!")\n}\n',
            Language.SWIFT: 'print("Hello, world!")\n',
            Language.DART: 'void main() {\n    print("Hello, world!");\n}\n',
            Language.R: 'message("Hello, world!")\n',
            Language.SHELL: 'echo "Hello, world!"\n',
            Language.POWERSHELL: 'Write-Output "Hello, world!"\n',
            Language.LUA: 'print("Hello, world!")\n',
        }
        editor_source = st.text_area(
            "Source code",
            height=330,
            key="source_code_input",
            placeholder=placeholders.get(language, "// Write your code here"),
        )
        source_bytes = len(editor_source.encode("utf-8"))
        st.caption(
            f"{len(editor_source.splitlines())} lines · {source_bytes:,} bytes · "
            f"maximum {config.max_code_bytes:,} bytes"
        )
    with st.expander("Optional pytest tests · executed only inside Docker"):
        st.text_area(
            "Test suite",
            height=180,
            key="test_code_input",
            placeholder="def test_example():\n    assert example() == 'Hello, world!'\n",
        )
    with st.expander("Syntax-highlighted preview"):
        if editor_source.strip():
            st.code(editor_source, language=language.value)
        else:
            st.caption("Your source preview will appear here.")

    execution_col, ai_col = st.columns(2)
    with execution_col:
        with st.container(border=True):
            st.markdown("**Isolated execution**")
            docker_requested = st.checkbox(
                "Run in the Docker sandbox",
                value=False,
                disabled=not config.docker_enabled,
                help=(
                    "Execution is available only when DOCKER_ENABLED=true. The sandbox disables "
                    "networking, uses a read-only filesystem, drops Linux capabilities, and "
                    "applies resource limits. There is no host-execution fallback."
                ),
            )
            st.caption(
                "Network disabled · read-only filesystem · no host fallback"
                if config.docker_enabled
                else "Disabled by configuration; submitted code will not be executed."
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
    if st.button("Analyze code", type="primary", key="analyze_button"):
        try:
            with st.spinner("Running static analysis and preparing your report…"):
                outcome = application.review(
                    st.session_state.get("source_code_input", _DEFAULT_SOURCE),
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
    application: CodeReviewApplication, config: AppConfig
) -> None:
    """Review a bounded set of source files from a public/private GitHub repository."""
    with st.expander("GitHub Repository Analyzer · multi-file review", expanded=False):
        st.caption(
            "Public repository URL ya private repository ke liye read-only GitHub token. "
            "Code download hota hai, execute nahi hota. Maximum 20 files / 3 MB source."
        )
        repo_url = st.text_input(
            "GitHub repository URL", placeholder="https://github.com/owner/repository",
            key="github_repo_url",
        )
        token = st.text_input(
            "GitHub token (private repo only)", type="password",
            help=(
                "Fine-grained token mein selected repository ke liye "
                "Contents: Read-only permission do. Token save nahi hota."
            ),
            key="github_repo_token",
        )
        if st.button("Fetch & Analyze Repository", type="primary", key="github_repo_analyze"):
            if not repo_url.strip():
                st.warning("Pehle GitHub repository URL enter karo.")
                return
            try:
                with st.spinner("Repository download aur source files filter ho rahi hain…"):
                    source_files, stats = download_repository_sources(repo_url, token)
                st.info(
                    f"Included: {stats['included']} files · Skipped: {stats['skipped']} · "
                    f"Source size: {stats['bytes']:,} bytes"
                )
                completed = 0
                failures = 0
                progress = st.progress(0.0)
                for index, (filename, source) in enumerate(source_files, start=1):
                    try:
                        outcome = application.review(
                            source, filename=filename, run_in_sandbox=False
                        )
                        report = outcome.report
                        score = report.score
                        earned = getattr(score, "earned_points", 0.0)
                        maximum = getattr(score, "evaluated_max_points", 0.0)
                        st.markdown(f"**{filename}** · {report.language.value.title()}")
                        st.caption(
                            f"Quality score: {earned:.1f}/{maximum:.1f} · "
                            f"History: {'saved' if outcome.saved_record else 'not saved'}"
                        )
                        with st.expander(f"View analysis: {filename}"):
                            _render_report(report)
                        completed += 1
                    except Exception as exc:  # isolate one bad file from the repository batch
                        failures += 1
                        st.warning(f"{filename}: analysis failed ({type(exc).__name__}).")
                    progress.progress(index / len(source_files))
                st.success(
                    f"Repository review finished: {completed} analyzed, {failures} failed. "
                    "Individual reports are saved in Review History when storage succeeds."
                )
            except GitHubRepositoryError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Repository analysis could not complete ({type(exc).__name__}).")


def _apply_upload(upload: UploadedFile | None, config: AppConfig) -> None:
    if upload is None:
        st.session_state.setdefault("source_code_input", _DEFAULT_SOURCE)
        st.session_state.setdefault("submission_filename", _DEFAULT_FILENAME)
        return
    if upload.size > config.max_code_bytes:
        st.error(f"Uploaded file exceeds the {config.max_code_bytes:,}-byte limit.")
        return
    content = upload.getvalue()
    fingerprint = hashlib.sha256(content).hexdigest()
    if st.session_state.get("uploaded_file_fingerprint") == fingerprint:
        return
    try:
        source_code = content.decode("utf-8")
    except UnicodeDecodeError:
        st.error("The uploaded file must be valid UTF-8 Python source.")
        return
    st.session_state["source_code_input"] = source_code
    st.session_state["submission_filename"] = upload.name
    st.session_state["uploaded_file_fingerprint"] = fingerprint


def _current_report() -> ReviewReport | None:
    report = st.session_state.get("current_report")
    return report if isinstance(report, ReviewReport) else None


def _render_ai_page() -> None:
    st.markdown(
        '<div class="aicr-eyebrow">Gemini · advisory findings</div>', unsafe_allow_html=True
    )
    st.title("AI Review")
    report = _current_report()
    if report is None:
        _empty_report_prompt("Run an analysis to see its AI review.")
        return
    _render_ai_review(report.ai_review)


def _render_execution_page() -> None:
    st.markdown('<div class="aicr-eyebrow">Isolated execution</div>', unsafe_allow_html=True)
    st.title("Execution Center")
    report = _current_report()
    if report is None:
        _empty_report_prompt("Run an analysis to see Docker execution details.")
        return
    _render_execution(report)


def _render_quality_page() -> None:
    st.markdown(
        '<div class="aicr-eyebrow">Verified metrics and transparent scoring</div>',
        unsafe_allow_html=True,
    )
    st.title("Code Quality")
    report = _current_report()
    if report is None:
        _empty_report_prompt("Run an analysis to see quality scores and metrics.")
        return

    score = report.score
    left, right = st.columns([1, 2])
    with left:
        st.metric(
            "Evaluated score",
            f"{score.earned_points:.1f} / {score.evaluated_max_points:.1f}",
        )
        st.caption(
            f"Overall maximum: {score.overall_max_points:.0f} · "
            f"{'Partial' if score.is_partial else 'Complete'} evaluation"
        )
    with right:
        st.subheader("Scoring categories")
        st.dataframe(
            [
                {
                    "Category": category.name,
                    "Status": category.status.value.title(),
                    "Earned": "N/A"
                    if category.earned_points is None
                    else f"{category.earned_points:.1f}",
                    "Maximum": f"{category.max_points:.0f}",
                    "Details": category.details,
                }
                for category in score.categories
            ],
            hide_index=True,
            width="stretch",
        )
    for note in score.notes:
        st.caption(note)
    st.divider()
    ast_col, radon_col, test_col = st.columns(3)
    if report.ast_result.status.value == "verified":
        syntax_label = "Valid" if report.ast_result.syntax_valid else "Invalid"
    else:
        syntax_label = "Unavailable"
    ast_col.metric("Syntax", syntax_label)
    ast_col.metric(
        "Static findings", len(report.ast_result.issues) + len(report.ruff_result.issues)
    )
    radon_col.metric("Maintainability index", _display(report.radon_result.maintainability_index))
    radon_col.metric(
        "Average cyclomatic complexity",
        _display(report.radon_result.average_complexity),
    )
    test_col.metric("Tests run", report.execution_result.tests_run)
    test_col.metric("Tests passed", report.execution_result.tests_passed)
    if report.language.value == "python":
        st.caption(
            "Time and space estimates are AST-based heuristics, may not be accurate for every "
            "Python program, and are not scored. Radon does not calculate Big-O. Test points are "
            "available only when execution is verified inside Docker."
        )
    else:
        st.caption(
            "Complexity and maintainability analysis are currently unavailable for this language. "
            "Test points require verified execution inside Docker."
        )
    with st.expander("Detailed static-analysis findings"):
        _render_findings(
            ("AST analyzer" if report.language.value == "python" else "Compiler syntax check"),
            report.ast_result.issues,
            report.ast_result.status,
            report.ast_result.syntax_error,
        )
        _render_findings(
            "Ruff",
            report.ruff_result.issues,
            report.ruff_result.status,
            report.ruff_result.error_message,
        )


def _render_history(application: CodeReviewApplication) -> None:
    st.markdown(
        '<div class="aicr-eyebrow">Local SQLite review archive</div>', unsafe_allow_html=True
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
                "Score": f"{record.earned_points:.1f} / {record.evaluated_max_points:.1f}",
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


def _matches_execution_filter(report: ReviewReport, selection: str) -> bool:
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
    st.markdown('<div class="aicr-eyebrow">Runtime configuration</div>', unsafe_allow_html=True)
    st.title("Settings")
    st.write(
        "Configuration values are read from environment variables; credentials are never shown."
    )
    gemini_col, docker_col = st.columns(2)
    with gemini_col:
        st.subheader("Gemini")
        st.metric("API key", "Configured" if config.has_gemini_api_key else "Not configured")
        st.write(f"Model: `{config.gemini_model}`")
        st.write(f"Request timeout: **{config.gemini_timeout_seconds} seconds**")
        st.caption("AI findings and suggested code are advisory and are not executed.")
    with docker_col:
        st.subheader("Docker sandbox")
        docker_cli = shutil.which("docker")
        st.metric("Docker CLI", "Available" if docker_cli else "Not found")
        st.write(
            "Sandbox execution: **Enabled by configuration**"
            if config.docker_enabled
            else "Sandbox execution: **Disabled (fail-closed)**"
        )
        st.write(f"Image: `{config.docker_image}`")
        st.write(f"Execution limit: **{config.sandbox_timeout_seconds} seconds**")
        st.write(
            f"Resource limits: {config.sandbox_memory_limit} memory · "
            f"{config.sandbox_cpu_limit} CPU · {config.sandbox_pids_limit} processes"
        )
        st.caption("Docker daemon readiness is checked only when an execution is requested.")
    st.divider()
    st.subheader("Application")
    st.write("AI Code Reviewer · local SQLite history · Python static analysis")
    st.caption("Uploaded or pasted source is never executed on the host.")


def _render_report(report: ReviewReport) -> None:
    score = report.score
    st.divider()
    with st.container(border=True):
        st.markdown('<div class="aicr-eyebrow">Review complete</div>', unsafe_allow_html=True)
        st.header(f"Latest report · {report.filename}")
        cols = st.columns(3)
        cols[0].metric(
            "Evaluated score",
            f"{score.earned_points:.1f} / {score.evaluated_max_points:.1f}",
        )
        cols[1].metric("Overall maximum", f"{score.overall_max_points:.0f}")
        cols[2].metric("Evaluation", "Partial" if score.is_partial else "Complete")
        score_ratio = (
            0.0
            if score.evaluated_max_points <= 0
            else min(max(score.earned_points / score.evaluated_max_points, 0.0), 1.0)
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
    tabs = st.tabs(["Overview", "Complexity estimates", "Execution", "AI review"])
    with tabs[0]:
        _render_score_categories(report)
        col_ast, col_ruff = st.columns(2)
        with col_ast:
            _render_findings(
                ("AST analyzer" if report.language.value == "python" else "Compiler syntax check"),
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
                    f"Compiler syntax check: "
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
                location = f"Line {finding.line}" if finding.line else "Location unavailable"
                st.warning(
                    f"{finding.severity.value.upper()} | "
                    f"{finding.code} | {location} ? {finding.message}"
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
        cols[0].metric("Time complexity (heuristic estimate)", estimate.estimated_time)
        cols[1].metric("Space complexity (heuristic estimate)", estimate.estimated_space)
        st.write(
            f"Maximum loop depth: {estimate.max_loop_depth} · "
            f"Recursion detected: {estimate.has_recursion}"
        )
        for reason in estimate.reasoning:
            st.write(f"- {reason}")
        st.subheader("Radon maintainability and cyclomatic-complexity metrics")
        st.write(f"Status: **{report.radon_result.status.value}**")
        st.write(f"Maintainability index: {_display(report.radon_result.maintainability_index)}")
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
    st.write(f"Executed: **{result.executed}** · Exit code: {_display(result.exit_code)}")
    st.write(
        f"Tests: {result.tests_run} run, {result.tests_passed} passed, "
        f"{result.tests_failed} failed, {result.tests_errors} errors, "
        f"{result.tests_skipped} skipped."
    )
    st.write(f"Timed out: {result.timed_out} · Duration: {_display(result.duration_ms)} ms")
    if result.reason:
        if result.status in {MetricStatus.UNAVAILABLE, MetricStatus.FAILED}:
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
    for column, category in zip(cols, report.score.categories, strict=False):
        earned = (
            "N/A"
            if category.earned_points is None
            else f"{category.earned_points:.1f}/{category.max_points:.0f}"
        )
        column.metric(category.name, earned, delta=category.status.value)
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
            f"**{issue.severity.value.upper()} · {issue.code} · {location}** — {issue.message}"
        )


def _render_ai_review(review: AIReviewResult) -> None:
    st.subheader("Gemini advisory review")
    error_code = f" · HTTP {review.api_error_code}" if review.api_error_code else ""
    error_status = f" · {review.api_error_status}" if review.api_error_status else ""
    _render_status_pill(review.status, f"{review.status.value}{error_code}{error_status}")
    st.caption(
        f"Model: {_display(review.model_name)} · AI findings are hypotheses and may be incorrect."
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


def _render_status_pill(status: MetricStatus, label: str | None = None) -> None:
    text = label or status.value.replace("_", " ").title()
    st.markdown(
        f'<span class="aicr-pill aicr-pill--{html.escape(status.value)}">'
        f"{html.escape(text)}</span>",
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
        f"{html.escape(title)}</strong><p>{html.escape(message)}</p></div>",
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

"""Premium Streamlit dashboard for the AI Code Reviewer."""

from __future__ import annotations

import hashlib
import html
import os
import shutil
import sqlite3
from pathlib import Path

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError
from streamlit.runtime.uploaded_file_manager import UploadedFile

from src.accounts import AccountService
from src.application import CodeReviewApplication
from src.config import AppConfig, load_config
from src.github_repo import (
    GitHubRepositoryError,
    download_pull_request_sources,
    download_repository_sources,
)
from src.models import AIReviewResult, CodeIssue, Language, MetricStatus, ReviewReport
from src.reporting import generate_pdf_report
from src.repository_analyzer import analyze_repository
from src.validators import InputValidationError

_DEFAULT_SOURCE = ""
_DEFAULT_FILENAME = "submission.py"
_PAGES = (
    "Dashboard",
    "Code Analyzer",
    "Code Comparison",
    "AI Review",
    "Execution Center",
    "Code Quality",
    "Review History",
    "Settings",
)
_PAGE_ICONS = {
    "Dashboard": ":material/dashboard:",
    "Code Analyzer": ":material/code:",
    "Code Comparison": ":material/difference:",
    "AI Review": ":material/auto_awesome:",
    "Execution Center": ":material/terminal:",
    "Code Quality": ":material/monitoring:",
    "Review History": ":material/history:",
    "Settings": ":material/settings:",
}





def _apply_premium_overrides(dark: bool = False) -> None:
    """Apply a consistent premium light/dark theme across the application."""
    if dark:
        bg = "#0b1120"
        surface = "#111c2e"
        soft = "#17243a"
        text = "#e8eef8"
        muted = "#9aa9bd"
        border = "#293950"
        accent = "#38bdf8"
        shadow = "0 12px 30px rgba(0,0,0,.22)"
        header = "rgba(11,17,32,.94)"
        sidebar = "linear-gradient(180deg,#101a2b 0%,#0c1525 100%)"
        dark_css = """
        [data-testid="stAppViewContainer"] {
            background:
                radial-gradient(ellipse at 5% 0%,rgba(56,189,248,.07),transparent 34%),
                radial-gradient(ellipse at 95% 0%,rgba(139,92,246,.06),transparent 30%),
                var(--aicr-bg) !important;
        }
        [data-testid="stSidebar"] * { color:var(--aicr-text) !important; }
        [data-testid="stMarkdownContainer"],
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li,
        label, h1, h2, h3, h4, p, span {
            color:var(--aicr-text);
        }
        [data-testid="stCaptionContainer"],
        [data-testid="stCaptionContainer"] * {
            color:var(--aicr-muted) !important;
        }
        [data-testid="stVerticalBlockBorderWrapper"],
        [data-testid="stMetric"],
        [data-testid="stExpander"],
        [data-testid="stDataFrame"],
        [data-testid="stTable"] {
            background:var(--aicr-surface) !important;
            border-color:var(--aicr-border) !important;
            color:var(--aicr-text) !important;
        }
        [data-testid="stMetricLabel"],
        [data-testid="stMetricValue"],
        [data-testid="stMetricValue"] * {
            color:var(--aicr-text) !important;
        }
        [data-testid="stTextArea"] textarea,
        [data-testid="stTextInput"] input,
        [data-testid="stNumberInput"] input,
        [data-testid="stDateInput"] input,
        [data-baseweb="select"] > div,
        [data-baseweb="input"] > div {
            background:#0c1728 !important;
            color:var(--aicr-text) !important;
            border-color:var(--aicr-border) !important;
        }
        [data-testid="stTextArea"] textarea::placeholder,
        [data-testid="stTextInput"] input::placeholder {
            color:#8191a8 !important;
        }
        [data-testid="stFileUploaderDropzone"] {
            background:var(--aicr-soft) !important;
            border-color:#3a5874 !important;
        }
        [data-testid="stFileUploaderDropzone"] * {
            color:var(--aicr-text) !important;
        }
        [data-testid="stTabs"] button {
            color:var(--aicr-muted) !important;
        }
        [data-testid="stTabs"] button[aria-selected="true"] {
            color:var(--aicr-accent) !important;
            border-color:var(--aicr-accent) !important;
        }
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] summary * {
            color:var(--aicr-text) !important;
        }
        [data-testid="stAlert"] {
            background:var(--aicr-soft) !important;
            color:var(--aicr-text) !important;
        }
        [data-testid="stHeader"] {
            background:var(--aicr-bg) !important;
        }
        [data-testid="stToolbar"] { background:transparent; }
        [data-testid="stDataFrame"] *,
        [data-testid="stTable"] * {
            color:var(--aicr-text);
        }
        div.stButton > button,
        div.stDownloadButton > button,
        [data-testid="stFormSubmitButton"] button {
            background:var(--aicr-soft) !important;
            color:var(--aicr-text) !important;
            border-color:var(--aicr-border) !important;
        }
        div.stButton > button[kind="primary"],
        div.stDownloadButton > button[kind="primary"] {
            background:linear-gradient(110deg,#0284c7,#2563eb) !important;
            color:#fff !important;
            border-color:#0284c7 !important;
        }
        [data-testid="stSidebar"] div.stButton > button[kind="primary"] {
            background:linear-gradient(100deg,#12334a,#1c2d4a) !important;
            color:#7dd3fc !important;
            border-color:#24516b !important;
        }
        [data-testid="stSidebar"] div.stButton > button:hover {
            background:var(--aicr-soft) !important;
            border-color:var(--aicr-border) !important;
        }
        hr { border-color:var(--aicr-border) !important; }
        """
    else:
        bg = "#f5f8f7"
        surface = "#ffffff"
        soft = "#f8fbfa"
        text = "#172b25"
        muted = "#71827b"
        border = "#e5ece9"
        accent = "#078b68"
        shadow = "0 10px 30px rgba(24,55,43,.055)"
        header = "rgba(245,248,247,.88)"
        sidebar = "linear-gradient(180deg,#ffffff 0%,#f9fcfa 100%)"
        dark_css = """
        [data-testid="stAppViewContainer"] {
            background:
                radial-gradient(ellipse at 4% 0%,rgba(7,139,104,.055),transparent 32%),
                radial-gradient(ellipse at 96% 2%,rgba(118,87,214,.045),transparent 28%),
                var(--aicr-bg) !important;
        }
        [data-testid="stSidebar"] * { color:var(--aicr-text); }
        [data-testid="stVerticalBlockBorderWrapper"],
        [data-testid="stMetric"],
        [data-testid="stExpander"] {
            background:var(--aicr-surface);
            border-color:var(--aicr-border);
        }
        [data-testid="stTextArea"] textarea,
        [data-testid="stTextInput"] input,
        [data-testid="stNumberInput"] input,
        [data-testid="stDateInput"] input,
        [data-baseweb="select"] > div {
            background:#fff;
            color:var(--aicr-text);
            border-color:var(--aicr-border);
        }
        [data-testid="stFileUploaderDropzone"] {
            background:#f8fcf9;
            border-color:#b9d8c9;
        }
        """
    css = """
    <style>
    :root {
        color-scheme: __SCHEME__;
        --aicr-bg:__BG__;
        --aicr-surface:__SURFACE__;
        --aicr-soft:__SOFT__;
        --aicr-text:__TEXT__;
        --aicr-muted:__MUTED__;
        --aicr-border:__BORDER__;
        --aicr-accent:__ACCENT__;
        --aicr-shadow:__SHADOW__;
    }
    html, body, [class*="css"], button, input, textarea {
        font-family:Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
    }
    [data-testid="stAppViewContainer"] {
        background:var(--aicr-bg);
        color:var(--aicr-text);
    }
    [data-testid="stHeader"] {
        background:__HEADER__;
    }
    [data-testid="stSidebar"] {
        background:__SIDEBAR__;
        border-right:1px solid var(--aicr-border);
    }
    .block-container {
        max-width:1500px;
        padding:2rem 2.5rem 3rem;
    }
    h1,h2,h3,h4 {
        color:var(--aicr-text);
        letter-spacing:-.035em;
        font-weight:750;
    }
    h1 { font-size:clamp(2rem,3vw,2.7rem) !important; }
    h2 { font-size:clamp(1.4rem,2vw,1.8rem) !important; }
    p,li,label { color:var(--aicr-text); }
    [data-testid="stCaptionContainer"],
    [data-testid="stCaptionContainer"] * {
        color:var(--aicr-muted) !important;
    }
    [data-testid="stMetric"],
    [data-testid="stVerticalBlockBorderWrapper"] {
        border:1px solid var(--aicr-border);
        border-radius:16px;
        box-shadow:var(--aicr-shadow);
        transition:transform .2s ease,box-shadow .2s ease;
    }
    [data-testid="stMetric"]:hover,
    [data-testid="stVerticalBlockBorderWrapper"]:hover {
        transform:translateY(-2px);
        box-shadow:0 14px 32px rgba(20,50,40,.09);
    }
    [data-testid="stMetric"] {
        min-height:112px;
        padding:1rem 1.1rem;
    }
    [data-testid="stMetricLabel"] {
        color:var(--aicr-muted) !important;
        font-weight:600;
    }
    [data-testid="stMetricValue"],
    [data-testid="stMetricValue"] * {
        color:var(--aicr-text) !important;
        font-weight:800 !important;
    }
    div.stButton > button,
    div.stDownloadButton > button,
    [data-testid="stFormSubmitButton"] button {
        min-height:2.6rem;
        border-radius:11px;
        font-weight:650;
        transition:all .18s ease;
    }
    div.stButton > button:hover,
    div.stDownloadButton > button:hover {
        transform:translateY(-2px);
        border-color:var(--aicr-accent);
        box-shadow:0 7px 18px rgba(7,139,104,.12);
    }
    div.stButton > button[kind="primary"],
    div.stDownloadButton > button[kind="primary"] {
        background:linear-gradient(110deg,#078b68,#0b9b78);
        color:#fff;
        border:1px solid #078b68;
    }
    [data-testid="stSidebar"] div.stButton > button {
        width:100%;
        min-height:2.7rem;
        justify-content:flex-start;
        text-align:left;
        border:1px solid transparent;
        background:transparent;
        box-shadow:none;
    }
    [data-testid="stSidebar"] div.stButton > button:hover {
        background:var(--aicr-soft);
        border-color:var(--aicr-border);
        transform:translateX(2px);
    }
    [data-testid="stTextArea"] textarea,
    [data-testid="stTextInput"] input,
    [data-testid="stNumberInput"] input,
    [data-testid="stDateInput"] input,
    [data-baseweb="select"] > div {
        border-radius:10px;
        border-color:var(--aicr-border);
    }
    [data-testid="stTextArea"] textarea {
        font-family:"Cascadia Code","JetBrains Mono",Consolas,monospace;
        font-size:.91rem;
        line-height:1.65;
    }
    [data-testid="stExpander"] {
        border:1px solid var(--aicr-border);
        border-radius:13px;
    }
    [data-testid="stTabs"] button { font-weight:650; }
    [data-testid="stAlert"] { border-radius:12px; }
    [data-testid="stDataFrame"],
    [data-testid="stTable"] {
        border:1px solid var(--aicr-border);
        border-radius:12px;
        overflow:hidden;
    }
    [data-testid="stMainBlockContainer"] {
        animation:aicrFadeIn .35s ease both;
    }
    @keyframes aicrFadeIn {
        from { opacity:0; transform:translateY(7px); }
        to { opacity:1; transform:translateY(0); }
    }
    @media(max-width:900px) {
        .block-container { padding:1.2rem 1rem 2rem; }
    }
    @media(prefers-reduced-motion:reduce) {
        *,*::before,*::after {
            animation-duration:.01ms !important;
            transition-duration:.01ms !important;
        }
    }
    __DARK_CSS__
    </style>
    """
    replacements = {
        "__SCHEME__": "dark" if dark else "light",
        "__BG__": bg,
        "__SURFACE__": surface,
        "__SOFT__": soft,
        "__TEXT__": text,
        "__MUTED__": muted,
        "__BORDER__": border,
        "__ACCENT__": accent,
        "__SHADOW__": shadow,
        "__HEADER__": header,
        "__SIDEBAR__": sidebar,
        "__DARK_CSS__": dark_css,
    }
    for key, value in replacements.items():
        css = css.replace(key, value)
    st.markdown(css, unsafe_allow_html=True)


def _load_deployment_config() -> AppConfig:
    """Load Streamlit Cloud secrets while preserving local .env support."""
    secret_keys = (
        "GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_TIMEOUT_SECONDS",
        "APP_DB_PATH", "DOCKER_ENABLED", "DOCKER_IMAGE",
        "SANDBOX_TIMEOUT_SECONDS", "SANDBOX_MEMORY_LIMIT",
        "SANDBOX_CPU_LIMIT", "SANDBOX_PIDS_LIMIT", "SANDBOX_OUTPUT_BYTES",
        "MAX_CODE_BYTES", "MAX_TESTS_BYTES", "GITHUB_MAX_FILES",
        "GITHUB_MAX_TOTAL_SOURCE_BYTES", "GITHUB_MAX_FILE_BYTES",
        "GITHUB_MAX_ARCHIVE_BYTES",
    )
    try:
        secrets = getattr(st, "secrets", {})
        for key in secret_keys:
            if key in secrets and not os.environ.get(key):
                value = secrets[key]
                if value is not None:
                    os.environ[key] = str(value)
    except StreamlitSecretNotFoundError:
        pass
    return load_config()




def _render_authentication(accounts: AccountService) -> bool:
    """Render login/signup and populate the authenticated session."""
    if st.session_state.get("aicr_account_id"):
        return True

    st.markdown(
        "<div style='max-width:620px;margin:5vh auto 0;'>"
        "<h1>AI Code Reviewer</h1>"
        "<p>Sign in to your secure review workspace.</p></div>",
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <style>
        [data-testid="stAlert"] {
            background-color: #654331 !important;
            border: 1px solid #9b725b !important;
        }
        [data-testid="stAlert"] p,
        [data-testid="stAlert"] div,
        [data-testid="stAlert"] span {
            color: #ffffff !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    login_tab, signup_tab = st.tabs(["Login", "Create account"])

    with login_tab:
        with st.form("aicr_login_form"):
            identifier = st.text_input(
                "Username", key="aicr_login_identifier"
            )
            password = st.text_input(
                "Password", type="password", key="aicr_login_password"
            )
            submitted = st.form_submit_button("Login", type="primary")

        if submitted:
            try:
                account = accounts.authenticate_username(identifier, password)
            except (OSError, ValueError):
                st.error("Login could not be completed. Please try again.")
            else:
                if account is None:
                    st.error("Invalid username/email or password. Please check your login details.")
                else:
                    st.session_state["aicr_account_id"] = account.id
                    st.session_state["aicr_account_email"] = account.email
                    st.session_state["aicr_account_role"] = account.role
                    st.session_state["aicr_account_name"] = account.name
                    st.session_state["aicr_account_username"] = account.username
                    st.rerun()

    with signup_tab:
        with st.form("aicr_signup_form"):
            new_name = st.text_input("Full name", key="aicr_signup_name")
            new_username = st.text_input(
                "Choose username", key="aicr_signup_username"
            )
            new_email = st.text_input("Email address", key="aicr_signup_email")
            new_password = st.text_input(
                "Create password (minimum 10 characters)",
                type="password",
                key="aicr_signup_password",
            )
            confirm_password = st.text_input(
                "Confirm password",
                type="password",
                key="aicr_signup_confirm",
            )
            create_account = st.form_submit_button(
                "Create account", type="primary"
            )

        if create_account:
            if new_password != confirm_password:
                st.error("Passwords do not match.")
            else:
                try:
                    account = accounts.register(
                        new_email, new_password, new_name, new_username
                    )
                except (ValueError, OSError):
                    st.error(
                        "Could not create account. Check your name, username, "
                        "email and password. Email/username may already exist."
                    )
                else:
                    st.session_state["aicr_account_id"] = account.id
                    st.session_state["aicr_account_email"] = account.email
                    st.session_state["aicr_account_role"] = account.role
                    st.session_state["aicr_account_name"] = account.name
                    st.session_state["aicr_account_username"] = account.username
                    st.success("Account created successfully.")
                    st.rerun()

    st.caption(
        "Passwords are stored as secure hashes. Administrators cannot view "
        "your password."
    )
    return False


def _render_admin_dashboard(
    accounts: AccountService,
    application: CodeReviewApplication,
) -> None:
    """Render workspace-wide information for the configured administrator."""
    st.divider()
    st.subheader("Administrator Dashboard")
    st.caption("Workspace-wide account and review overview.")

    actor_id = str(st.session_state["aicr_account_id"])
    metrics = accounts.admin_metrics(actor_id)
    first, second, third = st.columns(3)
    first.metric("Total active users", metrics["total_users"])
    second.metric("Total reviews", metrics["total_reviews"])
    third.metric("Total successful logins", metrics["total_logins"])

    st.markdown("#### Registered users")
    users = accounts.list_users(actor_id)
    if users:
        st.dataframe(users, hide_index=True, width="stretch")
    else:
        st.info("No registered users yet.")


    # AICR_ADMIN_GEMINI_QUOTA_DASHBOARD
    st.markdown("#### Gemini AI usage and quota")
    try:
        from src.gemini_quota import GeminiQuotaManager

        quota_manager = GeminiQuotaManager()
        quota_snapshot = quota_manager.usage(actor_id)

        global_requests = int(quota_snapshot["global_requests"])
        global_limit = int(quota_snapshot["global_limit"])
        global_remaining = max(0, global_limit - global_requests)
        global_ratio = (
            min(1.0, global_requests / global_limit)
            if global_limit > 0 else 0.0
        )

        user_requests = int(quota_snapshot["user_requests"])

        quota_col1, quota_col2, quota_col3, quota_col4 = st.columns(4)
        quota_col1.metric("Global AI requests today", global_requests)
        quota_col2.metric("Global daily limit", global_limit)
        quota_col3.metric("Global quota remaining", global_remaining)
        quota_col4.metric("Your AI requests today", user_requests)

        st.progress(global_ratio)
        st.caption(
            f"Workspace daily usage: {global_requests:,} / "
            f"{global_limit:,} requests ({global_ratio:.1%})."
        )

        if global_limit > 0 and global_ratio >= 0.8:
            st.warning(
                "The workspace has used at least 80% of its daily "
                "application-managed Gemini request allowance."
            )

        st.markdown("##### Per-user Gemini usage")
        bulk_usage = quota_manager.usage_for_users([str(account["id"]) for account in users])
        usage_rows = []
        for account in users:
            account_id = str(account["id"])
            account_usage = bulk_usage.get(account_id, {"user_requests": 0})
            requests_used = int(account_usage["user_requests"])
            account_limit = int(account_usage["user_limit"])
            remaining = max(0, account_limit - requests_used)
            usage_rows.append({
                "Name": str(account.get("name", "")),
                "Username": str(account.get("username", "")),
                "Role": str(account.get("role", "")),
                "Account status": (
                    "Active" if account.get("is_active") else "Inactive"
                ),
                "Requests today": requests_used,
                "Daily limit": account_limit,
                "Remaining": remaining,
                "Usage": (
                    f"{requests_used / account_limit:.0%}"
                    if account_limit > 0 else "Not configured"
                ),
            })

        if usage_rows:
            st.dataframe(
                usage_rows,
                hide_index=True,
                width="stretch",
            )
        else:
            st.info("No registered users are available for usage reporting.")

        st.caption(
            "These figures represent application-managed daily request "
            "limits. They do not show Google's separate provider quota."
        )

    except Exception:
        st.error(
            "Gemini usage information is temporarily unavailable. "
            "Account management remains available."
        )

    st.markdown("#### Account management")
    if users:
        user_ids = [str(user["id"]) for user in users]
        user_by_id = {str(user["id"]): user for user in users}

        selected_id = st.selectbox(
            "Select account",
            user_ids,
            format_func=lambda uid: (
                f"{user_by_id[uid]['name']} "
                f"(@{user_by_id[uid]['username']}) — "
                f"{user_by_id[uid]['role']} — "
                f"{'Active' if user_by_id[uid]['is_active'] else 'Inactive'}"
            ),
            key="aicr_admin_selected_user",
        )
        selected_user = user_by_id[selected_id]
        actor_id = str(st.session_state["aicr_account_id"])

        role_col, status_col = st.columns(2)
        with role_col:
            new_role = st.selectbox(
                "Workspace role",
                ["member", "admin"],
                index=0 if selected_user["role"] == "member" else 1,
                key="aicr_admin_selected_role",
            )
            if st.button(
                "Update role",
                key="aicr_admin_update_role",
                width="stretch",
            ):
                try:
                    accounts.update_user_role(actor_id, selected_id, new_role)
                except (ValueError, PermissionError, OSError, sqlite3.Error):
                    st.error("Could not update this account's role.")
                else:
                    st.success("Account role updated.")
                    st.rerun()

        with status_col:
            currently_active = bool(selected_user["is_active"])
            action_label = "Deactivate account" if currently_active else "Activate account"
            if st.button(
                action_label,
                key="aicr_admin_update_status",
                width="stretch",
                type="secondary",
            ):
                try:
                    accounts.update_user_status(
                        actor_id, selected_id, not currently_active
                    )
                except (ValueError, PermissionError, OSError, sqlite3.Error):
                    st.error(
                        "Could not change account status. "
                        "The last active administrator cannot be deactivated."
                    )
                else:
                    st.success("Account status updated.")
                    st.rerun()
    else:
        st.info("No accounts are available to manage.")

    st.markdown("#### All workspace reviews")
    all_reviews = application.history(limit=1000)
    st.caption(f"Showing up to 1,000 reviews. Total: {metrics['total_reviews']}")
    if all_reviews:
        with st.expander("View review records", expanded=False):
            st.write(all_reviews)
    else:
        st.info("No reviews have been submitted yet.")


def main() -> None:
    st.set_page_config(
        page_title="AI Code Reviewer",
        page_icon="??",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    # AICR_GLOBAL_FONT_AND_ALERT_STYLE
    if hasattr(st, "markdown"):
        st.markdown(
            """
            <style>
            /* Slightly larger website typography */
            html, body, [data-testid="stAppViewContainer"] {
                font-size: 17px !important;
            }

            .stMarkdown, .stMarkdown p, .stMarkdown li,
            .stText, label, [data-testid="stCaptionContainer"] {
                font-size: 17px !important;
            }

            input, textarea, [data-baseweb="input"],
            [data-baseweb="textarea"], button,
            [data-testid="stTextInput"] input,
            [data-testid="stTextArea"] textarea {
                font-size: 16px !important;
            }

            .stButton button, [data-testid="stFormSubmitButton"] button {
                font-size: 16px !important;
            }

            h1 { font-size: 2.1rem !important; }
            h2 { font-size: 1.7rem !important; }
            h3 { font-size: 1.4rem !important; }

            /* Keep brown alert background and make ALL alert text white */
            [data-testid="stAlert"] {
                background-color: #654331 !important;
            }
            [data-testid="stAlert"] *,
            [data-testid="stAlert"] p,
            [data-testid="stAlert"] span,
            [data-testid="stAlert"] div {
                color: #ffffff !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
    _apply_theme()
    _apply_premium_overrides(st.session_state.get("aicr_dark_mode", False))
    _apply_hybrid_shell()
    if "pending_navigation" in st.session_state:
        st.session_state["navigation"] = st.session_state.pop("pending_navigation")

    try:
        config = _load_deployment_config()

        # Keep the existing UI test suite independent of interactive login.
        # Normal application sessions always use authentication and user scoping.
        if os.getenv("PYTEST_CURRENT_TEST"):
            accounts = None
            account_email = ""
            account_role = ""
            application = CodeReviewApplication(config)
        else:
            accounts = AccountService(os.getenv("APP_DB_PATH", "data/reviews.db"))
            if not _render_authentication(accounts):
                return

            account_id = str(st.session_state["aicr_account_id"])
            current_account = accounts.get_account(account_id)

            if current_account is None:
                for key in (
                    "aicr_account_id",
                    "aicr_account_email",
                    "aicr_account_role",
                    "aicr_account_name",
                    "aicr_account_username",
                ):
                    st.session_state.pop(key, None)
                st.warning("Your account is inactive or no longer available. Please sign in again.")
                st.rerun()

            # Do not trust role or profile values cached in the browser session.
            account_email = current_account.email
            account_role = current_account.role
            st.session_state["aicr_account_email"] = current_account.email
            st.session_state["aicr_account_role"] = current_account.role
            st.session_state["aicr_account_name"] = current_account.name
            st.session_state["aicr_account_username"] = current_account.username

            application = CodeReviewApplication(
                config,
                user_id=account_id,
                is_admin=(account_role == "admin"),
            )
    except (OSError, sqlite3.Error, ValueError):
        st.error("The application could not load its settings or local review history.")
        st.info("Check the environment configuration and APP_DB_PATH, then restart.")
        return

    if not os.getenv("PYTEST_CURRENT_TEST"):
        with st.sidebar:
            st.markdown(
                f"**{html.escape(st.session_state.get('aicr_account_name', 'User'))}**"
            )
            st.caption(
                f"@{html.escape(st.session_state.get('aicr_account_username', ''))}"
            )
            st.caption(f"Signed in: {account_email}")
            st.caption(f"Role: {account_role.title()}")
            if st.button("Logout", key="aicr_logout", width="stretch"):
                for key in (
                    "aicr_account_id",
                    "aicr_account_email",
                    "aicr_account_role",
                ):
                    st.session_state.pop(key, None)
                st.rerun()

    page = _render_sidebar(config)
    if (
        page == "Dashboard"
        and account_role == "admin"
        and accounts is not None
    ):
        _render_admin_dashboard(accounts, application)

    if hasattr(st, "sidebar") and hasattr(st.sidebar, "toggle"):
        with st.sidebar:
            st.toggle("Dark mode", key="aicr_dark_mode")
    if page == "Dashboard":
        _render_dashboard(application)
    elif page == "Code Analyzer":
        _render_analyzer(application, config)
    elif page == "Code Comparison":
        _render_code_comparison()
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
    """Apply the premium light interface and subtle motion system."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
        :root {
            color-scheme: light;
            --aicr-bg: #f5f8f7;
            --aicr-surface: #ffffff;
            --aicr-surface-soft: #f8fbfa;
            --aicr-border: #e5ece9;
            --aicr-border-strong: #d5e2dc;
            --aicr-text: #172b25;
            --aicr-muted: #71827b;
            --aicr-green: #078b68;
            --aicr-green-dark: #067456;
            --aicr-green-soft: #e8f7f1;
            --aicr-violet: #7657d6;
            --aicr-violet-soft: #f1edff;
            --aicr-shadow: 0 10px 30px rgba(24, 55, 43, .055);
        }
        html, body, [class*="css"], button, input, textarea {
            font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        }
        [data-testid="stAppViewContainer"] {
            background:
                radial-gradient(ellipse at 4% 0%, rgba(7,139,104,.055), transparent 32%),
                radial-gradient(ellipse at 96% 2%, rgba(118,87,214,.045), transparent 28%),
                var(--aicr-bg);
            color: var(--aicr-text);
        }
        [data-testid="stHeader"] { background: rgba(245,248,247,.82); }
        [data-testid="stToolbar"] { right: 1rem; }
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #ffffff 0%, #f9fcfa 100%);
            border-right: 1px solid var(--aicr-border);
            box-shadow: 5px 0 24px rgba(25,55,44,.025);
        }
        [data-testid="stSidebar"] * { color: var(--aicr-text); }
        .block-container { max-width: 1500px; padding: 2.1rem 2.65rem 3.25rem; }
        h1, h2, h3, h4 { color: var(--aicr-text); letter-spacing: -.035em; }
        h1 { font-size: clamp(2rem, 3.1vw, 2.75rem) !important; font-weight: 800 !important; line-height: 1.12; }
        h2 { font-size: clamp(1.45rem, 2.2vw, 1.85rem) !important; font-weight: 750 !important; }
        h3 { font-size: 1.16rem !important; font-weight: 700 !important; }
        p, li, label, [data-testid="stMarkdownContainer"] { color: var(--aicr-text); }
        [data-testid="stMarkdownContainer"] p { line-height: 1.68; }
        [data-testid="stCaptionContainer"], .stCaption, [data-testid="stCaptionContainer"] p {
            color: var(--aicr-muted) !important;
        }
        a { color: var(--aicr-green) !important; text-decoration-thickness: 1px; text-underline-offset: 3px; }
        a:hover { color: var(--aicr-green-dark) !important; }
        ::selection { background: rgba(7,139,104,.17); color: var(--aicr-text); }
        [data-testid="stMainBlockContainer"] { animation: aicr-page-enter .42s cubic-bezier(.2,.7,.2,1) both; }
        [data-testid="stMetric"] {
            position: relative; overflow: hidden; min-height: 118px;
            padding: 1.05rem 1.15rem; border: 1px solid var(--aicr-border);
            border-radius: 17px; background: var(--aicr-surface);
            box-shadow: var(--aicr-shadow);
            transition: transform .22s ease, box-shadow .22s ease, border-color .22s ease;
        }
        [data-testid="stMetric"]::before {
            content: ""; position: absolute; inset: 0 auto 0 0; width: 3px;
            background: linear-gradient(180deg, var(--aicr-green), var(--aicr-violet)); opacity: .75;
        }
        [data-testid="stMetric"]:hover { transform: translateY(-3px); border-color: #c9ded4; box-shadow: 0 16px 34px rgba(24,55,43,.09); }
        [data-testid="stMetricLabel"] { color: var(--aicr-muted) !important; font-size: .82rem; font-weight: 600; }
        [data-testid="stMetricValue"], [data-testid="stMetricValue"] * {
            color: var(--aicr-text) !important; font-size: clamp(1.45rem, 1.9vw, 2rem) !important; font-weight: 800 !important;
        }
        div.stButton > button, div.stDownloadButton > button, [data-testid="stFormSubmitButton"] button {
            min-height: 2.65rem; padding: .55rem 1.05rem; border: 1px solid var(--aicr-border-strong);
            border-radius: 11px; background: #fff; color: var(--aicr-text); font-weight: 650;
            transition: transform .18s ease, box-shadow .18s ease, background .18s ease, border-color .18s ease;
        }
        div.stButton > button:hover, div.stDownloadButton > button:hover, [data-testid="stFormSubmitButton"] button:hover {
            transform: translateY(-2px); border-color: #a9d5c3; background: #fbfffd;
            box-shadow: 0 8px 20px rgba(7,139,104,.10); color: var(--aicr-green-dark);
        }
        div.stButton > button:active, div.stDownloadButton > button:active { transform: translateY(0) scale(.985); }
        div.stButton > button[kind="primary"], div.stDownloadButton > button[kind="primary"] {
            border: 1px solid var(--aicr-green); color: #fff;
            background: linear-gradient(110deg, #078b68 0%, #0b9b78 55%, #168e83 100%);
            box-shadow: 0 7px 18px rgba(7,139,104,.18);
        }
        div.stButton > button[kind="primary"]:hover, div.stDownloadButton > button[kind="primary"]:hover {
            border-color: var(--aicr-green-dark); color: #fff;
            background: linear-gradient(110deg, #067456, #078b68 65%, #117e75);
            box-shadow: 0 11px 24px rgba(7,139,104,.23);
        }
        [data-testid="stSidebar"] div.stButton > button {
            width: 100%; justify-content: flex-start; min-height: 2.75rem;
            border: 1px solid transparent; background: transparent; color: #52645c;
            text-align: left; box-shadow: none;
        }
        [data-testid="stSidebar"] div.stButton > button:hover {
            transform: translateX(3px); border-color: #e0eee7; background: #f1f8f4; color: var(--aicr-green-dark);
        }
        [data-testid="stSidebar"] div.stButton > button[kind="primary"] {
            border-color: #d8eee4; background: linear-gradient(100deg, #e8f7f0, #f1f7ff);
            color: var(--aicr-green-dark); box-shadow: inset 3px 0 0 var(--aicr-green);
        }
        [data-testid="stTextArea"] textarea, [data-testid="stTextInput"] input {
            border: 1px solid var(--aicr-border-strong); border-radius: 10px;
            background: #fff; color: var(--aicr-text); transition: border-color .18s ease, box-shadow .18s ease;
        }
        [data-testid="stTextArea"] textarea {
            font-family: "Cascadia Code", "JetBrains Mono", Consolas, monospace;
            font-size: .91rem; line-height: 1.65; tab-size: 4;
        }
        [data-testid="stTextArea"] textarea:focus, [data-testid="stTextInput"] input:focus {
            border-color: #65b99a; box-shadow: 0 0 0 3px rgba(7,139,104,.10);
        }
        [data-baseweb="select"] > div, [data-testid="stDateInput"] input {
            border-color: var(--aicr-border-strong); border-radius: 10px; background: #fff;
        }
        [data-testid="stVerticalBlockBorderWrapper"] {
            border: 1px solid var(--aicr-border); border-radius: 16px;
            background: rgba(255,255,255,.88); box-shadow: var(--aicr-shadow);
            transition: border-color .2s ease, box-shadow .2s ease;
        }
        [data-testid="stVerticalBlockBorderWrapper"]:hover { border-color: #d4e5dc; box-shadow: 0 13px 30px rgba(24,55,43,.07); }
        [data-testid="stExpander"] { border: 1px solid var(--aicr-border); border-radius: 13px; background: #fff; }
        [data-testid="stExpander"] summary { color: var(--aicr-text); font-weight: 650; }
        [data-testid="stExpander"] summary:hover { color: var(--aicr-green); }
        [data-testid="stFileUploaderDropzone"] {
            border: 1px dashed #b9d8c9; border-radius: 14px; background: #f8fcf9;
            transition: border-color .2s ease, background .2s ease, transform .2s ease;
        }
        [data-testid="stFileUploaderDropzone"]:hover { border-color: var(--aicr-green); background: #f0faf5; transform: translateY(-1px); }
        [data-testid="stTabs"] button { font-weight: 650; }
        [data-testid="stTabs"] button[aria-selected="true"] { color: var(--aicr-green-dark) !important; border-bottom-color: var(--aicr-green) !important; }
        [data-testid="stAlert"] { border-radius: 12px; }
        [data-testid="stProgress"] > div > div { background: linear-gradient(90deg, var(--aicr-green), #54b89a, var(--aicr-violet)); }
        [data-testid="stDataFrame"] { border: 1px solid var(--aicr-border); border-radius: 12px; overflow: hidden; }
        hr { border-color: var(--aicr-border); }
        .aicr-brand { display:flex; align-items:center; gap:.65rem; padding:.35rem 0 .15rem; color:var(--aicr-text); font-size:1.02rem; font-weight:800; letter-spacing:-.025em; }
        .aicr-logo-mark {
            display:inline-flex; width:2.15rem; height:2.15rem; align-items:center; justify-content:center;
            border:1px solid #cce9dc; border-radius:11px; background:linear-gradient(145deg,#e3f7ed,#eeeaff);
            color:var(--aicr-green-dark); font-weight:850; box-shadow:0 5px 14px rgba(7,139,104,.09);
        }
        .aicr-eyebrow { color:var(--aicr-green); font-size:.72rem; font-weight:800; letter-spacing:.15em; text-transform:uppercase; margin-bottom:.48rem; }
        .aicr-hero-aside {
            position:relative; overflow:hidden; min-height:150px; height:100%; display:flex; flex-direction:column;
            justify-content:center; padding:1.25rem 1.4rem; border:1px solid #dcece4; border-radius:18px;
            background:radial-gradient(circle at 88% 12%,rgba(118,87,214,.10),transparent 34%),linear-gradient(130deg,#effaf4,#f6f4ff 100%);
            box-shadow:var(--aicr-shadow);
        }
        .aicr-hero-aside::after { content:""; position:absolute; width:130px; height:130px; right:-52px; bottom:-70px; border:1px solid rgba(7,139,104,.13); border-radius:50%; box-shadow:0 0 0 18px rgba(7,139,104,.035),0 0 0 36px rgba(118,87,214,.025); }
        .aicr-hero-aside strong { color:var(--aicr-text); font-size:.98rem; }
        .aicr-hero-aside span { color:var(--aicr-muted); font-size:.83rem; }
        .aicr-status-row { display:flex; align-items:center; justify-content:space-between; gap:.6rem; padding:.45rem .1rem; color:#52645c; font-size:.78rem; }
        .aicr-status-label { display:flex; align-items:center; gap:.5rem; }
        .aicr-status-dot { width:.48rem; height:.48rem; border-radius:50%; background:#16a477; box-shadow:0 0 0 4px rgba(22,164,119,.10); animation:aicr-pulse 2.2s ease-in-out infinite; }
        .aicr-status-dot--off { background:#9aa9a2; box-shadow:none; animation:none; }
        .aicr-status-value { color:var(--aicr-muted); }
        .aicr-sidebar-footer { margin-top:1rem; padding-top:.9rem; border-top:1px solid var(--aicr-border); color:#87958e; font-size:.72rem; }
        .aicr-sidebar-footer span { float:right; color:#65776e; }
        .aicr-editor-topbar { display:flex; justify-content:space-between; gap:.75rem; margin-bottom:.8rem; color:#71827b; font-family:"Cascadia Code",Consolas,monospace; font-size:.75rem; }
        .aicr-editor-topbar strong { color:#344b40; font-weight:700; }
        .aicr-pill { display:inline-flex; align-items:center; gap:.4rem; padding:.3rem .68rem; border:1px solid var(--aicr-border-strong); border-radius:999px; background:#f7faf8; color:#4c6258; font-size:.75rem; font-weight:700; }
        .aicr-pill--verified { border-color:#bfe7d4; background:#effaf4; color:#087b5c; }
        .aicr-pill--estimated { border-color:#ddd3ff; background:var(--aicr-violet-soft); color:#6749c4; }
        .aicr-pill--unavailable, .aicr-pill--disabled { color:#73827b; }
        .aicr-pill--failed { border-color:#f4c9ce; background:#fff3f4; color:#b63d4b; }
        .aicr-empty-state { padding:1.5rem; border:1px dashed #cbded3; border-radius:16px; background:linear-gradient(120deg,#fbfefc,#f8f7ff); }
        .aicr-empty-state strong { color:var(--aicr-text); }
        .aicr-empty-state p { margin:.35rem 0 0; color:var(--aicr-muted); }
        .aicr-section-label { color:#71827b; font-size:.72rem; font-weight:800; letter-spacing:.12em; text-transform:uppercase; margin-bottom:.65rem; }
        @keyframes aicr-page-enter { from { opacity:0; transform:translateY(9px); } to { opacity:1; transform:translateY(0); } }
        @keyframes aicr-pulse { 0%,100% { box-shadow:0 0 0 3px rgba(22,164,119,.08); } 50% { box-shadow:0 0 0 6px rgba(22,164,119,.02); } }
        @media (max-width: 900px) { .block-container { padding:1.5rem 1.2rem 2.5rem; } }
        @media (max-width: 760px) {
            .block-container { padding:1.15rem .9rem 2rem; }
            h1 { font-size:1.85rem !important; }
            h2 { font-size:1.4rem !important; }
            .aicr-hero-aside { min-height:112px; margin-top:.8rem; }
            [data-testid="stMetric"] { min-height:100px; padding:.8rem; }
        }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after { animation-duration:.01ms !important; animation-iteration-count:1 !important; transition-duration:.01ms !important; scroll-behavior:auto !important; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )



def _apply_hybrid_shell() -> None:
    """Apply the application shell using the currently selected theme."""
    dark = bool(st.session_state.get("aicr_dark_mode", False))
    st.markdown(
        """
        <style>
        :root {
            --aicr-bg: #f4f7fb !important;
            --aicr-surface: #ffffff !important;
            --aicr-soft: #f1f5f9 !important;
            --aicr-text: #172033 !important;
            --aicr-muted: #718096 !important;
            --aicr-border: #e3e9f1 !important;
            --aicr-accent: #2563eb !important;
        }

        [data-testid="stAppViewContainer"],
        [data-testid="stMain"],
        [data-testid="stMainBlockContainer"] {
            background: #f4f7fb !important;
            color: #172033 !important;
        }

        [data-testid="stSidebar"] {
            background: linear-gradient(180deg,#101a2b 0%,#0b1423 100%) !important;
            border-right: 1px solid #26364d !important;
        }
        [data-testid="stSidebar"] * {
            color: #dbe5f2 !important;
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
            color: #91a4bd !important;
        }
        [data-testid="stSidebar"] .aicr-brand {
            color: #f8fafc !important;
            padding: .7rem .2rem .9rem;
            font-size: 1.08rem;
        }
        [data-testid="stSidebar"] .aicr-logo-mark {
            background: linear-gradient(145deg,#2563eb,#0ea5e9) !important;
            color: #ffffff !important;
            border: 0 !important;
            border-radius: 12px;
            box-shadow: 0 5px 18px rgba(37,99,235,.25);
        }
        [data-testid="stSidebar"] .aicr-section-label {
            color: #7186a2 !important;
            letter-spacing: .14em;
        }
        [data-testid="stSidebar"] hr {
            border-color: #26364d !important;
        }
        [data-testid="stSidebar"] div.stButton > button {
            min-height: 2.8rem;
            margin: .12rem 0;
            padding: .55rem .8rem;
            border: 1px solid transparent !important;
            border-radius: 10px !important;
            background: transparent !important;
            color: #b8c6d9 !important;
            box-shadow: none !important;
            text-align: left;
            justify-content: flex-start;
        }
        [data-testid="stSidebar"] div.stButton > button:hover {
            background: #1b2a40 !important;
            border-color: #30435d !important;
            color: #ffffff !important;
            transform: translateX(2px);
        }
        [data-testid="stSidebar"] div.stButton > button[kind="primary"] {
            background: linear-gradient(100deg,#1d3b65,#1b3150) !important;
            border-color: #315783 !important;
            color: #ffffff !important;
            box-shadow: inset 3px 0 0 #60a5fa !important;
        }

        [data-testid="stMain"] h1,
        [data-testid="stMain"] h2,
        [data-testid="stMain"] h3,
        [data-testid="stMain"] h4,
        [data-testid="stMain"] p,
        [data-testid="stMain"] label {
            color: #172033;
        }
        [data-testid="stMain"] [data-testid="stMetric"],
        [data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"],
        [data-testid="stMain"] [data-testid="stExpander"],
        [data-testid="stMain"] [data-testid="stDataFrame"],
        [data-testid="stMain"] [data-testid="stTable"] {
            background: #ffffff !important;
            border-color: #e3e9f1 !important;
            color: #172033 !important;
        }
        [data-testid="stMain"] [data-testid="stMetricLabel"],
        [data-testid="stMain"] [data-testid="stMetricValue"],
        [data-testid="stMain"] [data-testid="stMetricValue"] * {
            color: #172033 !important;
        }
        [data-testid="stMain"] [data-testid="stCaptionContainer"],
        [data-testid="stMain"] [data-testid="stCaptionContainer"] * {
            color: #718096 !important;
        }
        [data-testid="stMain"] [data-testid="stTextArea"] textarea,
        [data-testid="stMain"] [data-testid="stTextInput"] input,
        [data-testid="stMain"] [data-testid="stNumberInput"] input,
        [data-testid="stMain"] [data-baseweb="select"] > div {
            background: #ffffff !important;
            color: #172033 !important;
            border-color: #d8e1ec !important;
        }
        [data-testid="stMain"] [data-testid="stFileUploaderDropzone"] {
            background: #f8fafc !important;
            border-color: #b8c9dd !important;
        }
        [data-testid="stMain"] [data-testid="stFileUploaderDropzone"] * {
            color: #334155 !important;
        }
        [data-testid="stMain"] [data-testid="stExpander"] summary,
        [data-testid="stMain"] [data-testid="stExpander"] summary * {
            color: #172033 !important;
        }
        [data-testid="stMain"] [data-testid="stTabs"] button {
            color: #526176 !important;
        }
        [data-testid="stMain"] [data-testid="stTabs"] button[aria-selected="true"] {
            color: #1d4ed8 !important;
            border-color: #2563eb !important;
        }
        [data-testid="stMain"] [data-testid="stAlert"] {
            background: #f8fafc !important;
            color: #172033 !important;
        }
        [data-testid="stMain"] div.stButton > button,
        [data-testid="stMain"] div.stDownloadButton > button {
            color: #172033;
            border-color: #d8e1ec;
        }
        [data-testid="stMain"] div.stButton > button[kind="primary"],
        [data-testid="stMain"] div.stDownloadButton > button[kind="primary"] {
            background: linear-gradient(110deg,#2563eb,#0e7490) !important;
            color: #ffffff !important;
            border-color: #2563eb !important;
        }
        [data-testid="stMain"] hr {
            border-color: #e3e9f1 !important;
        }
        .block-container {
            max-width: 1500px;
            padding: 2rem 2.4rem 3rem;
        }
        @media(max-width: 900px) {
            .block-container { padding: 1.2rem 1rem 2rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # Final dark-mode layer: overrides legacy light-only shell styles above.
    if dark:
        st.markdown(
            """
            <style>
            :root {
                color-scheme: dark !important;
                --aicr-bg: #0b1120 !important;
                --aicr-surface: #111c2e !important;
                --aicr-soft: #17243a !important;
                --aicr-text: #e8eef8 !important;
                --aicr-muted: #9aa9bd !important;
                --aicr-border: #293950 !important;
                --aicr-accent: #38bdf8 !important;
            }

            [data-testid="stAppViewContainer"],
            [data-testid="stMain"],
            [data-testid="stMainBlockContainer"] {
                background: #0b1120 !important;
                color: #e8eef8 !important;
            }

            [data-testid="stMain"] h1,
            [data-testid="stMain"] h2,
            [data-testid="stMain"] h3,
            [data-testid="stMain"] h4,
            [data-testid="stMain"] p,
            [data-testid="stMain"] label,
            [data-testid="stMain"] li,
            [data-testid="stMain"] span,
            [data-testid="stMain"] strong,
            [data-testid="stMain"] [data-testid="stMarkdownContainer"],
            [data-testid="stMain"] [data-testid="stMarkdownContainer"] * {
                color: #e8eef8;
            }

            [data-testid="stMain"] [data-testid="stMetric"],
            [data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"],
            [data-testid="stMain"] [data-testid="stExpander"],
            [data-testid="stMain"] [data-testid="stDataFrame"],
            [data-testid="stMain"] [data-testid="stTable"] {
                background: #111c2e !important;
                border-color: #293950 !important;
                color: #e8eef8 !important;
            }

            [data-testid="stMain"] [data-testid="stMetricLabel"],
            [data-testid="stMain"] [data-testid="stMetricValue"],
            [data-testid="stMain"] [data-testid="stMetricValue"] *,
            [data-testid="stMain"] [data-testid="stCaptionContainer"],
            [data-testid="stMain"] [data-testid="stCaptionContainer"] * {
                color: #c0ccdc !important;
            }

            [data-testid="stMain"] [data-testid="stTextArea"] textarea,
            [data-testid="stMain"] [data-testid="stTextInput"] input,
            [data-testid="stMain"] [data-testid="stNumberInput"] input,
            [data-testid="stMain"] [data-testid="stDateInput"] input,
            [data-testid="stMain"] [data-baseweb="select"] > div {
                background: #111c2e !important;
                color: #e8eef8 !important;
                border-color: #354761 !important;
            }

            [data-testid="stMain"] [data-testid="stFileUploaderDropzone"] {
                background: #17243a !important;
                border-color: #405570 !important;
            }
            [data-testid="stMain"] [data-testid="stFileUploaderDropzone"] * {
                color: #dbe7f5 !important;
            }

            [data-testid="stMain"] [data-testid="stExpander"] summary,
            [data-testid="stMain"] [data-testid="stExpander"] summary * {
                color: #e8eef8 !important;
            }

            [data-testid="stMain"] [data-testid="stTabs"] button {
                color: #b8c7da !important;
            }
            [data-testid="stMain"] [data-testid="stTabs"] button[aria-selected="true"] {
                color: #7dd3fc !important;
                border-color: #38bdf8 !important;
            }

            [data-testid="stMain"] [data-testid="stAlert"] {
                background: #17243a !important;
                border: 1px solid #354761 !important;
                color: #e8eef8 !important;
            }
            [data-testid="stMain"] [data-testid="stAlert"] *,
            [data-testid="stMain"] [data-testid="stAlert"] p {
                color: #e8eef8 !important;
            }

            [data-testid="stMain"] [data-testid="stAlert"][kind="success"] {
                background: #123326 !important;
                border-color: #246447 !important;
            }
            [data-testid="stMain"] [data-testid="stAlert"][kind="success"] *,
            [data-testid="stMain"] [data-testid="stAlert"][kind="success"] p {
                color: #d1fae5 !important;
            }

            [data-testid="stMain"] div.stButton > button,
            [data-testid="stMain"] div.stDownloadButton > button {
                background: #17243a;
                color: #e8eef8 !important;
                border-color: #354761 !important;
            }
            [data-testid="stMain"] div.stButton > button[kind="primary"],
            [data-testid="stMain"] div.stDownloadButton > button[kind="primary"] {
                background: linear-gradient(110deg,#2563eb,#0e7490) !important;
                color: #ffffff !important;
                border-color: #2563eb !important;
            }

            [data-testid="stMain"] hr {
                border-color: #293950 !important;
            }

            [data-testid="stMain"] .aicr-hero-aside,
            [data-testid="stMain"] .aicr-empty-state {
                background: linear-gradient(130deg,#14243a,#1c2038) !important;
                border-color: #354761 !important;
            }
            [data-testid="stMain"] .aicr-status-row,
            [data-testid="stMain"] .aicr-editor-topbar,
            [data-testid="stMain"] .aicr-section-label,
            [data-testid="stMain"] .aicr-sidebar-footer {
                color: #9aa9bd !important;
            }
            [data-testid="stMain"] .aicr-editor-topbar strong {
                color: #e8eef8 !important;
            }
            [data-testid="stMain"] .aicr-pill {
                background: #17243a !important;
                border-color: #354761 !important;
                color: #dbe7f5 !important;
            }
            [data-testid="stMain"] .aicr-pill--verified {
                background: #123326 !important;
                border-color: #246447 !important;
                color: #a7f3d0 !important;
            }
            [data-testid="stMain"] .aicr-pill--failed {
                background: #3a1d29 !important;
                border-color: #713344 !important;
                color: #fecdd3 !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )


    # Target only the main Source code editor in dark mode.
    if dark:
        st.markdown(
            """
            <style>
            [data-testid="stMain"] textarea[aria-label="Source code"] {
                background: #111c2e !important;
                color: #e8eef8 !important;
                -webkit-text-fill-color: #e8eef8 !important;
                caret-color: #38bdf8 !important;
                border: 1px solid #405570 !important;
                color-scheme: dark !important;
            }
            [data-testid="stMain"] textarea[aria-label="Source code"]::placeholder {
                color: #9aa9bd !important;
                -webkit-text-fill-color: #9aa9bd !important;
                opacity: 1 !important;
            }
            [data-testid="stMain"] div[data-testid="stTextArea"]:has(textarea[aria-label="Source code"]) {
                background: #111c2e !important;
                border-radius: 10px !important;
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
        st.markdown(
            '<div class="aicr-section-label">WORKSPACE</div>',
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
    return page


def _navigation_key(page: str) -> str:
    return f"nav-{page.lower().replace(' ', '-')}"


def _render_dashboard(application: CodeReviewApplication) -> None:
    st.markdown(
        """
        <div style="
            padding: 28px 30px;
            border-radius: 16px;
            background: linear-gradient(120deg, #142b45, #245b78);
            color: white;
            margin-bottom: 22px;
        ">
            <div style="font-size:12px; letter-spacing:2px; opacity:.8;">
                AI CODE REVIEWER / DEVELOPER WORKSPACE
            </div>
            <div style="font-size:30px; font-weight:750; margin-top:10px;">
                Your Code. Reviewed Smarter.
            </div>
            <div style="font-size:14px; opacity:.85; margin-top:8px;">
                Analyze code quality, identify potential issues and improve
                your code with intelligent review tools.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    try:
        metrics = application.dashboard_metrics()
        records = application.history(limit=5)
    except (OSError, sqlite3.Error, ValueError):
        st.error("Saved review statistics are unavailable right now.")
        st.info("Your analysis features remain available from Code Analyzer.")
        return

    st.markdown("### Workspace Overview")
    metric_columns = st.columns(4)

    metric_data = [
        ("TOTAL REVIEWS", metrics["total_reviews"], "Saved code reviews"),
        ("BUG HYPOTHESES", metrics["potential_bugs"], "Advisory findings"),
        ("AVERAGE SCORE", f'{metrics["average_score"]:.1f}/100', "Code quality"),
        ("SUCCESSFUL RUNS", metrics["successful_executions"], "Execution results"),
    ]

    for column, (heading, value, description) in zip(metric_columns, metric_data, strict=True):
        with column:
            with st.container(border=True):
                st.caption(heading)
                st.markdown(
                    f'<div style="font-size:28px;font-weight:750;">{value}</div>',
                    unsafe_allow_html=True,
                )
                st.caption(description)

    # Static code metrics for the most recently reviewed source.
    if records:
        from src.improvements.metrics import analyze_metrics

        latest_report = records[0].report
        code_metrics = analyze_metrics(latest_report.source_code)

        st.markdown("### Code Health Snapshot")
        st.caption(
            "Static metrics from your latest saved review. "
            "These measurements do not execute your code."
        )

        if code_metrics["valid"]:
            health_columns = st.columns(5)
            health_data = [
                ("LINES", code_metrics["lines"]),
                ("FUNCTIONS", code_metrics["functions"]),
                ("CLASSES", code_metrics["classes"]),
                (
                    "AVG. COMPLEXITY",
                    code_metrics["average_cyclomatic_complexity"],
                ),
                (
                    "DOCSTRING COVERAGE",
                    f'{code_metrics["docstring_coverage_percent"]:.1f}%',
                ),
            ]

            for column, (label, value) in zip(
                health_columns, health_data, strict=True
            ):
                with column:
                    with st.container(border=True):
                        st.caption(label)
                        st.metric(label, value)

            concerns = []
            if code_metrics["long_functions"]:
                concerns.append(
                    f'{len(code_metrics["long_functions"])} function(s) '
                    "exceed 50 lines"
                )
            if code_metrics["high_complexity_functions"]:
                concerns.append(
                    f'{len(code_metrics["high_complexity_functions"])} '
                    "function(s) have complexity above 10"
                )
            if code_metrics["deeply_nested_functions"]:
                concerns.append(
                    f'{len(code_metrics["deeply_nested_functions"])} '
                    "function(s) have nesting depth above 4"
                )

            if concerns:
                st.warning(" ? ".join(concerns))
            else:
                st.success("No high-complexity or deeply nested functions detected.")
        else:
            st.warning("Code metrics could not be calculated for the latest source.")

    st.markdown("### Quick Actions")
    action_columns = st.columns(3)

    actions = [
        ("New Code Review", "Analyze a Python file or source code.", "Code Analyzer"),
        ("Review History", "Explore your previously saved reports.", "Review History"),
        ("Application Settings", "Configure your reviewer environment.", "Settings"),
    ]

    for column, (label, description, destination) in zip(action_columns, actions, strict=True):
        with column:
            with st.container(border=True):
                st.markdown(f"**{label}**")
                st.caption(description)
                if st.button(
                    f"Open {label}",
                    key=f"dashboard_action_{destination}",
                    width="stretch",
                    type="primary" if destination == "Code Analyzer" else "secondary",
                ):
                    st.session_state["pending_navigation"] = destination
                    st.rerun()

    st.markdown("### Recent Review Activity")

    if not records:
        with st.container(border=True):
            _render_empty_state(
                "Your review history starts here",
                "Submit a Python file to see review activity and quality metrics.",
            )
    else:
        st.dataframe(
            [
                {
                    "File": record.filename,
                    "Reviewed": record.created_at.strftime("%b %d, %Y | %H:%M"),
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

    st.markdown("### Review Workflow")
    workflow_columns = st.columns(3)
    workflow = [
        ("01 / ANALYZE", "Run static checks and inspect code quality."),
        ("02 / REVIEW", "Understand potential bugs and security concerns."),
        ("03 / IMPROVE", "Use actionable findings to improve your code."),
    ]

    for column, (heading, description) in zip(workflow_columns, workflow, strict=True):
        with column:
            with st.container(border=True):
                st.caption(heading)
                st.write(description)

    st.caption(
        "Static analysis works without Gemini or Docker configuration. "
        "AI suggestions and sandbox execution depend on their respective settings."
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
            help=(
                "Syntax checks are available for several languages when their optional "
                "compiler tools are installed. Python also has AST, Ruff, and Radon analysis."
            ),
        )
    with upload_col:
        upload = st.file_uploader(
            "Drop a source-code file here",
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
                disabled=(not config.docker_enabled or language != Language.PYTHON),
                help=(
                    "Currently available for Python only and only when DOCKER_ENABLED=true. "
                    "The sandbox disables networking, uses a read-only filesystem, drops Linux "
                    "capabilities, and applies resource limits. "
                    "There is no host-execution fallback."
                ),
            )
            st.caption(
                "Network disabled · read-only filesystem · no host fallback"
                if config.docker_enabled and language == Language.PYTHON
                else (
                    "Docker execution currently supports Python only."
                    if language != Language.PYTHON
                    else "Disabled by configuration; submitted code will not be executed."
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
    if st.button("Analyze code", type="primary", key="analyze_button"):
        try:
            with st.spinner("Running static analysis and preparing your reportÃ¢â‚¬Â¦"):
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
            "Enter a public repository URL, or provide a read-only "
            "GitHub token for a private repository. "
            f"Code download hota hai, execute nahi hota. Maximum "
            f"{config.github_max_files} files / "
            f"{config.github_max_total_source_bytes / (1024 * 1024):.0f} MB source."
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
                    source_files, stats = download_repository_sources(
                        repo_url, token, preserve_paths=True
                    )
                repository_analysis = analyze_repository(source_files)
                st.subheader("Repository Intelligence")
                metric_columns = st.columns(4)
                metric_columns[0].metric("Files scanned", repository_analysis.files_scanned)
                metric_columns[1].metric(
                    "Python files", repository_analysis.python_files_scanned
                )
                metric_columns[2].metric(
                    "Internal links", repository_analysis.dependency_count
                )
                metric_columns[3].metric(
                    "External libraries", len(repository_analysis.external_dependencies)
                )
                if repository_analysis.internal_dependencies:
                    st.markdown("**Internal file dependencies**")
                    st.dataframe(
                        [
                            {
                                "From": item.source_file,
                                "Imports": item.target_module,
                                "Target file": item.target_file,
                            }
                            for item in repository_analysis.internal_dependencies
                        ],
                        hide_index=True,
                        width="stretch",
                    )
                if repository_analysis.external_dependencies:
                    st.markdown("**External libraries detected**")
                    st.write(", ".join(repository_analysis.external_dependencies))
                if repository_analysis.unresolved_internal_imports:
                    st.warning(
                        f"{len(repository_analysis.unresolved_internal_imports)} "
                        "possible unresolved internal imports detected."
                    )
                    st.dataframe(
                        [
                            {
                                "File": item.source_file,
                                "Import": item.module,
                                "Line": item.line,
                            }
                            for item in repository_analysis.unresolved_internal_imports
                        ],
                        hide_index=True,
                        width="stretch",
                    )
                if repository_analysis.syntax_errors:
                    st.warning(
                        f"{len(repository_analysis.syntax_errors)} Python file(s) "
                        "could not be parsed for dependency mapping."
                    )
                    st.dataframe(
                        repository_analysis.syntax_errors,
                        hide_index=True,
                        width="stretch",
                    )
                st.caption(
                    "Dependency mapping currently analyzes Python imports only. "
                    "It parses source without importing or executing repository code."
                )
                st.info(
                    f"Included: {stats['included']} files · Skipped: {stats['skipped']} · "
                    f"Source size: {stats['bytes']:,} bytes"
                )
                completed = 0
                failures = 0
                progress = st.progress(0.0)
                for index, (repository_path, source) in enumerate(source_files, start=1):
                    try:
                        filename = Path(repository_path).name
                        outcome = application.review(
                            source,
                            filename=filename,
                            run_in_sandbox=False,
                            run_ai_review=False,
                        )
                        report = outcome.report
                        score = report.score
                        earned = getattr(score, "earned_points", 0.0)
                        maximum = getattr(score, "evaluated_max_points", 0.0)
                        st.markdown(
                            f"**{repository_path}** · {report.language.value.title()}"
                        )
                        st.caption(
                            f"Quality score: {earned:.1f}/{maximum:.1f} · "
                            f"History: {'saved' if outcome.saved_record else 'not saved'}"
                        )
                        with st.expander(f"View analysis: {repository_path}"):
                            _render_report(report)
                        completed += 1
                    except Exception as exc:  # isolate one bad file from the repository batch
                        failures += 1
                        st.warning(
                            f"{repository_path}: analysis failed ({type(exc).__name__})."
                        )
                    progress.progress(index / len(source_files))
                st.success(
                    f"Repository review finished: {completed} analyzed, {failures} failed. "
                    "Individual reports are saved in Review History when storage succeeds."
                )
            except GitHubRepositoryError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Repository analysis could not complete ({type(exc).__name__}).")


        st.divider()
        st.markdown("**Pull Request Review**")
        st.caption(
            "PR ke changed source files ka complete review. "
            "Code execute nahi hota; Docker sandbox disabled rahega."
        )
        pr_number = st.number_input(
            "Pull request number",
            min_value=1,
            value=1,
            step=1,
            key="github_pr_number",
        )
        use_gemini_pr_review = st.checkbox(
            "Enable Gemini AI review for this PR",
            value=False,
            disabled=not config.has_gemini_api_key,
            help="Optional AI review. Static analysis runs without Gemini.",
            key="github_pr_gemini_review",
        )

        if st.button("Review Pull Request", type="secondary", key="github_pr_review"):
            if not repo_url.strip():
                st.warning("Pehle GitHub repository URL enter karo.")
            else:
                try:
                    with st.spinner("Pull request source files download ho rahi hain..."):
                        pr_files, pr_stats = download_pull_request_sources(
                            repo_url, int(pr_number), token, config
                        )

                    if pr_stats.get("partial"):
                        raise GitHubRepositoryError(
                            "PR review stopped because GitHub did not provide "
                            "all changed source files. No partial review was started."
                        )

                    oversized_pr_files = [
                        repository_path
                        for repository_path, source in pr_files
                        if len(source.encode('utf-8')) > config.max_code_bytes
                    ]
                    if oversized_pr_files:
                        raise GitHubRepositoryError(
                            "PR review stopped because files exceed the review size limit: "
                            + ", ".join(oversized_pr_files[:10])
                        )

                    st.subheader("Pull Request Analysis")
                    st.caption(f"PR head commit: {pr_stats['head_sha']}")
                    st.info(
                        f"Downloaded: {pr_stats['included']} files ? "
                        f"Source: {pr_stats['bytes']:,} bytes"
                    )

                    omitted = list(pr_stats.get("omitted", []))
                    if omitted:
                        st.warning(f"{len(omitted)} file(s) downloader ne skip ki.")
                        with st.expander("View skipped PR files"):
                            for reason in omitted:
                                st.write(f"- {reason}")

                    completed = 0
                    failed = 0
                    oversized = 0
                    progress = st.progress(0.0)

                    for index, (repository_path, source) in enumerate(
                        pr_files, start=1
                    ):
                        source_size = len(source.encode("utf-8"))
                        if source_size > config.max_code_bytes:
                            oversized += 1
                            st.warning(
                                f"{repository_path}: skipped; file is "
                                f"{source_size:,} bytes, limit is "
                                f"{config.max_code_bytes:,} bytes."
                            )
                            progress.progress(index / len(pr_files))
                            continue

                        try:
                            outcome = application.review(
                                source,
                                filename=Path(repository_path).name,
                                run_in_sandbox=False,
                                run_ai_review=use_gemini_pr_review,
                            )
                            report = outcome.report
                            score = report.score
                            earned = getattr(score, "earned_points", 0.0)
                            maximum = getattr(score, "evaluated_max_points", 0.0)

                            st.markdown(
                                f"**{repository_path}** ? "
                                f"{report.language.value.title()}"
                            )
                            st.caption(
                                f"Quality score: {earned:.1f}/{maximum:.1f} ? "
                                f"Gemini: "
                                f"{'enabled' if use_gemini_pr_review else 'disabled'} ? "
                                f"History: "
                                f"{'saved' if outcome.saved_record else 'not saved'}"
                            )
                            with st.expander(f"View PR analysis: {repository_path}"):
                                _render_report(report)
                            completed += 1
                        except Exception as exc:
                            failed += 1
                            st.warning(
                                f"{repository_path}: analysis failed "
                                f"({type(exc).__name__})."
                            )

                        progress.progress(index / len(pr_files))

                    st.success(
                        f"PR review finished: {completed} analyzed, "
                        f"{failed} failed, {oversized} exceeded the review size limit. "
                        "No PR code was executed."
                    )

                except GitHubRepositoryError as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(
                        f"Pull request review could not complete "
                        f"({type(exc).__name__})."
                    )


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
            (
                "N/A"
                if score.evaluated_max_points <= 0
                else _display_score(
                    score.earned_points,
                    score.evaluated_max_points,
                )
            ),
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
            "Big-O is a language-neutral lexical heuristic for this language; it is not a full "
            "parser and is informational only. Radon maintainability metrics are Python-only. "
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


def _render_code_comparison() -> None:
    """Compare two source versions without modifying either one."""
    from src.improvements.comparison import compare_code

    st.markdown(
        '<div class="aicr-eyebrow">Developer tools ? source comparison</div>',
        unsafe_allow_html=True,
    )
    st.title("Code Comparison")
    st.caption(
        "Compare two versions of source code. This tool only displays "
        "differences; it never overwrites your files."
    )

    left, right = st.columns(2)

    with left:
        st.subheader("Original version")
        old_code = st.text_area(
            "Original source code",
            height=300,
            key="comparison_original_code",
        )

    with right:
        st.subheader("Updated version")
        new_code = st.text_area(
            "Updated source code",
            height=300,
            key="comparison_updated_code",
        )

    if st.button(
        "Compare Versions",
        type="primary",
        width="stretch",
        key="run_code_comparison",
    ):
        if not old_code.strip() and not new_code.strip():
            st.warning("Enter code in at least one version.")
            return

        result = compare_code(old_code, new_code)

        st.divider()
        st.subheader("Comparison Summary")

        metric_columns = st.columns(3)
        metric_columns[0].metric("Similarity", f'{result["similarity"]:.1f}%')
        metric_columns[1].metric("Lines Added", result["added"])
        metric_columns[2].metric("Lines Removed", result["removed"])

        st.caption(
            f'Original: {result["old_lines"]} lines ? '
            f'Updated: {result["new_lines"]} lines'
        )

        st.subheader("Line-by-line Difference")
        if result["diff"]:
            st.code(result["diff"], language="diff")
        else:
            st.success("Both code versions are identical.")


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
                "Score": (
                    "N/A"
                    if record.evaluated_max_points <= 0
                    else _display_score(
                        record.earned_points,
                        record.evaluated_max_points,
                    )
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
            (
                "N/A"
                if score.evaluated_max_points <= 0
                else _display_score(
                    score.earned_points,
                    score.evaluated_max_points,
                )
            ),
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
    tabs = st.tabs(
        [
            "Overview",
            "Universal analysis",
            "Complexity estimates",
            "Execution",
            "AI review",
        ]
    )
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
        bugs = report.bug_analysis
        st.subheader("Language-Specific Bug Checks")
        st.caption("Heuristic warnings require manual verification; they are not confirmed bugs.")
        severities = sorted({finding.severity.value for finding in bugs.findings})
        selected_severities = st.multiselect(
            "Filter bug findings by severity",
            severities,
            default=severities,
            key=f"bug-severity-{report.submission_id or report.created_at.isoformat()}",
        )
        visible_bugs = [f for f in bugs.findings if f.severity.value in selected_severities]
        if not visible_bugs:
            st.write("No findings match the selected severities.")
        for finding in visible_bugs:
            st.markdown(
                f"**{finding.severity.value.upper()} · {finding.rule_id} · line {finding.line}** — "
                f"{finding.title} ({finding.confidence} confidence)"
            )
            st.write(finding.description)
            st.code(finding.code_snippet)
            st.caption(f"Suggested fix: {finding.suggested_fix}")
        for limitation in bugs.limitations:
            st.caption(limitation)
    with tabs[1]:
        universal = report.universal_analysis or {}
        st.subheader("Cross-language structural analysis")
        st.caption(universal.get("coverage_note", "Heuristic analysis; verify findings manually."))
        metrics = universal.get("metrics", {})
        if metrics:
            st.json(metrics)
        st.markdown("#### Findings")
        findings = universal.get("findings", [])
        if not findings:
            st.success("No generic patterns detected. This does not prove the code is defect-free.")
        for finding in findings:
            severity = str(finding.get("severity", "info")).upper()
            finding_id = finding.get("id", "Finding")
            line_number = finding.get("line", "N/A")
            message = finding.get("message", "")
            st.warning(
                f"{severity} | {finding_id} | Line {line_number} | {message}"
            )
        st.markdown("#### Improvement opportunities")
        for recommendation in universal.get("recommendations", []):
            st.write(f"- {recommendation}")
        st.caption(universal.get("score_note", "No unsupported universal score is generated."))
    with tabs[2]:
        estimate = report.complexity_estimate
        st.subheader("Heuristic time and space estimates")
        st.caption(estimate.disclaimer)
        st.caption(
            ("These AST-based estimates are separate from Radon's metrics; "
             "Radon does not calculate Big-O.") if report.language.value == "python" else
            ("These language-neutral lexical estimates are separate from Radon's metrics; "
             "Radon does not calculate Big-O.")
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
    with tabs[3]:
        _render_execution(report)
    with tabs[4]:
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


def _display_score(earned: object, maximum: object) -> str:
    """Display unavailable score denominators as N/A, never as 0.0 / 0.0."""
    try:
        max_value = float(maximum)
        earned_value = float(earned)
    except (TypeError, ValueError):
        return "N/A"
    if max_value <= 0:
        return "N/A"
    return f"{earned_value:.1f} / {max_value:.1f}"


if __name__ == "__main__":
    main()



# AICR_PREMIUM_THEME_2026
st.markdown(
    """
    <style>
    :root {
        --aicr-bg: #080B14;
        --aicr-surface: #111827;
        --aicr-blue: #2563EB;
        --aicr-blue-light: #60A5FA;
        --aicr-lime: #B7F34A;
        --aicr-text: #F3F6FF;
        --aicr-muted: #A7B2C8;
        --aicr-border: rgba(148, 163, 184, 0.18);
    }

    .stApp {
        background:
            radial-gradient(ellipse at 10% 0%,
            rgba(37, 99, 235, 0.13), transparent 38%),
            var(--aicr-bg);
        color: var(--aicr-text);
    }

    [data-testid="stHeader"] {
        background: rgba(8, 11, 20, 0.88);
    }

    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0D1424, #080B14);
        border-right: 1px solid var(--aicr-border);
    }

    h1, h2, h3, h4 {
        color: var(--aicr-text) !important;
        letter-spacing: -0.035em;
    }

    p, label, li {
        color: var(--aicr-muted);
    }

    [data-testid="stMetric"] {
        background: linear-gradient(145deg, #172238, #101827);
        border: 1px solid var(--aicr-border);
        border-radius: 14px;
        padding: 18px 20px;
        transition: border-color 160ms ease, transform 160ms ease;
    }

    [data-testid="stMetric"]:hover {
        border-color: rgba(96, 165, 250, 0.65);
        transform: translateY(-2px);
    }

    [data-testid="stMetricValue"] {
        color: var(--aicr-text) !important;
        font-weight: 800;
    }

    [data-testid="stMetricLabel"] {
        color: var(--aicr-muted) !important;
    }

    .stButton > button,
    .stFormSubmitButton > button {
        background: linear-gradient(110deg, #2563EB, #1D4ED8);
        color: #FFFFFF;
        border: 1px solid rgba(96, 165, 250, 0.45);
        border-radius: 10px;
        min-height: 42px;
        font-weight: 700;
        transition: all 160ms ease;
    }

    .stButton > button:hover,
    .stFormSubmitButton > button:hover {
        background: linear-gradient(110deg, #3B82F6, #2563EB);
        border-color: var(--aicr-lime);
        color: #FFFFFF;
        transform: translateY(-1px);
    }

    .stTextInput input,
    .stTextArea textarea,
    .stNumberInput input,
    .stSelectbox div[data-baseweb="select"],
    .stMultiSelect div[data-baseweb="select"] {
        background: #111827;
        color: var(--aicr-text);
        border-color: var(--aicr-border);
        border-radius: 9px;
    }

    .stTextInput input:focus,
    .stTextArea textarea:focus {
        border-color: var(--aicr-blue-light);
        box-shadow: 0 0 0 1px var(--aicr-blue);
    }

    [data-testid="stTabs"] button[role="tab"] {
        color: var(--aicr-muted);
        font-weight: 650;
    }

    [data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
        color: var(--aicr-lime);
        border-bottom-color: var(--aicr-lime);
    }

    [data-testid="stExpander"] {
        background: rgba(17, 24, 39, 0.82);
        border: 1px solid var(--aicr-border);
        border-radius: 12px;
    }

    [data-testid="stAlert"] {
        border-radius: 10px;
    }

    [data-testid="stDataFrame"],
    [data-testid="stTable"] {
        border: 1px solid var(--aicr-border);
        border-radius: 10px;
        overflow: hidden;
    }

    [data-testid="stProgressBar"] > div > div {
        background: var(--aicr-lime);
    }

    hr {
        border-color: var(--aicr-border);
    }

    a {
        color: var(--aicr-blue-light);
    }

    a:hover {
        color: var(--aicr-lime);
    }

    ::selection {
        background: rgba(37, 99, 235, 0.45);
        color: #FFFFFF;
    }

    @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after {
            transition-duration: 0.01ms !important;
            animation-duration: 0.01ms !important;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


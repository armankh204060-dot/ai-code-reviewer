import ast
import re
import subprocess
import sys
from pathlib import Path

path = Path("app.py")
source = path.read_text(encoding="utf-8")

if "AICR_PREMIUM_THEME_V1" in source:
    print("Premium theme already installed.")
    raise SystemExit(0)

if "def main(" not in source:
    raise SystemExit("ERROR: main() nahi mila.")

theme = r'''
def _apply_premium_overrides(dark: bool = False) -> None:
    """Premium responsive theme for AI Code Reviewer."""
    bg = "#0b1220" if dark else "#f5f7fb"
    surface = "#111c2e" if dark else "#ffffff"
    soft = "#17243a" if dark else "#eef2f8"
    fg = "#e8eef8" if dark else "#172033"
    muted = "#9aa9bd" if dark else "#64748b"
    border = "#26364d" if dark else "#e2e8f0"
    accent = "#38bdf8" if dark else "#2563eb"

    st.markdown("""
    <style>
    /* AICR_PREMIUM_THEME_V1 */
    :root {
      --aicr-bg: """ + bg + """;
      --aicr-surface: """ + surface + """;
      --aicr-soft: """ + soft + """;
      --aicr-text: """ + fg + """;
      --aicr-muted: """ + muted + """;
      --aicr-border: """ + border + """;
      --aicr-accent: """ + accent + """;
    }
    .stApp { background:var(--aicr-bg); color:var(--aicr-text); }
    [data-testid="stHeader"] { background:transparent; }
    [data-testid="stSidebar"] {
      background:var(--aicr-surface);
      border-right:1px solid var(--aicr-border);
    }
    [data-testid="stMetric"] {
      background:var(--aicr-surface);
      border:1px solid var(--aicr-border);
      border-radius:16px;
      padding:18px 20px;
      transition:transform .22s ease, box-shadow .22s ease;
      animation:aicrFadeIn .45s ease both;
    }
    [data-testid="stMetric"]:hover {
      transform:translateY(-4px);
      box-shadow:0 12px 28px rgba(30,70,130,.12);
    }
    [data-testid="stVerticalBlockBorderWrapper"] {
      border-radius:16px;
      border-color:var(--aicr-border);
    }
    .stButton > button, .stDownloadButton > button {
      border-radius:11px;
      font-weight:650;
      transition:all .2s ease;
    }
    .stButton > button:hover, .stDownloadButton > button:hover {
      transform:translateY(-2px);
      box-shadow:0 7px 18px rgba(37,99,235,.18);
      border-color:var(--aicr-accent);
    }
    input, textarea, [data-baseweb="select"] > div {
      border-radius:10px !important;
    }
    h1,h2,h3 { letter-spacing:-.035em; }
    [data-testid="stDataFrame"], [data-testid="stTable"] {
      border:1px solid var(--aicr-border);
      border-radius:12px;
      overflow:hidden;
    }
    [data-testid="stExpander"] {
      border:1px solid var(--aicr-border);
      border-radius:12px;
    }
    [data-testid="stSidebar"] .stButton > button {
      text-align:left;
      border:1px solid transparent;
    }
    [data-testid="stSidebar"] .stButton > button:hover {
      background:var(--aicr-soft);
      border-color:var(--aicr-border);
    }
    @keyframes aicrFadeIn {
      from {opacity:0; transform:translateY(8px);}
      to {opacity:1; transform:translateY(0);}
    }
    @media (prefers-reduced-motion: reduce) {
      *,*::before,*::after {
        animation-duration:.01ms !important;
        transition-duration:.01ms !important;
      }
    }
    </style>
    """, unsafe_allow_html=True)


'''

# Insert theme function before main().
source = source.replace("def main(", theme + "def main(", 1)

# Find the actual sidebar assignment from this app.py.
pattern = r'(?m)^([ \t]*)page\s*=\s*_render_sidebar\(config\)[ \t]*$'
match = re.search(pattern, source)

if not match:
    raise SystemExit("ERROR: Sidebar assignment nahi mila. File write nahi hui.")

indent = match.group(1)
replacement = (
    match.group(0)
    + "\n"
    + indent + "with st.sidebar:\n"
    + indent + '    st.toggle("Dark mode", key="aicr_dark_mode")'
)
source = source[:match.start()] + replacement + source[match.end():]

# Add theme call after the existing theme function call.
if "_apply_theme()" in source:
    source = source.replace(
        "_apply_theme()",
        "_apply_theme()\n"
        '    _apply_premium_overrides(st.session_state.get("aicr_dark_mode", False))',
        1
    )
else:
    raise SystemExit("ERROR: Existing _apply_theme() call nahi mila. File write nahi hui.")

# Validate before saving.
ast.parse(source)
path.write_text(source, encoding="utf-8")
print("SUCCESS: Premium UI changes app.py mein apply ho gaye.")

checks = [
    ([sys.executable, "-m", "py_compile", "app.py"], "Python syntax"),
    ([sys.executable, "-m", "pytest", "-q"], "Tests"),
    ([sys.executable, "-m", "ruff", "check", "app.py"], "Ruff"),
]

failed = False
for command, label in checks:
    print(f"\n===== {label} =====")
    result = subprocess.run(command)
    if result.returncode:
        failed = True
        print(f"FAILED: {label}")
    else:
        print(f"PASSED: {label}")

if failed:
    print("\nSome checks failed. Output share karo.")
else:
    print("\nALL CHECKS PASSED.")
    print("Run: python -m streamlit run app.py")

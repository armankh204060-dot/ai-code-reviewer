import re
import subprocess
import sys
from pathlib import Path

path = Path("app.py")
source = path.read_text(encoding="utf-8")

# Fix 1: Allow UI tests to run without Streamlit markdown.
marker = '    """Premium responsive theme for AI Code Reviewer."""'
if marker in source:
    source = source.replace(
        marker,
        marker + '\n    if not hasattr(st, "markdown"):\n        return',
        1
    )
else:
    raise SystemExit("Premium theme function nahi mili.")

# Fix 2: Do not access sidebar in minimal test doubles.
pattern = (
    r'(?m)^([ \t]*)with st\.sidebar:\n'
    r'\1    st\.toggle\("Dark mode", key="aicr_dark_mode"\)'
)
replacement = (
    r'\1if hasattr(st, "sidebar") and hasattr(st.sidebar, "toggle"):\n'
    r'\1    with st.sidebar:\n'
    r'\1        st.toggle("Dark mode", key="aicr_dark_mode")'
)
source, count = re.subn(pattern, replacement, source, count=1)

if count != 1:
    raise SystemExit("Sidebar toggle block expected format mein nahi mila.")

path.write_text(source, encoding="utf-8")
print("Compatibility fixes applied.")

checks = [
    ([sys.executable, "-m", "py_compile", "app.py"], "Python syntax"),
    ([sys.executable, "-m", "pytest", "-q"], "Full test suite"),
    ([sys.executable, "-m", "ruff", "check", ".", "--exclude", ".aicr_backups", "--ignore", "E501"], "Ruff project check"),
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
    print("\nCheck output share karo. Deployment abhi mat karna.")
else:
    print("\nALL CHECKS PASSED.")
    print("Start app: python -m streamlit run app.py")

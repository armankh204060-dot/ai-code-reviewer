from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "security_audit.txt"

def run(command: list[str]) -> tuple[int, str]:
    try:
        result = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True,
            timeout=120, check=False, shell=False,
        )
        return result.returncode, (result.stdout + "\n" + result.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, f"{type(exc).__name__}: {exc}"

def main() -> int:
    findings = ["AI CODE REVIEWER - SECURITY AUDIT", "=" * 45]

    code, _ = run(["git", "check-ignore", ".env"])
    findings.append(
        "[PASS] .env is Git-ignored."
        if code == 0 else
        "[WARNING] .env is not confirmed as Git-ignored."
    )

    code, output = run(["git", "ls-files"])
    if code == 0:
        sensitive = {
            ".env", ".env.local", ".env.production",
            "credentials.json", "service-account.json",
        }
        tracked = {
            Path(line.strip()).name.lower()
            for line in output.splitlines() if line.strip()
        }
        exposed = sorted(sensitive & tracked)
        findings.append(
            "[FAIL] Sensitive filenames tracked: " + ", ".join(exposed)
            if exposed else
            "[PASS] No known sensitive filenames are tracked."
        )
    else:
        findings.append("[WARNING] Could not inspect Git tracking status.")

    for module, command in (
        ("pip_audit", [sys.executable, "-m", "pip_audit", "--strict"]),
        ("bandit", [sys.executable, "-m", "bandit", "-q", "-r", "src", "app.py"]),
    ):
        code, output = run(command)
        if code == 0:
            findings.append(f"[PASS] {module} completed without reported findings.")
        elif code == 127:
            findings.append(f"[SKIPPED] {module} unavailable or timed out.")
        else:
            findings.append(f"[WARNING] {module} reported findings or failed.")
            findings.append(output[:5000])

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(findings) + "\n", encoding="utf-8")
    print("\n".join(findings))
    print(f"\nReport saved: {REPORT}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

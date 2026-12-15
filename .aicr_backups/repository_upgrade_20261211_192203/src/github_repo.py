"""Safe, bounded GitHub repository source downloader for multi-file review."""
from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.request
import zipfile
from pathlib import PurePosixPath

_ALLOWED_EXTENSIONS = {
    ".py", ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".java",
    ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".sql", ".go",
    ".rs", ".php", ".rb", ".kt", ".swift", ".dart", ".r", ".sh",
    ".ps1", ".lua",
}
_SKIP_PARTS = {
    ".git", "node_modules", "venv", ".venv", "__pycache__", "dist",
    "build", "target", "vendor", ".next", ".idea", ".vscode",
}
_MAX_ARCHIVE_BYTES = 15 * 1024 * 1024
_MAX_TOTAL_SOURCE_BYTES = 3 * 1024 * 1024
_MAX_FILES = 20
_MAX_FILE_BYTES = 256 * 1024


class GitHubRepositoryError(ValueError):
    """Safe user-facing repository retrieval error."""


def parse_github_url(url: str) -> tuple[str, str]:
    match = re.fullmatch(
        r"https?://github\.com/([A-Za-z0-9_.-]{1,39})/([A-Za-z0-9_.-]{1,100})/?(?:\?.*)?",
        (url or "").strip(), re.IGNORECASE,
    )
    if not match:
        raise GitHubRepositoryError("Valid GitHub URL daalo: https://github.com/owner/repository")
    owner, repo = match.groups()
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not repo or repo in {".", ".."}:
        raise GitHubRepositoryError("Repository name valid nahi hai.")
    return owner, repo


def _request(url: str, token: str = "") -> bytes:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "AI-Code-Reviewer/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = response.read(_MAX_ARCHIVE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise GitHubRepositoryError(
                "Repository nahi mila, private hai, ya token ko access nahi hai."
            ) from exc
        if exc.code == 401 or exc.code == 403:
            raise GitHubRepositoryError(

                "GitHub access denied/rate limit. Private repo ke liye "
                "read-only Contents permission wala token do."

            ) from exc
        raise GitHubRepositoryError(f"GitHub request failed (HTTP {exc.code}).") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise GitHubRepositoryError("GitHub se connect nahi ho paya. Internet check karo.") from exc
    if len(data) > _MAX_ARCHIVE_BYTES:
        raise GitHubRepositoryError(
            "Repository archive 15 MB se bada hai; "
            "limit ke andar repo use karo."
        )
    return data


def download_repository_sources(
    url: str, token: str = ""
) -> tuple[list[tuple[str, str]], dict[str, int]]:
    """Return bounded UTF-8 source files; never extracts files to disk or executes code."""
    owner, repo = parse_github_url(url)
    api_base = f"https://api.github.com/repos/{owner}/{repo}"
    metadata = json.loads(_request(api_base, token).decode("utf-8"))
    branch = metadata.get("default_branch")
    if not isinstance(branch, str) or not branch:
        raise GitHubRepositoryError("Repository ka default branch nahi mila.")
    archive = _request(f"{api_base}/zipball/{branch}", token)
    files: list[tuple[str, str]] = []
    skipped = 0
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                path = PurePosixPath(info.filename)
                parts = path.parts[1:]  # Ignore GitHub's generated top-level folder.
                if not parts or any(part.lower() in _SKIP_PARTS for part in parts):
                    skipped += 1
                    continue
                if path.is_absolute() or ".." in parts or "\\" in info.filename:
                    skipped += 1
                    continue
                if path.suffix.lower() not in _ALLOWED_EXTENSIONS:
                    skipped += 1
                    continue
                if info.file_size <= 0 or info.file_size > _MAX_FILE_BYTES:
                    skipped += 1
                    continue
                if len(files) >= _MAX_FILES or total + info.file_size > _MAX_TOTAL_SOURCE_BYTES:
                    skipped += 1
                    continue
                try:
                    raw = zf.read(info)
                    source = raw.decode("utf-8")
                except (UnicodeDecodeError, RuntimeError, zipfile.BadZipFile):
                    skipped += 1
                    continue
                if "\x00" in source:
                    skipped += 1
                    continue
                relpath = "/".join(parts)
                # Existing review pipeline accepts a filename, not a repository path.
                safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", relpath.replace("/", "__"))[:100]
                if not safe_name or safe_name.startswith("."):
                    skipped += 1
                    continue
                files.append((safe_name, source))
                total += len(raw)
    except (zipfile.BadZipFile, OSError) as exc:
        raise GitHubRepositoryError("GitHub archive valid ZIP format mein nahi hai.") from exc
    if not files:
        raise GitHubRepositoryError("Repository mein supported source files nahi mile.")
    return files, {"included": len(files), "skipped": skipped, "bytes": total}

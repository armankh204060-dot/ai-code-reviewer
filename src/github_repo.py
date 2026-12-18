"""Safe, bounded GitHub repository source downloader using the Git Trees API."""
from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from pathlib import PurePosixPath

from src.config import AppConfig, load_config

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


class GitHubRepositoryError(ValueError):
    """Safe user-facing repository retrieval error."""


def parse_github_url(url: str) -> tuple[str, str]:
    match = re.fullmatch(
        r"https?://github\.com/([A-Za-z0-9_.-]{1,39})/([A-Za-z0-9_.-]{1,100})/?(?:\?.*)?",
        (url or "").strip(), re.IGNORECASE,
    )
    if not match:
        raise GitHubRepositoryError(
            "Valid GitHub URL daalo: https://github.com/owner/repository"
        )
    owner, repo = match.groups()
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not repo or repo in {".", ".."}:
        raise GitHubRepositoryError("Repository name valid nahi hai.")
    return owner, repo


def _validate_api_url(url: str) -> None:
    """Allow requests only to the official GitHub API over HTTPS."""
    try:
        parsed = urllib.parse.urlsplit(url)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname == "api.github.com"
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
            and not parsed.fragment
        )
    except ValueError:
        valid = False

    if not valid:
        raise GitHubRepositoryError(
            "GitHub API request rejected: only official HTTPS API URLs are allowed."
        )


def _request(url: str, token: str | None = None, max_bytes: int | None = None) -> bytes:
    _validate_api_url(url)
    limit = max_bytes or load_config().github_max_archive_bytes
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "AI-Code-Reviewer/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    clean_token = (token or "").strip()
    if clean_token:
        headers["Authorization"] = f"Bearer {clean_token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:  # nosec B310 - URL validated against official HTTPS GitHub API host
            data = response.read(limit + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise GitHubRepositoryError(
                "Repository nahi mila, private hai, ya token ko access nahi hai."
            ) from exc
        if exc.code in {401, 403, 429}:
            raise GitHubRepositoryError(
                "GitHub access denied/rate limit. Private repo ke liye "
                "read-only Contents permission wala token check karo."
            ) from exc
        raise GitHubRepositoryError(
            f"GitHub request failed (HTTP {exc.code})."
        ) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise GitHubRepositoryError(
            "GitHub se connect nahi ho paya. Internet check karo."
        ) from exc
    if len(data) > limit:
        raise GitHubRepositoryError(
            "GitHub response configured size limit se bada hai."
        )
    return data


def _json_request(url: str, token: str | None, max_bytes: int) -> dict:
    try:
        result = json.loads(_request(url, token, max_bytes).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GitHubRepositoryError("GitHub ka response valid JSON nahi hai.") from exc
    if not isinstance(result, dict):
        raise GitHubRepositoryError("GitHub ka response unexpected format mein hai.")
    return result


def _get_tree_entries(
    api_base: str, branch: str, token: str | None, max_bytes: int
) -> list[dict]:
    """Get a recursive tree; fall back to directory traversal if GitHub truncates it."""
    encoded_branch = urllib.parse.quote(branch, safe="")
    recursive_url = f"{api_base}/git/trees/{encoded_branch}?recursive=1"
    result = _json_request(recursive_url, token, max_bytes)

    if not result.get("truncated"):
        entries = result.get("tree", [])
        if not isinstance(entries, list):
            raise GitHubRepositoryError("GitHub tree response invalid hai.")
        return entries

    # Recursive Git Trees responses can be truncated on very large repositories.
    root_sha = result.get("sha")
    if not isinstance(root_sha, str) or not root_sha:
        raise GitHubRepositoryError("Large repository ka tree fallback unavailable hai.")

    pending = deque([("", root_sha)])
    visited: set[str] = set()
    entries: list[dict] = []
    visited_count = 0
    max_tree_nodes = 100_000

    while pending:
        prefix, tree_sha = pending.popleft()
        if tree_sha in visited:
            continue
        visited.add(tree_sha)

        url = f"{api_base}/git/trees/{urllib.parse.quote(tree_sha, safe='')}"
        directory_tree = _json_request(url, token, max_bytes)
        children = directory_tree.get("tree", [])
        if not isinstance(children, list):
            raise GitHubRepositoryError("GitHub directory tree invalid hai.")

        for item in children:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                continue
            visited_count += 1
            if visited_count > max_tree_nodes:
                raise GitHubRepositoryError(
                    "Repository tree bahut bada hai; safe traversal limit reached."
                )

            path = f"{prefix}/{item['path']}" if prefix else item["path"]
            entry = {**item, "path": path}
            if item.get("type") == "tree" and isinstance(item.get("sha"), str):
                pending.append((path, item["sha"]))
            else:
                entries.append(entry)

    return entries


def download_repository_sources(
    url: str,
    token: str | None = None,
    config: AppConfig | None = None,
    *,
    preserve_paths: bool = False,
) -> tuple[list[tuple[str, str]], dict[str, int]]:
    """Return bounded UTF-8 source files; never writes or executes repository code."""
    config = config or load_config()
    owner, repo = parse_github_url(url)
    api_base = f"https://api.github.com/repos/{owner}/{repo}"

    metadata = _json_request(api_base, token, min(config.github_max_archive_bytes, 1_048_576))
    branch = metadata.get("default_branch")
    if not isinstance(branch, str) or not branch:
        raise GitHubRepositoryError("Repository ka default branch nahi mila.")

    entries = _get_tree_entries(
        api_base, branch, token, config.github_max_archive_bytes
    )
    entries.sort(key=lambda item: str(item.get("path", "")).lower())

    files: list[tuple[str, str]] = []
    skipped = 0
    total = 0
    used_names: set[str] = set()

    for entry in entries:
        path_text = entry.get("path")
        if entry.get("type") != "blob" or not isinstance(path_text, str):
            skipped += 1
            continue

        path = PurePosixPath(path_text)
        parts = path.parts
        if (
            not parts
            or path.is_absolute()
            or ".." in parts
            or "\\" in path_text
            or any(part.lower() in _SKIP_PARTS for part in parts)
            or path.suffix.lower() not in _ALLOWED_EXTENSIONS
        ):
            skipped += 1
            continue

        size = entry.get("size")
        sha = entry.get("sha")
        if (
            not isinstance(size, int)
            or size <= 0
            or size > config.github_max_file_bytes
            or not isinstance(sha, str)
        ):
            skipped += 1
            continue

        if (
            len(files) >= config.github_max_files
            or total + size > config.github_max_total_source_bytes
        ):
            skipped += 1
            continue

        blob_url = f"{api_base}/git/blobs/{urllib.parse.quote(sha, safe='')}"
        blob = _json_request(
            blob_url, token, config.github_max_file_bytes * 2 + 8192
        )
        if blob.get("encoding") != "base64" or not isinstance(blob.get("content"), str):
            skipped += 1
            continue

        try:
            raw = base64.b64decode(blob["content"], validate=False)
            source = raw.decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            skipped += 1
            continue

        if not raw or len(raw) > config.github_max_file_bytes or "\x00" in source:
            skipped += 1
            continue

        safe_name = re.sub(
            r"[^A-Za-z0-9._-]", "_", path_text.replace("/", "__")
        )[:100]
        if not safe_name or safe_name.startswith(".") or safe_name in used_names:
            skipped += 1
            continue

        display_name = path_text if preserve_paths else safe_name
        files.append((display_name, source))
        used_names.add(safe_name)
        total += len(raw)

    if not files:
        raise GitHubRepositoryError("Repository mein supported source files nahi mile.")

    return files, {
        "included": len(files),
        "skipped": skipped,
        "bytes": total,
    }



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

_MAX_PULL_REQUEST_FILE_PAGES = 30

class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject redirects to prevent credentials being forwarded elsewhere."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHubRepositoryError(ValueError):
    """Safe user-facing repository retrieval error."""


def parse_github_url(url: str) -> tuple[str, str]:
    match = re.fullmatch(
        r"https?://github\.com/([A-Za-z0-9_.-]{1,39})/([A-Za-z0-9_.-]{1,100})/?(?:\?.*)?",
        (url or "").strip(), re.IGNORECASE,
    )
    if not match:
        raise GitHubRepositoryError(
            "Enter a valid GitHub URL, such as https://github.com/owner/repository."
        )
    owner, repo = match.groups()
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not repo or repo in {".", ".."}:
        raise GitHubRepositoryError("The repository name is invalid.")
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
        opener = urllib.request.build_opener(_NoRedirectHandler())
        with opener.open(request, timeout=20) as response:  # nosec B310 - URL validated against api.github.com
            data = response.read(limit + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise GitHubRepositoryError(
                "Repository not found. Check the owner and repository name, "
                "and confirm that you have access."
            ) from exc
        if exc.code in {401, 403, 429}:
            raise GitHubRepositoryError(
                "GitHub denied the request or the API rate limit was reached. "
                "For private repositories, check that the token has read-only Contents access."
            ) from exc
        raise GitHubRepositoryError(
            f"GitHub request failed (HTTP {exc.code})."
        ) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise GitHubRepositoryError(
            "Could not connect to GitHub. Check the network connection and try again."
        ) from exc
    if len(data) > limit:
        raise GitHubRepositoryError(
            "The GitHub response exceeds the configured size limit."
        )
    return data


def _json_request(url: str, token: str | None, max_bytes: int) -> dict:
    try:
        result = json.loads(_request(url, token, max_bytes).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GitHubRepositoryError("GitHub returned invalid JSON.") from exc
    if not isinstance(result, dict):
        raise GitHubRepositoryError("GitHub returned an unexpected response format.")
    return result


def _json_array_request(url: str, token: str | None, max_bytes: int) -> list:
    try:
        result = json.loads(_request(url, token, max_bytes).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GitHubRepositoryError("GitHub returned invalid JSON.") from exc
    if not isinstance(result, list):
        raise GitHubRepositoryError("GitHub PR files response was invalid.")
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
            raise GitHubRepositoryError("GitHub returned an invalid repository tree.")
        return entries

    # Recursive Git Trees responses can be truncated on very large repositories.
    root_sha = result.get("sha")
    if not isinstance(root_sha, str) or not root_sha:
        raise GitHubRepositoryError(
            "A safe tree traversal is unavailable for this large repository."
        )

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
            raise GitHubRepositoryError("GitHub returned an invalid directory tree.")

        for item in children:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                continue
            visited_count += 1
            if visited_count > max_tree_nodes:
                raise GitHubRepositoryError(
                    "The repository tree is too large; the safe traversal limit was reached."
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
        raise GitHubRepositoryError("The repository default branch was not found.")

    entries = _get_tree_entries(
        api_base, branch, token, config.github_max_archive_bytes
    )
    entries.sort(key=lambda item: str(item.get("path", "")).lower())

    files: list[tuple[str, str]] = []
    skipped = 0
    omitted: list[dict[str, str]] = []
    failed: list[dict[str, str]] = []
    total = 0
    used_names: set[str] = set()

    for entry in entries:
        path_text = entry.get("path")
        if entry.get("type") != "blob" or not isinstance(path_text, str):
            skipped += 1
            omitted.append({"path": str(path_text or "<unknown>"), "reason": "not a file blob"})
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
            omitted.append({"path": path_text, "reason": "unsupported path or file type"})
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
            omitted.append({"path": path_text, "reason": "invalid size or exceeds per-file limit"})
            continue

        if (
            len(files) >= config.github_max_files
            or total + size > config.github_max_total_source_bytes
        ):
            skipped += 1
            omitted.append({"path": path_text, "reason": "repository file or byte limit reached"})
            continue

        blob_url = f"{api_base}/git/blobs/{urllib.parse.quote(sha, safe='')}"
        try:
            blob = _json_request(
                blob_url, token, config.github_max_file_bytes * 2 + 8192
            )
        except GitHubRepositoryError as exc:
            failed.append({"path": path_text, "reason": str(exc)})
            continue
        if blob.get("encoding") != "base64" or not isinstance(blob.get("content"), str):
            skipped += 1
            omitted.append({"path": path_text, "reason": "unsupported GitHub blob encoding"})
            continue

        try:
            raw = base64.b64decode(blob["content"], validate=False)
            source = raw.decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            skipped += 1
            omitted.append({"path": path_text, "reason": "invalid base64 or non-UTF-8 source"})
            continue

        if not raw or len(raw) > config.github_max_file_bytes or "\x00" in source:
            skipped += 1
            omitted.append({"path": path_text, "reason": "empty, oversized, or binary source"})
            continue

        safe_name = re.sub(
            r"[^A-Za-z0-9._-]", "_", path_text.replace("/", "__")
        )[:100]
        if not safe_name or safe_name.startswith(".") or safe_name in used_names:
            skipped += 1
            omitted.append({"path": path_text, "reason": "unsafe or duplicate display path"})
            continue

        display_name = path_text if preserve_paths else safe_name
        files.append((display_name, source))
        used_names.add(safe_name)
        total += len(raw)

    if not files:
        raise GitHubRepositoryError("No supported source files were found in the repository.")

    return files, {
        "included": len(files),
        "skipped": skipped,
        "omitted": omitted,
        "failed": failed,
        "partial": bool(skipped or omitted or failed),
        "bytes": total,
    }


def download_pull_request_changes(
    url: str, number: int, token: str | None = None,
    config: AppConfig | None = None,
) -> tuple[list[tuple[str, str]], dict[str, object]]:
    """Fetch paginated, read-only PR file patches; report unavailable patches explicitly."""
    config = config or load_config()
    owner, repo = parse_github_url(url)
    if number < 1:
        raise GitHubRepositoryError("Pull request number must be positive.")
    base = f"https://api.github.com/repos/{owner}/{repo}/pulls/{number}/files"
    files: list[tuple[str, str]] = []
    omitted: list[dict[str, str]] = []
    page = 1
    total_bytes = 0
    while True:
        entries = _json_array_request(
            f"{base}?per_page=100&page={page}", token,
            config.github_max_archive_bytes,
        )
        if page > _MAX_PULL_REQUEST_FILE_PAGES:
            if entries:
                raise GitHubRepositoryError(
                    "Pull request patch pagination limit reached."
                )
            break
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("filename"), str):
                omitted.append({"path": "<unknown>", "reason": "invalid PR file entry"})
                continue
            path = entry["filename"]
            patch = entry.get("patch")
            if not isinstance(patch, str):
                omitted.append(
                    {"path": path, "reason": "GitHub omitted patch (binary or oversized diff)"}
                )
                continue
            size = len(patch.encode("utf-8"))
            if size > config.github_max_file_bytes:
                omitted.append({"path": path, "reason": "PR patch exceeds per-file limit"})
                continue
            if (
                len(files) >= config.github_max_files
                or total_bytes + size > config.github_max_total_source_bytes
            ):
                omitted.append({"path": path, "reason": "PR file or byte limit reached"})
                continue
            files.append((path, patch))
            total_bytes += size
        if len(entries) < 100:
            break
        page += 1
    if not files and omitted:
        raise GitHubRepositoryError("No reviewable PR patches were available.")
    return files, {"included": len(files), "omitted": omitted, "partial": bool(omitted)}



def download_pull_request_sources(
    url: str,
    number: int,
    token: str | None = None,
    config: AppConfig | None = None,
) -> tuple[list[tuple[str, str]], dict[str, object]]:
    """Download complete source files from a pull request's exact head commit."""
    config = config or load_config()

    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise GitHubRepositoryError("Pull request number must be a positive integer.")

    owner, repo = parse_github_url(url)
    base = f"https://api.github.com/repos/{owner}/{repo}"

    metadata = _json_request(
        f"{base}/pulls/{number}",
        token,
        config.github_max_archive_bytes,
    )
    head = metadata.get("head")
    head_sha = head.get("sha") if isinstance(head, dict) else None
    if not isinstance(head_sha, str) or not head_sha.strip():
        raise GitHubRepositoryError("Could not identify the pull request head commit.")

    files: list[tuple[str, str]] = []
    omitted: list[str] = []
    incomplete: list[str] = []
    total_bytes = 0
    candidate_count = 0
    page = 1

    while True:
        entries = _json_array_request(
            f"{base}/pulls/{number}/files?per_page=100&page={page}",
            token,
            config.github_max_archive_bytes,
        )

        # Page MAX+1 is a probe only: accept an empty page, reject extra files.
        if page > _MAX_PULL_REQUEST_FILE_PAGES:
            if entries:
                raise GitHubRepositoryError(
                    "Pull request is too large to review safely: "
                    "the file pagination limit was reached."
                )
            break

        for entry in entries:
            if not isinstance(entry, dict):
                omitted.append("Invalid PR file entry")
                incomplete.append("Unknown source file entry")
                continue

            filename = entry.get("filename")
            status = entry.get("status")
            blob_sha = entry.get("sha")

            if not isinstance(filename, str) or not filename:
                omitted.append("File with missing or invalid path")
                incomplete.append("Unknown source file path")
                continue

            if status == "removed":
                omitted.append(f"{filename}: deleted in pull request")
                continue

            path = PurePosixPath(filename)

            # Non-source files and ignored directories are not missing source code.
            if (
                path.suffix.lower() not in _ALLOWED_EXTENSIONS
                or any(part.lower() in _SKIP_PARTS for part in path.parts)
            ):
                omitted.append(f"{filename}: unsupported file type or ignored directory")
                continue

            # Unsafe paths with a supported source extension must fail closed.
            if (
                path.is_absolute()
                or "\\" in filename
                or ".." in path.parts
                or not path.parts
            ):
                omitted.append(f"{filename}: unsafe source path")
                incomplete.append(filename)
                continue

            candidate_count += 1
            if candidate_count > config.github_max_files:
                raise GitHubRepositoryError(
                    "Pull request exceeds the configured file limit. "
                    "No partial review was started."
                )

            if not isinstance(blob_sha, str) or not blob_sha.strip():
                omitted.append(f"{filename}: missing blob identifier")
                incomplete.append(filename)
                continue

            try:
                blob = _json_request(
                    f"{base}/git/blobs/{blob_sha}",
                    token,
                    config.github_max_archive_bytes,
                )
                encoded = blob.get("content")
                if blob.get("encoding") != "base64" or not isinstance(encoded, str):
                    raise ValueError("Unsupported Git blob encoding")

                raw = base64.b64decode("".join(encoded.split()), validate=True)
                if len(raw) > config.github_max_file_bytes:
                    raise GitHubRepositoryError(
                        f"Pull request contains an oversized file: {filename}. "
                        "No partial review was started."
                    )
                if total_bytes + len(raw) > config.github_max_total_source_bytes:
                    raise GitHubRepositoryError(
                        "Pull request exceeds the configured total source size limit. "
                        "No partial review was started."
                    )

                source = raw.decode("utf-8")
            except GitHubRepositoryError:
                raise
            except (ValueError, UnicodeDecodeError):
                omitted.append(f"{filename}: invalid or non-UTF-8 source")
                incomplete.append(filename)
                continue

            files.append((filename, source))
            total_bytes += len(raw)

        if len(entries) < 100:
            break
        page += 1

    if not files:
        raise GitHubRepositoryError(
            "No supported, readable source files were available in this pull request."
        )

    return files, {
        "head_sha": head_sha,
        "included": len(files),
        "omitted": omitted,
        "partial": bool(incomplete),
        "bytes": total_bytes,
    }

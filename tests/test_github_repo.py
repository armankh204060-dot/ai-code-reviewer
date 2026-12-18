import base64
import json

import pytest

from src import github_repo


def json_bytes(data):
    return json.dumps(data).encode("utf-8")


def blob_bytes(source):
    return json_bytes({
        "encoding": "base64",
        "content": base64.b64encode(source.encode("utf-8")).decode("ascii"),
    })


def test_parse_valid_github_url():
    assert github_repo.parse_github_url(
        "https://github.com/owner/repo"
    ) == ("owner", "repo")


def test_reject_invalid_github_url():
    with pytest.raises(github_repo.GitHubRepositoryError):
        github_repo.parse_github_url("https://example.com/owner/repo")


def test_download_only_supported_source_files(monkeypatch):
    base = "https://api.github.com/repos/owner/repo"

    tree = {
        "sha": "root",
        "truncated": False,
        "tree": [
            {"path": "main.py", "type": "blob", "sha": "sha-main", "size": 14},
            {"path": "README.md", "type": "blob", "sha": "sha-readme", "size": 6},
            {"path": "src/app.js", "type": "blob", "sha": "sha-app", "size": 20},
        ],
    }

    def fake_request(url, token="", max_bytes=None):
        if url == base:
            return json_bytes({"default_branch": "main"})
        if url == f"{base}/git/trees/main?recursive=1":
            return json_bytes(tree)
        if url == f"{base}/git/blobs/sha-main":
            return blob_bytes("print('hello')")
        if url == f"{base}/git/blobs/sha-app":
            return blob_bytes("console.log('hello')")
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(github_repo, "_request", fake_request)

    files, stats = github_repo.download_repository_sources(
        "https://github.com/owner/repo"
    )

    assert len(files) == 2
    assert {name for name, _ in files} == {
        "main.py",
        "src__app.js",
    }
    assert stats["included"] == 2
    assert stats["skipped"] == 1
    assert stats["bytes"] > 0


def test_reject_repository_without_supported_source(monkeypatch):
    base = "https://api.github.com/repos/owner/repo"

    tree = {
        "sha": "root",
        "truncated": False,
        "tree": [
            {"path": "README.md", "type": "blob", "sha": "sha-readme", "size": 6},
        ],
    }

    def fake_request(url, token="", max_bytes=None):
        if url == base:
            return json_bytes({"default_branch": "main"})
        if url == f"{base}/git/trees/main?recursive=1":
            return json_bytes(tree)
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(github_repo, "_request", fake_request)

    with pytest.raises(github_repo.GitHubRepositoryError):
        github_repo.download_repository_sources(
            "https://github.com/owner/repo"
        )


def test_truncated_tree_uses_directory_fallback(monkeypatch):
    base = "https://api.github.com/repos/owner/repo"

    def fake_request(url, token="", max_bytes=None):
        if url == base:
            return json_bytes({"default_branch": "main"})

        if url == f"{base}/git/trees/main?recursive=1":
            return json_bytes({"sha": "root", "truncated": True, "tree": []})

        if url == f"{base}/git/trees/root":
            return json_bytes({
                "tree": [
                    {"path": "main.py", "type": "blob", "sha": "sha-main", "size": 14},
                    {"path": "src", "type": "tree", "sha": "sha-src"},
                ]
            })

        if url == f"{base}/git/trees/sha-src":
            return json_bytes({
                "tree": [
                    {"path": "app.py", "type": "blob", "sha": "sha-app", "size": 14},
                ]
            })

        if url == f"{base}/git/blobs/sha-main":
            return blob_bytes("print('main')")

        if url == f"{base}/git/blobs/sha-app":
            return blob_bytes("print('app')")

        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(github_repo, "_request", fake_request)

    files, stats = github_repo.download_repository_sources(
        "https://github.com/owner/repo"
    )

    assert len(files) == 2
    assert stats["included"] == 2
    assert {name for name, _ in files} == {
        "main.py",
        "src__app.py",
    }

def test_download_pull_request_sources_uses_head_commit_blobs(monkeypatch):
    base = "https://api.github.com/repos/owner/repo"
    requested = []

    def fake_json_request(url, token, max_bytes):
        requested.append(url)
        if url == f"{base}/pulls/7":
            return {"head": {"sha": "head-commit"}}
        if url == f"{base}/git/blobs/blob-main":
            return {
                "encoding": "base64",
                "content": base64.b64encode(
                    b"def answer():\n    return 42\n"
                ).decode("ascii"),
            }
        raise AssertionError(f"Unexpected URL: {url}")

    def fake_array_request(url, token, max_bytes):
        assert url == f"{base}/pulls/7/files?per_page=100&page=1"
        return [
            {"filename": "src/main.py", "status": "modified", "sha": "blob-main"},
            {"filename": "src/old.py", "status": "removed", "sha": "blob-old"},
            {"filename": "README.md", "status": "modified", "sha": "blob-readme"},
        ]

    monkeypatch.setattr(github_repo, "_json_request", fake_json_request)
    monkeypatch.setattr(github_repo, "_json_array_request", fake_array_request)

    files, stats = github_repo.download_pull_request_sources(
        "https://github.com/owner/repo", 7
    )

    assert files == [("src/main.py", "def answer():\n    return 42\n")]
    assert stats["included"] == 1
    assert stats["partial"] is False
    assert any("deleted in pull request" in item for item in stats["omitted"])
    assert any("README.md" in item for item in stats["omitted"])
    assert any("blob-main" in url for url in requested)


def test_download_pull_request_sources_rejects_invalid_number():
    with pytest.raises(github_repo.GitHubRepositoryError):
        github_repo.download_pull_request_sources(
            "https://github.com/owner/repo", 0
        )



def test_download_pull_request_sources_enforces_file_limit(monkeypatch):
    base = "https://api.github.com/repos/owner/repo"

    def fake_json_request(url, token, max_bytes):
        if url == f"{base}/pulls/8":
            return {"head": {"sha": "head-commit"}}
        if url == f"{base}/git/blobs/blob-one":
            return {
                "encoding": "base64",
                "content": base64.b64encode(b"print(1)\\n").decode("ascii"),
            }
        raise AssertionError(f"Unexpected URL: {url}")

    def fake_array_request(url, token, max_bytes):
        return [
            {"filename": "one.py", "status": "modified", "sha": "blob-one"},
            {"filename": "two.py", "status": "modified", "sha": "blob-two"},
        ]

    monkeypatch.setattr(github_repo, "_json_request", fake_json_request)
    monkeypatch.setattr(github_repo, "_json_array_request", fake_array_request)

    from src.config import AppConfig

    config = AppConfig(github_max_files=1)
    with pytest.raises(
        github_repo.GitHubRepositoryError,
        match="configured file limit",
    ):
        github_repo.download_pull_request_sources(
            "https://github.com/owner/repo", 8, config=config
        )


def test_download_pull_request_sources_accepts_exact_page_limit(monkeypatch):
    base = "https://api.github.com/repos/owner/repo"
    monkeypatch.setattr(github_repo, "_MAX_PULL_REQUEST_FILE_PAGES", 1)

    entry = {"filename": "src/main.py", "status": "modified", "sha": "blob"}
    encoded = base64.b64encode(b"print(1)\n").decode("ascii")

    def fake_json_request(url, token, max_bytes):
        if url == f"{base}/pulls/9":
            return {"head": {"sha": "head-commit"}}
        if url == f"{base}/git/blobs/blob":
            return {"encoding": "base64", "content": encoded}
        raise AssertionError(f"Unexpected URL: {url}")

    def fake_array_request(url, token, max_bytes):
        if url.endswith("page=1"):
            return [entry.copy() for _ in range(100)]
        if url.endswith("page=2"):
            return []
        raise AssertionError(f"Unexpected page URL: {url}")

    monkeypatch.setattr(github_repo, "_json_request", fake_json_request)
    monkeypatch.setattr(github_repo, "_json_array_request", fake_array_request)

    from src.config import AppConfig

    files, stats = github_repo.download_pull_request_sources(
        "https://github.com/owner/repo",
        9,
        config=AppConfig(github_max_files=200),
    )

    assert len(files) == 100
    assert stats["partial"] is False


def test_download_pull_request_sources_rejects_files_beyond_page_limit(monkeypatch):
    base = "https://api.github.com/repos/owner/repo"
    monkeypatch.setattr(github_repo, "_MAX_PULL_REQUEST_FILE_PAGES", 1)

    entry = {"filename": "src/main.py", "status": "modified", "sha": "blob"}
    encoded = base64.b64encode(b"print(1)\n").decode("ascii")

    def fake_json_request(url, token, max_bytes):
        if url == f"{base}/pulls/10":
            return {"head": {"sha": "head-commit"}}
        if url == f"{base}/git/blobs/blob":
            return {"encoding": "base64", "content": encoded}
        raise AssertionError(f"Unexpected URL: {url}")

    def fake_array_request(url, token, max_bytes):
        if url.endswith("page=1"):
            return [entry.copy() for _ in range(100)]
        if url.endswith("page=2"):
            return [entry.copy()]
        raise AssertionError(f"Unexpected page URL: {url}")

    monkeypatch.setattr(github_repo, "_json_request", fake_json_request)
    monkeypatch.setattr(github_repo, "_json_array_request", fake_array_request)

    from src.config import AppConfig

    with pytest.raises(github_repo.GitHubRepositoryError, match="pagination limit"):
        github_repo.download_pull_request_sources(
            "https://github.com/owner/repo",
            10,
            config=AppConfig(github_max_files=200),
        )

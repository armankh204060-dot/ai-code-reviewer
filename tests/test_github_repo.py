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

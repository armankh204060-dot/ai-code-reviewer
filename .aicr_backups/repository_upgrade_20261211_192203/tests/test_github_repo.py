import io
import json
import zipfile

import pytest

from src import github_repo


def make_archive(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr("owner-repo-main/" + name, content)
    return buffer.getvalue()


def test_parse_valid_github_url():
    assert github_repo.parse_github_url(
        "https://github.com/owner/repo"
    ) == ("owner", "repo")


def test_reject_invalid_github_url():
    with pytest.raises(github_repo.GitHubRepositoryError):
        github_repo.parse_github_url("https://example.com/owner/repo")


def test_download_only_supported_source_files(monkeypatch):
    archive = make_archive({
        "main.py": "print('hello')",
        "README.md": "# Demo",
        "src/app.js": "console.log('hello')",
    })

    def fake_request(url, token=""):
        if url == "https://api.github.com/repos/owner/repo":
            return json.dumps({"default_branch": "main"}).encode()
        return archive

    monkeypatch.setattr(github_repo, "_request", fake_request)

    files, stats = github_repo.download_repository_sources(
        "https://github.com/owner/repo"
    )

    assert len(files) == 2
    assert stats["included"] == 2
    assert stats["skipped"] == 1
    assert stats["bytes"] > 0


def test_reject_repository_without_supported_source(monkeypatch):
    archive = make_archive({"README.md": "# Documentation"})

    def fake_request(url, token=""):
        if url == "https://api.github.com/repos/owner/repo":
            return json.dumps({"default_branch": "main"}).encode()
        return archive

    monkeypatch.setattr(github_repo, "_request", fake_request)

    with pytest.raises(github_repo.GitHubRepositoryError):
        github_repo.download_repository_sources(
            "https://github.com/owner/repo"
        )

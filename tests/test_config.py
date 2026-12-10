"""Unit tests for environment configuration loading and safety defaults."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.config import AppConfig, load_config


def test_default_config_is_fail_closed_and_masks_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Docker must be disabled by default and API key must never appear in repr or safe_dict."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("DOCKER_ENABLED", raising=False)
    monkeypatch.delenv("SANDBOX_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("SANDBOX_PIDS_LIMIT", raising=False)
    monkeypatch.delenv("SANDBOX_OUTPUT_BYTES", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_TIMEOUT_SECONDS", raising=False)
    monkeypatch.chdir(tmp_path)

    cfg = load_config()

    assert cfg.docker_enabled is False
    assert cfg.gemini_api_key is None
    assert cfg.has_gemini_api_key is False
    assert cfg.gemini_model == "gemini-3.5-flash-lite"
    assert cfg.gemini_timeout_seconds == 30
    assert cfg.sandbox_timeout_seconds == 15
    assert cfg.docker_image == "ai-code-reviewer-sandbox:0.1.0"
    assert cfg.sandbox_memory_limit == "128m"
    assert cfg.sandbox_cpu_limit == 0.5
    assert cfg.sandbox_pids_limit == 32
    assert cfg.sandbox_output_bytes == 65_536
    assert cfg.safe_dict()["has_gemini_api_key"] is False
    assert "gemini_api_key" not in cfg.safe_dict()


def test_sandbox_timeout_allows_60_seconds_but_not_more() -> None:
    assert AppConfig(sandbox_timeout_seconds=60).sandbox_timeout_seconds == 60

    with pytest.raises(ValueError):
        AppConfig(sandbox_timeout_seconds=61)


def test_load_config_reads_env_file_without_exposing_key_in_repr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Configuration should load from .env file and keep secrets out of repr/safe_dict."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("DOCKER_ENABLED", raising=False)
    monkeypatch.delenv("DOCKER_IMAGE", raising=False)
    monkeypatch.delenv("APP_DB_PATH", raising=False)
    monkeypatch.delenv("SANDBOX_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("SANDBOX_MEMORY_LIMIT", raising=False)
    monkeypatch.delenv("SANDBOX_CPU_LIMIT", raising=False)
    monkeypatch.delenv("SANDBOX_PIDS_LIMIT", raising=False)
    monkeypatch.delenv("SANDBOX_OUTPUT_BYTES", raising=False)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "GEMINI_API_KEY=test-secret-value\n"
        "GEMINI_MODEL=gemini-2.5-pro\n"
        "GEMINI_TIMEOUT_SECONDS=45\n"
        "DOCKER_ENABLED=true\n"
        "SANDBOX_TIMEOUT_SECONDS=10\n"
        "SANDBOX_MEMORY_LIMIT=256M\n"
        "SANDBOX_PIDS_LIMIT=24\n"
        "SANDBOX_OUTPUT_BYTES=4096\n",
        encoding="utf-8",
    )

    cfg = load_config(env_file=env_file, override=True)

    assert cfg.has_gemini_api_key is True
    assert cfg.gemini_model == "gemini-2.5-pro"
    assert cfg.gemini_timeout_seconds == 45
    assert cfg.docker_enabled is True
    assert cfg.sandbox_timeout_seconds == 10
    assert cfg.sandbox_memory_limit == "256m"
    assert cfg.sandbox_pids_limit == 24
    assert cfg.sandbox_output_bytes == 4096
    assert "test-secret-value" not in repr(cfg)
    assert "test-secret-value" not in str(cfg.safe_dict())


def test_invalid_memory_limit_raises_value_error() -> None:
    """Malformed Docker memory strings must be rejected."""
    with pytest.raises(ValueError, match="sandbox_memory_limit"):
        AppConfig(sandbox_memory_limit="invalid")

    with pytest.raises(ValueError, match="cannot exceed 1g"):
        AppConfig(sandbox_memory_limit="2g")


def test_invalid_env_boolean_raises_value_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Non-boolean DOCKER_ENABLED string should fail loudly."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DOCKER_ENABLED", "maybe")

    with pytest.raises(ValueError, match="DOCKER_ENABLED"):
        load_config()

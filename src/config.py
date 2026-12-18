
"""Application configuration loaded safely from environment variables."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, field_validator

_MEMORY_PATTERN = re.compile(r"^[1-9][0-9]*[kmgKMG]$")
_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}
_MAX_SANDBOX_MEMORY_BYTES = 1_073_741_824


def _parse_bool(raw: str | None, default: bool, name: str) -> bool:
    """Parse a boolean environment variable strictly."""
    if raw is None or raw.strip() == "":
        return default
    normalized = raw.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False
    raise ValueError(f"Invalid boolean value for {name}: {raw!r}")


def _parse_int(raw: str | None, default: int, name: str) -> int:
    """Parse an integer environment variable with a clear error message."""
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid integer value for {name}: {raw!r}") from exc


def _parse_float(raw: str | None, default: float, name: str) -> float:
    """Parse a floating-point environment variable with a clear error message."""
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid numeric value for {name}: {raw!r}") from exc


class AppConfig(BaseModel):
    """Immutable runtime settings for AI Code Reviewer and Analyzer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    gemini_api_key: str | None = Field(default=None, repr=False)
    gemini_model: str = Field(default="gemini-3.5-flash-lite", min_length=1)
    gemini_timeout_seconds: int = Field(default=30, ge=1, le=300)
    gemini_chunk_bytes: int = Field(default=32_768, ge=1_024, le=65_536)
    gemini_max_attempts: int = Field(default=3, ge=1, le=5)
    gemini_retry_base_seconds: float = Field(default=0.25, ge=0.0, le=5.0)
    app_db_path: Path = Field(default=Path("data/reviews.db"))

    # Fail-closed default: Docker execution stays disabled unless explicitly enabled.
    docker_enabled: bool = Field(default=False)
    docker_image: str = Field(default="ai-code-reviewer-sandbox:0.1.0", min_length=1)
    sandbox_timeout_seconds: int = Field(default=15, ge=1, le=60)
    sandbox_memory_limit: str = Field(default="128m")
    sandbox_cpu_limit: float = Field(default=0.5, gt=0.0, le=4.0)
    sandbox_pids_limit: int = Field(default=32, ge=1, le=128)
    sandbox_output_bytes: int = Field(default=65_536, ge=1_024, le=1_048_576)

    max_code_bytes: int = Field(default=65_536, ge=1_024, le=1_048_576)
    max_tests_bytes: int = Field(default=65_536, ge=1_024, le=1_048_576)

    github_max_files: int = Field(default=200, ge=1, le=1000)
    github_max_total_source_bytes: int = Field(default=10_485_760, ge=1_048_576, le=52_428_800)
    github_max_file_bytes: int = Field(default=524_288, ge=1_024, le=2_097_152)
    github_max_archive_bytes: int = Field(default=52_428_800, ge=1_048_576, le=104_857_600)

    @field_validator("sandbox_memory_limit")
    @classmethod
    def validate_memory_limit(cls, value: str) -> str:
        """Validate Docker memory syntax and cap the limit at 1 GiB."""
        cleaned = value.strip()
        if not _MEMORY_PATTERN.fullmatch(cleaned):
            raise ValueError(
                "sandbox_memory_limit must match '<number><k|m|g>' (for example '128m')."
            )
        unit = cleaned[-1].lower()
        multiplier = {"k": 1_024, "m": 1_048_576, "g": 1_073_741_824}[unit]
        if int(cleaned[:-1]) * multiplier > _MAX_SANDBOX_MEMORY_BYTES:
            raise ValueError("sandbox_memory_limit cannot exceed 1g.")
        return cleaned.lower()

    @field_validator("gemini_model", "docker_image")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        """Ensure string identifiers are not blank whitespace."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Setting cannot be blank whitespace.")
        return cleaned

    @property
    def has_gemini_api_key(self) -> bool:
        """Return True when a non-empty Gemini API key is configured."""
        return bool(self.gemini_api_key and self.gemini_api_key.strip())

    def safe_dict(self) -> dict[str, Any]:
        """Return configuration details safe for UI display or logging (no secrets)."""
        return {
            "has_gemini_api_key": self.has_gemini_api_key,
            "gemini_model": self.gemini_model,
            "gemini_timeout_seconds": self.gemini_timeout_seconds,
            "gemini_chunk_bytes": self.gemini_chunk_bytes,
            "app_db_path": str(self.app_db_path),
            "docker_enabled": self.docker_enabled,
            "docker_image": self.docker_image,
            "sandbox_timeout_seconds": self.sandbox_timeout_seconds,
            "sandbox_memory_limit": self.sandbox_memory_limit,
            "sandbox_cpu_limit": self.sandbox_cpu_limit,
            "sandbox_pids_limit": self.sandbox_pids_limit,
            "sandbox_output_bytes": self.sandbox_output_bytes,
            "max_code_bytes": self.max_code_bytes,
            "max_tests_bytes": self.max_tests_bytes,
            "github_max_files": self.github_max_files,
            "github_max_total_source_bytes": self.github_max_total_source_bytes,
            "github_max_file_bytes": self.github_max_file_bytes,
            "github_max_archive_bytes": self.github_max_archive_bytes,
        }


def load_config(env_file: Path | str | None = None, *, override: bool = False) -> AppConfig:
    """Load application configuration from optional .env file and process environment."""
    if env_file is not None:
        env_path = Path(env_file)
        if env_path.is_file():
            load_dotenv(dotenv_path=env_path, override=override)
    else:
        default_env = Path(".env")
        if default_env.is_file():
            load_dotenv(dotenv_path=default_env, override=override)

    raw_api_key = os.getenv("GEMINI_API_KEY")
    api_key = raw_api_key.strip() if raw_api_key and raw_api_key.strip() else None

    raw_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    raw_db_path = os.getenv("APP_DB_PATH", "data/reviews.db").strip() or "data/reviews.db"

    return AppConfig(
        gemini_api_key=api_key,
        gemini_model=raw_model,
        gemini_timeout_seconds=_parse_int(
            os.getenv("GEMINI_TIMEOUT_SECONDS"), 30, "GEMINI_TIMEOUT_SECONDS"
        ),
        gemini_chunk_bytes=_parse_int(
            os.getenv("GEMINI_CHUNK_BYTES"), 32_768, "GEMINI_CHUNK_BYTES"
        ),
        gemini_max_attempts=_parse_int(
            os.getenv("GEMINI_MAX_ATTEMPTS"), 3, "GEMINI_MAX_ATTEMPTS"
        ),
        gemini_retry_base_seconds=_parse_float(
            os.getenv("GEMINI_RETRY_BASE_SECONDS"), 0.25,
            "GEMINI_RETRY_BASE_SECONDS"
        ),
        app_db_path=Path(raw_db_path),
        docker_enabled=_parse_bool(os.getenv("DOCKER_ENABLED"), False, "DOCKER_ENABLED"),
        docker_image=os.getenv("DOCKER_IMAGE", "ai-code-reviewer-sandbox:0.1.0"),
        sandbox_timeout_seconds=_parse_int(
            os.getenv("SANDBOX_TIMEOUT_SECONDS"), 15, "SANDBOX_TIMEOUT_SECONDS"
        ),
        sandbox_memory_limit=os.getenv("SANDBOX_MEMORY_LIMIT", "128m"),
        sandbox_cpu_limit=_parse_float(os.getenv("SANDBOX_CPU_LIMIT"), 0.5, "SANDBOX_CPU_LIMIT"),
        sandbox_pids_limit=_parse_int(os.getenv("SANDBOX_PIDS_LIMIT"), 32, "SANDBOX_PIDS_LIMIT"),
        sandbox_output_bytes=_parse_int(
            os.getenv("SANDBOX_OUTPUT_BYTES"), 65_536, "SANDBOX_OUTPUT_BYTES"
        ),
        max_code_bytes=_parse_int(os.getenv("MAX_CODE_BYTES"), 65_536, "MAX_CODE_BYTES"),
        max_tests_bytes=_parse_int(os.getenv("MAX_TESTS_BYTES"), 65_536, "MAX_TESTS_BYTES"),
        github_max_files=_parse_int(os.getenv("GITHUB_MAX_FILES"), 200, "GITHUB_MAX_FILES"),
        github_max_total_source_bytes=_parse_int(
            os.getenv("GITHUB_MAX_TOTAL_SOURCE_BYTES"), 10_485_760,
            "GITHUB_MAX_TOTAL_SOURCE_BYTES"
        ),
        github_max_file_bytes=_parse_int(
            os.getenv("GITHUB_MAX_FILE_BYTES"), 524_288, "GITHUB_MAX_FILE_BYTES"
        ),
        github_max_archive_bytes=_parse_int(
            os.getenv("GITHUB_MAX_ARCHIVE_BYTES"), 52_428_800,
            "GITHUB_MAX_ARCHIVE_BYTES"
        ),
    )

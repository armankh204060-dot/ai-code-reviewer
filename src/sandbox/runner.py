"""Fail-closed Docker execution for untrusted Python submissions and tests."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
from typing import BinaryIO
from uuid import uuid4

from src.config import AppConfig
from src.models import (
    DockerCommandDiagnostics,
    ExecutionResult,
    MetricStatus,
    SubmissionInput,
)
from src.validators import InputValidationError, validate_submission

_START_MARKER_PREFIX = "__AICR_START_"
_RESULT_MARKER_PREFIX = "__AICR_RESULT_"
_DOCKER_DIAGNOSTIC_MAX_BYTES = 4_096
_DOCKER_STARTUP_TIMEOUT_SECONDS = 60.0
_DOCKER_CLEANUP_TIMEOUT_SECONDS = 10.0
_PROCESS_WAIT_POLL_SECONDS = 0.1
_TEST_SUMMARY_RE = re.compile(
    r"\b(\d+)\s+(passed|failed|errors?|skipped|xfailed|xpassed)\b"
)
_SUMMARY_DURATION_RE = re.compile(r"\bin\s+[\d:.]+s?\s*$")
_ANSI_ESCAPE_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
_AUTHORIZATION_HEADER_RE = re.compile(r"(?im)(\bauthorization\s*[:=]\s*)[^\r\n,;]+")
_BEARER_TOKEN_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]+=*")
_CREDENTIAL_VALUE_RE = re.compile(
    r"(?i)(\b(?:x-goog-api-key|api[\s_-]?key|access[\s_-]?token|"
    r"refresh[\s_-]?token|client[\s_-]?secret|credential(?:s)?|"
    r"password|secret|token)\b\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^,\s;&}]+)"
)
_GOOGLE_API_KEY_RE = re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")
_DOCKER_ENDPOINT_RE = re.compile(r"(?i)\b(?:unix|npipe|tcp)://[^\s,;]+")
_WINDOWS_PATH_RE = re.compile(r"(?i)\b[A-Z]:\\[^\r\n\t\"'<>|,;]+")
_UNC_PATH_RE = re.compile(r"\\\\[^\\/\s]+\\[^\\/\s]+(?:\\[^\\/\s]+)*")
_POSIX_PATH_RE = re.compile(r"(?<![\w:])/(?:[^\s/:;,\"']+/)*[^\s/:;,\"']+")
_CONTAINER_LAUNCHER = r"""
import json
import pathlib
import subprocess
import sys
import tempfile

payload = json.load(sys.stdin)
work_dir = pathlib.Path(tempfile.mkdtemp(prefix="review-", dir="/tmp"))
source_path = work_dir / payload["filename"]
source_path.write_text(payload["source_code"], encoding="utf-8")

if payload["test_code"].strip():
    test_path = work_dir / "test_submission.py"
    test_path.write_text(payload["test_code"], encoding="utf-8")
    command = [
        sys.executable,
        "-m",
        "pytest",
        "--disable-warnings",
        "--no-header",
        "--tb=short",
        "-q",
        str(test_path),
    ]
else:
    command = [sys.executable, str(source_path)]

print(payload["start_marker"], flush=True)
completed = subprocess.run(command, cwd=work_dir, check=False)
print(
    payload["result_marker"] + json.dumps({"exit_code": completed.returncode}),
    flush=True,
)
"""


class _BoundedCapture:
    def __init__(
        self,
        max_bytes: int,
        *,
        marker: bytes | None = None,
        marker_event: threading.Event | None = None,
    ) -> None:
        self.max_bytes = max_bytes
        self.data = bytearray()
        self.truncated = False
        self.marker = marker
        self.marker_event = marker_event

    def drain(self, stream: BinaryIO) -> None:
        marker_tail = b""
        while chunk := stream.read(8192):
            if self.marker is not None and self.marker_event is not None:
                marker_data = marker_tail + chunk
                if self.marker in marker_data:
                    self.marker_event.set()
                marker_tail = marker_data[-(len(self.marker) - 1) :]
            remaining = self.max_bytes - len(self.data)
            if remaining > 0:
                self.data.extend(chunk[:remaining])
            if len(chunk) > remaining:
                self.truncated = True

    def text(self) -> str:
        output = self.data.decode("utf-8", errors="replace")
        if self.truncated:
            output += "\n[output truncated]"
        return output


class DockerSandboxRunner:
    """Run submissions only in a constrained, network-isolated Docker container."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def execute(
        self,
        source_code: str,
        test_code: str = "",
        filename: str = "submission.py",
    ) -> ExecutionResult:
        """Execute source or its pytest suite in Docker; never fall back to host Python."""
        if not self.config.docker_enabled:
            return ExecutionResult(
                status=MetricStatus.DISABLED,
                reason="Docker code execution is disabled.",
            )

        try:
            submission = validate_submission(
                source_code,
                test_code,
                filename,
                max_code_bytes=self.config.max_code_bytes,
                max_tests_bytes=self.config.max_tests_bytes,
            )
        except InputValidationError as exc:
            return ExecutionResult(
                status=MetricStatus.FAILED,
                reason=f"Submission validation failed: {exc}",
            )

        docker_binary = shutil.which("docker")
        if docker_binary is None:
            return ExecutionResult(
                status=MetricStatus.UNAVAILABLE,
                reason="Docker CLI is not installed; code was not executed.",
            )

        readiness_diagnostics = self._docker_readiness(docker_binary)
        if not self._command_succeeded(readiness_diagnostics):
            if readiness_diagnostics.timed_out:
                reason = "Docker daemon readiness check timed out; code was not executed."
            elif readiness_diagnostics.error:
                reason = "Docker readiness command could not be completed; code was not executed."
            else:
                reason = "Docker daemon is unavailable; code was not executed."
            return ExecutionResult(
                status=MetricStatus.UNAVAILABLE,
                reason=reason,
                readiness_diagnostics=readiness_diagnostics,
            )

        return self._run_in_container(
            docker_binary,
            submission,
            readiness_diagnostics,
        )

    def _docker_readiness(self, docker_binary: str) -> DockerCommandDiagnostics:
        return self._run_docker_diagnostic_command(
            [docker_binary, "info", "--format", "{{.ServerVersion}}"],
            timeout=3.0,
        )

    def _run_in_container(
        self,
        docker_binary: str,
        submission: SubmissionInput,
        readiness_diagnostics: DockerCommandDiagnostics,
    ) -> ExecutionResult:
        container_name = f"ai-review-{uuid4().hex}"
        token = uuid4().hex
        start_marker = f"{_START_MARKER_PREFIX}{token}__"
        result_marker = f"{_RESULT_MARKER_PREFIX}{token}__"
        command = self._container_command(docker_binary, container_name)
        payload = json.dumps(
            {
                "filename": submission.filename,
                "source_code": submission.source_code,
                "test_code": submission.test_code,
                "start_marker": start_marker,
                "result_marker": result_marker,
            },
            ensure_ascii=False,
        ).encode("utf-8")

        started = time.monotonic()
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
            )
        except OSError:
            return ExecutionResult(
                status=MetricStatus.UNAVAILABLE,
                reason="Unable to start Docker; code was not executed.",
                duration_ms=(time.monotonic() - started) * 1000,
                readiness_diagnostics=readiness_diagnostics,
            )

        if process.stdin is None or process.stdout is None or process.stderr is None:
            process.kill()
            process.wait()
            cleanup_diagnostics = self._cleanup_container(
                docker_binary,
                container_name,
            )
            reason = "Docker process pipes could not be initialized."
            if cleanup_diagnostics is not None:
                reason += self._cleanup_failure_summary(cleanup_diagnostics)
            return ExecutionResult(
                status=MetricStatus.FAILED,
                reason=reason,
                duration_ms=(time.monotonic() - started) * 1000,
                readiness_diagnostics=readiness_diagnostics,
                cleanup_diagnostics=cleanup_diagnostics,
            )

        start_event = threading.Event()
        stdout_capture = _BoundedCapture(
            self.config.sandbox_output_bytes,
            marker=start_marker.encode("utf-8"),
            marker_event=start_event,
        )
        stderr_capture = _BoundedCapture(self.config.sandbox_output_bytes)
        stdout_thread = threading.Thread(
            target=stdout_capture.drain,
            args=(process.stdout,),
            daemon=True,
        )
        stderr_thread = threading.Thread(
            target=stderr_capture.drain,
            args=(process.stderr,),
            daemon=True,
        )
        writer_thread = threading.Thread(
            target=self._write_payload,
            args=(process.stdin, payload),
            daemon=True,
        )
        stdout_thread.start()
        stderr_thread.start()
        writer_thread.start()

        timed_out = False
        startup_timed_out = False
        cleanup_diagnostics = None
        startup_deadline = time.monotonic() + _DOCKER_STARTUP_TIMEOUT_SECONDS
        execution_deadline = None
        docker_exit_code = None
        while True:
            if process.poll() is not None:
                docker_exit_code = process.returncode
                break

            now = time.monotonic()
            if start_event.is_set():
                if execution_deadline is None:
                    execution_deadline = now + self.config.sandbox_timeout_seconds
                deadline = execution_deadline
            else:
                deadline = startup_deadline

            remaining = deadline - now
            if remaining <= 0:
                timed_out = True
                startup_timed_out = execution_deadline is None
                try:
                    process.kill()
                except OSError:
                    pass
                try:
                    docker_exit_code = process.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    docker_exit_code = None
                break

            try:
                docker_exit_code = process.wait(
                    timeout=min(_PROCESS_WAIT_POLL_SECONDS, remaining)
                )
                break
            except subprocess.TimeoutExpired:
                continue

        writer_thread.join(timeout=1.0)
        stdout_thread.join(timeout=1.0)
        stderr_thread.join(timeout=1.0)
        self._close_pipe(process.stdin)
        self._close_pipe(process.stdout)
        self._close_pipe(process.stderr)
        cleanup_diagnostics = self._cleanup_container(docker_binary, container_name)

        stdout = stdout_capture.text()
        was_started = start_marker in stdout
        if was_started:
            marker_index = stdout.index(start_marker)
            stdout = (stdout[:marker_index] + stdout[marker_index + len(start_marker) :]).lstrip(
                "\r\n"
            )
        stdout, completion = self._extract_completion(stdout, result_marker)
        stdout = self._sanitize_docker_output(stdout)
        stderr = self._sanitize_docker_output(stderr_capture.text())
        counts = self._test_counts(stdout, submission.test_code)
        exit_code = completion if completion is not None else docker_exit_code
        reason = None
        if timed_out:
            if startup_timed_out:
                reason = (
                    "Docker container startup exceeded its "
                    f"{_DOCKER_STARTUP_TIMEOUT_SECONDS:g}-second limit; "
                    "code was not executed."
                )
            else:
                reason = (
                    "Sandbox execution exceeded its "
                    f"{self.config.sandbox_timeout_seconds}-second time limit."
                )
            if cleanup_diagnostics is not None and not self._command_succeeded(cleanup_diagnostics):
                reason += self._cleanup_failure_summary(cleanup_diagnostics)
        elif completion is None:
            reason = "Sandbox did not return a valid completion marker."
        elif docker_exit_code != 0:
            reason = "Docker reported a container runtime failure."

        result_status = (
            MetricStatus.VERIFIED
            if completion is not None and docker_exit_code == 0 and not timed_out
            else MetricStatus.FAILED
        )
        return ExecutionResult(
            status=result_status,
            executed=was_started,
            tests_run=counts["tests_run"],
            tests_passed=counts["tests_passed"],
            tests_failed=counts["tests_failed"],
            tests_errors=counts["tests_errors"],
            tests_skipped=counts["tests_skipped"],
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            duration_ms=(time.monotonic() - started) * 1000,
            timed_out=timed_out,
            reason=reason,
            readiness_diagnostics=readiness_diagnostics,
            cleanup_diagnostics=cleanup_diagnostics,
        )

    def _container_command(
        self,
        docker_binary: str,
        container_name: str,
    ) -> list[str]:
        return [
            docker_binary,
            "run",
            "--rm",
            "--interactive",
            "--init",
            "--name",
            container_name,
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "--pids-limit",
            str(self.config.sandbox_pids_limit),
            "--memory",
            self.config.sandbox_memory_limit,
            "--memory-swap",
            self.config.sandbox_memory_limit,
            "--cpus",
            str(self.config.sandbox_cpu_limit),
            "--user",
            "10001:10001",
            "--ulimit",
            "nofile=64:64",
            "--ulimit",
            "core=0",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777",
            "--workdir",
            "/tmp",
            "--env",
            "HOME=/tmp",
            "--env",
            "TMPDIR=/tmp",
            "--env",
            "PYTHONDONTWRITEBYTECODE=1",
            "--env",
            "PYTHONUNBUFFERED=1",
            "--entrypoint",
            "python",
            self.config.docker_image,
            "-I",
            "-c",
            _CONTAINER_LAUNCHER,
        ]

    @staticmethod
    def _write_payload(stream: BinaryIO, payload: bytes) -> None:
        try:
            stream.write(payload)
            stream.flush()
        except (BrokenPipeError, OSError):
            pass
        finally:
            DockerSandboxRunner._close_pipe(stream)

    @staticmethod
    def _close_pipe(stream: BinaryIO) -> None:
        try:
            stream.close()
        except OSError:
            pass

    def _remove_container(
        self,
        docker_binary: str,
        container_name: str,
    ) -> DockerCommandDiagnostics:
        return self._run_docker_diagnostic_command(
            [docker_binary, "rm", "-f", container_name],
            timeout=_DOCKER_CLEANUP_TIMEOUT_SECONDS,
        )

    def _cleanup_container(
        self,
        docker_binary: str,
        container_name: str,
    ) -> DockerCommandDiagnostics | None:
        diagnostics = self._remove_container(docker_binary, container_name)
        if self._command_succeeded(diagnostics) or self._container_is_already_removed(
            diagnostics
        ):
            return None
        return diagnostics

    @staticmethod
    def _container_is_already_removed(diagnostics: DockerCommandDiagnostics) -> bool:
        output = f"{diagnostics.stdout}\n{diagnostics.stderr}".lower()
        return (
            diagnostics.return_code not in (None, 0)
            and not diagnostics.timed_out
            and diagnostics.error is None
            and "no such container" in output
        )

    def _run_docker_diagnostic_command(
        self,
        command: list[str],
        *,
        timeout: float,
    ) -> DockerCommandDiagnostics:
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
            )
        except OSError:
            return DockerCommandDiagnostics(error="Docker command could not be started.")

        if process.stdout is None or process.stderr is None:
            try:
                process.kill()
            except OSError:
                pass
            try:
                process.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired):
                pass
            return DockerCommandDiagnostics(
                return_code=process.returncode,
                error="Docker command output pipes could not be initialized.",
            )

        stdout_capture = _BoundedCapture(_DOCKER_DIAGNOSTIC_MAX_BYTES)
        stderr_capture = _BoundedCapture(_DOCKER_DIAGNOSTIC_MAX_BYTES)
        stdout_thread = threading.Thread(
            target=stdout_capture.drain,
            args=(process.stdout,),
            daemon=True,
        )
        stderr_thread = threading.Thread(
            target=stderr_capture.drain,
            args=(process.stderr,),
            daemon=True,
        )
        stdout_thread.start()
        stderr_thread.start()

        timed_out = False
        error = None
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                process.kill()
            except OSError:
                pass
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                pass
        except OSError:
            error = "Docker command wait failed."
            try:
                process.kill()
            except OSError:
                pass
            try:
                process.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired):
                pass

        stdout_thread.join(timeout=1.0)
        stderr_thread.join(timeout=1.0)
        self._close_pipe(process.stdout)
        self._close_pipe(process.stderr)
        return_code = process.returncode
        if timed_out:
            return_code = None
            if error is None:
                error = f"Docker command exceeded its {timeout:g}-second limit."
        return DockerCommandDiagnostics(
            return_code=return_code,
            timed_out=timed_out,
            stdout=self._sanitize_docker_output(stdout_capture.text()),
            stderr=self._sanitize_docker_output(stderr_capture.text()),
            error=error,
        )

    def _sanitize_docker_output(self, output: str) -> str:
        sanitized = output
        api_key = self.config.gemini_api_key
        if api_key:
            sanitized = sanitized.replace(api_key, "[REDACTED]")
        sanitized = _ANSI_ESCAPE_RE.sub("", sanitized)
        sanitized = _AUTHORIZATION_HEADER_RE.sub(r"\1[REDACTED]", sanitized)
        sanitized = _BEARER_TOKEN_RE.sub("Bearer [REDACTED]", sanitized)
        sanitized = _CREDENTIAL_VALUE_RE.sub(r"\1[REDACTED]", sanitized)
        sanitized = _GOOGLE_API_KEY_RE.sub("[REDACTED]", sanitized)
        sanitized = _DOCKER_ENDPOINT_RE.sub("[Docker endpoint]", sanitized)
        sanitized = _WINDOWS_PATH_RE.sub("[host path]", sanitized)
        sanitized = _UNC_PATH_RE.sub("[host path]", sanitized)
        sanitized = _POSIX_PATH_RE.sub("[host path]", sanitized)
        sanitized = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", sanitized)
        return sanitized.strip(" \t")

    @staticmethod
    def _command_succeeded(diagnostics: DockerCommandDiagnostics) -> bool:
        return (
            diagnostics.return_code == 0 and not diagnostics.timed_out and diagnostics.error is None
        )

    @staticmethod
    def _cleanup_failure_summary(
        diagnostics: DockerCommandDiagnostics,
    ) -> str:
        if diagnostics.timed_out:
            return (
                " Docker cleanup exceeded its "
                f"{_DOCKER_CLEANUP_TIMEOUT_SECONDS:g}-second limit."
            )
        if diagnostics.error:
            return f" Docker cleanup failed: {diagnostics.error}."
        return f" Docker cleanup failed (return code: {diagnostics.return_code})."

    @staticmethod
    def _extract_completion(
        output: str,
        marker: str,
    ) -> tuple[str, int | None]:
        marker_index = output.rfind(marker)
        if marker_index < 0:
            return output, None
        json_start = marker_index + len(marker)
        line_end = output.find("\n", json_start)
        if line_end < 0:
            line_end = len(output)
        try:
            metadata = json.loads(output[json_start:line_end])
        except json.JSONDecodeError:
            return output, None
        exit_code = metadata.get("exit_code") if isinstance(metadata, dict) else None
        if not isinstance(exit_code, int):
            return output, None
        cleaned = output[:marker_index].rstrip("\r\n") + output[line_end:]
        return cleaned, exit_code

    @staticmethod
    def _test_counts(output: str, test_code: str) -> dict[str, int]:
        counts = {
            "tests_run": 0,
            "tests_passed": 0,
            "tests_failed": 0,
            "tests_errors": 0,
            "tests_skipped": 0,
        }
        if not test_code.strip():
            return counts
        for line in reversed(output.splitlines()):
            if not _SUMMARY_DURATION_RE.search(line):
                continue
            for value, label in _TEST_SUMMARY_RE.findall(line):
                count = int(value)
                if label in {"passed", "xpassed"}:
                    counts["tests_passed"] += count
                elif label == "failed":
                    counts["tests_failed"] += count
                elif label in {"skipped", "xfailed"}:
                    counts["tests_skipped"] += count
                else:
                    counts["tests_errors"] += count
            counts["tests_run"] = (
                counts["tests_passed"]
                + counts["tests_failed"]
                + counts["tests_errors"]
                + counts["tests_skipped"]
            )
            return counts
        return counts

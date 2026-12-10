"""Tests for fail-closed Docker execution using mocked Docker operations."""

from __future__ import annotations

import io
import json
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from src.config import AppConfig
from src.models import MetricStatus
from src.sandbox.runner import (
    _RESULT_MARKER_PREFIX,
    _START_MARKER_PREFIX,
    DockerSandboxRunner,
    _BoundedCapture,
)


def enabled_config(**overrides: object) -> AppConfig:
    return AppConfig(docker_enabled=True, **overrides)


class _InputBuffer(io.BytesIO):
    def close(self) -> None:
        if not self.closed:
            self.payload = self.getvalue()
        super().close()


class _FakeProcess:
    def __init__(
        self,
        command: list[str],
        *,
        stdout: bytes,
        stderr: bytes = b"",
        return_code: int = 0,
    ) -> None:
        self.command = command
        self.stdin = _InputBuffer()
        self.stdout = io.BytesIO(stdout)
        self.stderr = io.BytesIO(stderr)
        self.returncode: int | None = return_code
        self.killed = False

    def wait(self, timeout: float | None = None) -> int:
        assert timeout is not None
        return self.returncode or 0

    def poll(self) -> int | None:
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9


def set_docker_ids(monkeypatch: pytest.MonkeyPatch, count: int = 1) -> None:
    ids = []
    for index in range(count):
        suffix = "" if index == 0 else f"-{index + 1}"
        ids.extend(
            [
                SimpleNamespace(hex=f"container-id{suffix}"),
                SimpleNamespace(hex=f"result-token{suffix}"),
            ]
        )
    values = iter(ids)
    monkeypatch.setattr("src.sandbox.runner.uuid4", lambda: next(values))


def successful_container_output(exit_code: int = 0, token: str = "result-token") -> bytes:
    start = f"{_START_MARKER_PREFIX}{token}__"
    result = f"{_RESULT_MARKER_PREFIX}{token}__"
    summary = "2 passed, 1 failed in 0.03s\n"
    completion = result + json.dumps({"exit_code": exit_code}) + "\n"
    return f"{start}\n{summary}{completion}".encode()


def test_execution_is_disabled_without_starting_docker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_call(*args: object, **kwargs: object) -> None:
        raise AssertionError(f"Unexpected Docker call: {args!r} {kwargs!r}")

    monkeypatch.setattr("src.sandbox.runner.shutil.which", unexpected_call)
    monkeypatch.setattr("src.sandbox.runner.subprocess.run", unexpected_call)
    runner = DockerSandboxRunner(AppConfig(docker_enabled=False))

    result = runner.execute("print('should not run')")

    assert result.status == MetricStatus.DISABLED
    assert result.executed is False
    assert result.reason == "Docker code execution is disabled."


def test_missing_docker_cli_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: None)

    result = DockerSandboxRunner(enabled_config()).execute("print('not run')")

    assert result.status == MetricStatus.UNAVAILABLE
    assert result.executed is False
    assert "not installed" in (result.reason or "")


def test_unavailable_daemon_fails_closed_without_starting_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        assert kwargs.get("shell") is False
        calls.append(command)
        return _FakeProcess(
            command,
            stdout=b"",
            stderr=b"daemon unavailable",
            return_code=1,
        )

    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: "docker")
    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)

    result = DockerSandboxRunner(enabled_config()).execute("print('not run')")

    assert result.status == MetricStatus.UNAVAILABLE
    assert result.executed is False
    assert len(calls) == 1
    assert calls[0][1:3] == ["info", "--format"]
    assert result.readiness_diagnostics is not None
    assert result.readiness_diagnostics.return_code == 1
    assert result.readiness_diagnostics.stderr == "daemon unavailable"


def test_docker_execution_uses_restricted_container_and_captures_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_docker_ids(monkeypatch)
    calls: list[list[str]] = []
    process_holder: list[_FakeProcess] = []

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        assert kwargs.get("shell") is False
        calls.append(command)
        if command[1] == "info":
            return _FakeProcess(command, stdout=b"27.0.3")
        process = _FakeProcess(
            command,
            stdout=successful_container_output(exit_code=1),
            stderr=b"test stderr\n",
        )
        process_holder.append(process)
        return process

    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: "docker")
    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)

    config = enabled_config(gemini_api_key="host-secret")
    result = DockerSandboxRunner(config).execute(
        "def add(a, b): return a + b\n",
        "def test_add():\n    assert add(1, 2) == 3\n",
    )

    command = next(process.command for process in process_holder if process.command[1] == "run")
    assert result.status == MetricStatus.VERIFIED
    assert result.executed is True
    assert result.exit_code == 1
    assert result.tests_run == 3
    assert result.tests_passed == 2
    assert result.tests_failed == 1
    assert result.stdout == "2 passed, 1 failed in 0.03s\n"
    assert result.stderr == "test stderr\n"
    assert "--network=none" in command
    assert "--read-only" in command
    assert "--cap-drop=ALL" in command
    assert "--security-opt=no-new-privileges:true" in command
    assert command[command.index("--user") + 1] == "10001:10001"
    assert command[command.index("--pids-limit") + 1] == "32"
    assert command[command.index("--memory") + 1] == "128m"
    assert command[command.index("--cpus") + 1] == "0.5"
    assert "--privileged" not in command
    assert "--mount" not in command
    assert "-v" not in command
    assert "host-secret" not in " ".join(command)
    assert calls[0][1] == "info"
    container_process = next(process for process in process_holder if process.command[1] == "run")
    payload = json.loads(container_process.stdin.payload)
    assert payload["source_code"].startswith("def add")
    assert payload["test_code"].startswith("def test_add")


def test_invalid_input_is_rejected_before_any_docker_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_call(*args: object, **kwargs: object) -> None:
        raise AssertionError(f"Invalid submission reached Docker: {args!r} {kwargs!r}")

    monkeypatch.setattr("src.sandbox.runner.shutil.which", unexpected_call)
    runner = DockerSandboxRunner(enabled_config())

    result = runner.execute("x = 1", filename="..\\escape.py")

    assert result.status == MetricStatus.FAILED
    assert result.executed is False
    assert "validation failed" in (result.reason or "").lower()


def test_timeout_kills_docker_process_and_removes_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_docker_ids(monkeypatch)
    run_calls: list[list[str]] = []

    class TimeoutProcess(_FakeProcess):
        def __init__(self, command: list[str], *, stdout: bytes) -> None:
            super().__init__(command, stdout=stdout)
            self.returncode = None

        def wait(self, timeout: float | None = None) -> int:
            if not self.killed:
                time.sleep(timeout or 0)
                raise subprocess.TimeoutExpired(self.command, timeout)
            return -9

    process_holder: list[_FakeProcess] = []

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        assert kwargs.get("shell") is False
        run_calls.append(command)
        if command[1] == "info":
            return _FakeProcess(command, stdout=b"27.0.3")
        if command[1] == "rm":
            return _FakeProcess(
                command,
                stdout=b"",
                stderr=b"Docker cleanup denied",
                return_code=17,
            )
        start = f"{_START_MARKER_PREFIX}result-token__\n"
        process = TimeoutProcess(command, stdout=start.encode())
        process_holder.append(process)
        return process

    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: "docker")
    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)

    result = DockerSandboxRunner(enabled_config(sandbox_timeout_seconds=1)).execute(
        "while True: pass\n"
    )

    assert result.status == MetricStatus.FAILED
    assert result.executed is True
    assert result.timed_out is True
    assert process_holder[0].killed is True
    assert run_calls[-1] == ["docker", "rm", "-f", "ai-review-container-id"]
    assert result.cleanup_diagnostics is not None
    assert result.cleanup_diagnostics.return_code == 17
    assert result.cleanup_diagnostics.stderr == "Docker cleanup denied"
    assert "cleanup failed" in (result.reason or "").lower()


def test_container_startup_time_does_not_consume_execution_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_docker_ids(monkeypatch)
    monkeypatch.setattr("src.sandbox.runner._DOCKER_STARTUP_TIMEOUT_SECONDS", 2.0)
    container_finished = threading.Event()

    class DelayedOutput:
        def __init__(self) -> None:
            self.sent = False

        def read(self, size: int = -1) -> bytes:
            if self.sent:
                return b""
            time.sleep(1.1)
            self.sent = True
            container_finished.set()
            return successful_container_output()

        def close(self) -> None:
            pass

    class DelayedProcess(_FakeProcess):
        def __init__(self, command: list[str]) -> None:
            super().__init__(command, stdout=b"")
            self.stdout = DelayedOutput()
            self.returncode = None

        def poll(self) -> int | None:
            return 0 if container_finished.is_set() else None

        def wait(self, timeout: float | None = None) -> int:
            if container_finished.wait(timeout):
                self.returncode = 0
                return 0
            raise subprocess.TimeoutExpired(self.command, timeout)

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        assert kwargs.get("shell") is False
        if command[1] == "info":
            return _FakeProcess(command, stdout=b"ready")
        if command[1] == "rm":
            return _FakeProcess(command, stdout=b"")
        return DelayedProcess(command)

    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: "docker")
    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)

    result = DockerSandboxRunner(enabled_config(sandbox_timeout_seconds=1)).execute(
        "print('startup delay is not execution')\n"
    )

    assert result.status == MetricStatus.VERIFIED
    assert result.executed is True
    assert result.timed_out is False


def test_container_startup_timeout_fails_closed_and_attempts_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_docker_ids(monkeypatch)
    monkeypatch.setattr("src.sandbox.runner._DOCKER_STARTUP_TIMEOUT_SECONDS", 0.02)
    commands: list[list[str]] = []

    class NeverStartedProcess(_FakeProcess):
        def __init__(self, command: list[str]) -> None:
            super().__init__(command, stdout=b"")
            self.returncode = None

        def poll(self) -> int | None:
            return self.returncode

        def wait(self, timeout: float | None = None) -> int:
            if not self.killed:
                time.sleep(timeout or 0)
                raise subprocess.TimeoutExpired(self.command, timeout)
            return -9

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        assert kwargs.get("shell") is False
        commands.append(command)
        if command[1] == "info":
            return _FakeProcess(command, stdout=b"ready")
        if command[1] == "rm":
            return _FakeProcess(command, stdout=b"")
        return NeverStartedProcess(command)

    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: "docker")
    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)

    result = DockerSandboxRunner(enabled_config()).execute("print('not started')\n")

    assert result.status == MetricStatus.FAILED
    assert result.executed is False
    assert result.timed_out is True
    assert "startup exceeded its 0.02-second limit" in (result.reason or "")
    assert commands[-1][1:3] == ["rm", "-f"]


def test_cleanup_failure_does_not_fail_successful_execution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_docker_ids(monkeypatch)

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        assert kwargs.get("shell") is False
        if command[1] == "info":
            return _FakeProcess(command, stdout=b"ready")
        if command[1] == "rm":
            return _FakeProcess(
                command,
                stdout=b"",
                stderr=b"Docker cleanup denied",
                return_code=17,
            )
        return _FakeProcess(command, stdout=successful_container_output())

    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: "docker")
    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)

    result = DockerSandboxRunner(enabled_config()).execute("print('completed')\n")

    assert result.status == MetricStatus.VERIFIED
    assert result.executed is True
    assert result.timed_out is False
    assert result.reason is None
    assert result.cleanup_diagnostics is not None
    assert result.cleanup_diagnostics.return_code == 17


def test_cleanup_timeout_does_not_report_forced_cli_exit_as_docker_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.sandbox.runner._DOCKER_CLEANUP_TIMEOUT_SECONDS", 0.01)

    class TimedOutCleanupProcess(_FakeProcess):
        def wait(self, timeout: float | None = None) -> int:
            if not self.killed:
                raise subprocess.TimeoutExpired(self.command, timeout)
            return 1

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        assert command == ["docker", "rm", "-f", "container-id"]
        assert kwargs.get("shell") is False
        return TimedOutCleanupProcess(command, stdout=b"")

    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)

    diagnostics = DockerSandboxRunner(enabled_config())._remove_container(
        "docker",
        "container-id",
    )

    assert diagnostics.timed_out is True
    assert diagnostics.return_code is None
    assert "0.01-second limit" in (diagnostics.error or "")


def test_repeated_executions_use_and_clean_separate_containers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_docker_ids(monkeypatch, count=2)
    run_number = 0
    commands: list[list[str]] = []

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        nonlocal run_number
        assert kwargs.get("shell") is False
        commands.append(command)
        if command[1] == "info":
            return _FakeProcess(command, stdout=b"ready")
        if command[1] == "rm":
            return _FakeProcess(
                command,
                stdout=b"",
                stderr=f"No such container: {command[-1]}".encode(),
                return_code=1,
            )
        run_number += 1
        token = "result-token" if run_number == 1 else "result-token-2"
        return _FakeProcess(command, stdout=successful_container_output(token=token))

    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: "docker")
    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)
    runner = DockerSandboxRunner(enabled_config())

    results = [
        runner.execute("print('first')\n"),
        runner.execute("print('second')\n"),
    ]

    run_commands = [command for command in commands if command[1] == "run"]
    cleanup_commands = [command for command in commands if command[1] == "rm"]
    assert all(result.status == MetricStatus.VERIFIED for result in results)
    assert [
        command[command.index("--name") + 1] for command in run_commands
    ] == [
        "ai-review-container-id",
        "ai-review-container-id-2",
    ]
    assert all(result.cleanup_diagnostics is None for result in results)
    assert len(cleanup_commands) == 2
    assert [command[-1] for command in cleanup_commands] == [
        "ai-review-container-id",
        "ai-review-container-id-2",
    ]


def test_output_capture_is_bounded() -> None:
    capture = _BoundedCapture(16)

    capture.drain(io.BytesIO(b"x" * 100))

    assert capture.truncated is True
    assert capture.text().startswith("x" * 16)
    assert "[output truncated]" in capture.text()


def test_pytest_summary_counts_skipped_and_expected_outcome_tests() -> None:
    counts = DockerSandboxRunner._test_counts(
        "2 passed, 1 failed, 1 error, 1 skipped, 1 xfailed, 1 xpassed in 0.02s",
        "def test_example(): pass\n",
    )

    assert counts == {
        "tests_run": 7,
        "tests_passed": 3,
        "tests_failed": 1,
        "tests_errors": 1,
        "tests_skipped": 2,
    }


def test_source_without_tests_runs_but_reports_no_test_points(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_docker_ids(monkeypatch)

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        assert kwargs.get("shell") is False
        if command[1] == "info":
            return _FakeProcess(command, stdout=b"ready")
        process = _FakeProcess(command, stdout=successful_container_output())
        return process

    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: "docker")
    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)

    result = DockerSandboxRunner(enabled_config()).execute("print('inside container')\n")

    assert result.status == MetricStatus.VERIFIED
    assert result.executed is True
    assert result.tests_run == 0
    assert result.tests_passed == 0


def test_readiness_diagnostics_are_bounded_and_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "host-secret-value"

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        assert kwargs.get("shell") is False
        assert command[1] == "info"
        return _FakeProcess(
            command,
            stdout=b"x" * 8_000,
            stderr=f"api_key={secret} C:\\Users\\someone\\private".encode(),
            return_code=1,
        )

    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: "docker")
    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)
    result = DockerSandboxRunner(enabled_config(gemini_api_key=secret)).execute("print('not run')")

    diagnostics = result.readiness_diagnostics
    assert diagnostics is not None
    assert diagnostics.return_code == 1
    assert len(diagnostics.stdout.encode()) < 4_200
    assert "[output truncated]" in diagnostics.stdout
    assert secret not in diagnostics.stderr
    assert "C:\\Users\\someone\\private" not in diagnostics.stderr


def test_container_stdout_redacts_configured_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_docker_ids(monkeypatch)
    secret = "host-secret-value"
    output = successful_container_output().replace(
        b"2 passed, 1 failed in 0.03s\n",
        f"api_key={secret}\n".encode(),
    )

    def fake_popen(command: list[str], **kwargs: object) -> _FakeProcess:
        assert kwargs.get("shell") is False
        if command[1] == "info":
            return _FakeProcess(command, stdout=b"27.0.3")
        return _FakeProcess(command, stdout=output)

    monkeypatch.setattr("src.sandbox.runner.shutil.which", lambda _: "docker")
    monkeypatch.setattr("src.sandbox.runner.subprocess.Popen", fake_popen)
    result = DockerSandboxRunner(enabled_config(gemini_api_key=secret)).execute(
        "print('inside container')\n"
    )

    assert secret not in result.stdout
    assert "api_key=[REDACTED]" in result.stdout

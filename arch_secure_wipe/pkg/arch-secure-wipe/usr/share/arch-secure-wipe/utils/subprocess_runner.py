"""
Safe subprocess execution for system commands.
Never passes unsanitized user input to shell; uses list argv only.
"""
from __future__ import annotations

import asyncio
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

# Block shell invocation; only allow explicit binary + args
_MAX_OUTPUT_BYTES = 2 * 1024 * 1024  # 2 MiB cap per stream


@dataclass
class RunResult:
    """Result of a completed subprocess run."""
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False


def _validate_device_path(path: str) -> bool:
    """Ensure path looks like a block device (e.g. /dev/sda, /dev/nvme0n1)."""
    p = Path(path)
    if not p.is_absolute() or ".." in path:
        return False
    return path.startswith("/dev/") and path == str(p.resolve())


def find_executable(name: str) -> Optional[str]:
    """Return path to executable or None if not found."""
    return shutil.which(name)


async def run_async(
    argv: list[str],
    *,
    timeout_seconds: float = 300.0,
    env: Optional[dict[str, str]] = None,
    cwd: Optional[str] = None,
) -> RunResult:
    """
    Run command asynchronously. argv[0] is the binary; no shell.
    Captures stdout/stderr with size limit; enforces timeout.
    """
    if not argv or not argv[0]:
        return RunResult(returncode=-1, stdout="", stderr="Invalid argv: empty command", timed_out=False)
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        cwd=cwd,
    )
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(),
            timeout=timeout_seconds,
        )
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.wait()
        except ProcessLookupError:
            pass
        return RunResult(
            returncode=-1,
            stdout="",
            stderr=f"Command timed out after {timeout_seconds}s",
            timed_out=True,
        )
    stdout = (stdout_bytes or b"")[: _MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
    stderr = (stderr_bytes or b"")[: _MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
    return RunResult(returncode=proc.returncode or 0, stdout=stdout, stderr=stderr, timed_out=False)


def run_sync(
    argv: list[str],
    *,
    timeout_seconds: float = 300.0,
    env: Optional[dict[str, str]] = None,
    cwd: Optional[str] = None,
) -> RunResult:
    """Synchronous wrapper for run_async."""
    return asyncio.run(run_async(argv, timeout_seconds=timeout_seconds, env=env, cwd=cwd))


def run_with_device_validation(
    argv: list[str],
    device_path: str,
    *,
    timeout_seconds: float = 300.0,
) -> RunResult:
    """
    Run command only if device_path is a valid block device path.
    Never interpolate device_path into a shell string.
    """
    if not _validate_device_path(device_path):
        return RunResult(
            returncode=-1,
            stdout="",
            stderr=f"Invalid or unsafe device path: {device_path!r}",
            timed_out=False,
        )
    # Ensure device_path is passed as a single argument (already in argv)
    return asyncio.run(run_async(argv, timeout_seconds=timeout_seconds))

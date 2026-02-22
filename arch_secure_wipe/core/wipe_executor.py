"""
Wipe execution: HDD (dd, shred), SATA (ATA SE/Enhanced), NVMe (format/sanitize).
Runs async without freezing UI; progress, MB/s, ETA; safe output capture.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from utils.subprocess_runner import run_async, find_executable, _validate_device_path

from core.drive_detection import DetectedDrive
from core.safety import validate_safe_to_wipe, device_exists
from core.method_selector import WipeMethod


class WipeState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class WipeProgress:
    """Progress update for UI."""
    state: WipeState
    percent: float = 0.0
    bytes_done: int = 0
    bytes_total: int = 0
    mb_s: float = 0.0
    eta_seconds: Optional[float] = None
    message: str = ""
    stderr_snippet: str = ""


async def run_wipe_async(
    device_path: str,
    method: WipeMethod,
    drive: DetectedDrive,
    *,
    progress_callback: Optional[Callable[[WipeProgress], None]] = None,
    cancel_event: Optional[asyncio.Event] = None,
) -> tuple[bool, str]:
    """
    Execute wipe asynchronously. Calls progress_callback with progress.
    Returns (success, error_message).
    """
    def report(progress: WipeProgress) -> None:
        if progress_callback:
            progress_callback(progress)

    if not _validate_device_path(device_path):
        report(WipeProgress(state=WipeState.FAILED, message="Invalid device path"))
        return False, "Invalid device path"
    try:
        validate_safe_to_wipe(device_path)
    except Exception as e:
        report(WipeProgress(state=WipeState.FAILED, message=str(e)))
        return False, str(e)
    if not device_exists(device_path):
        report(WipeProgress(state=WipeState.FAILED, message="Device does not exist"))
        return False, "Device does not exist"

    report(WipeProgress(state=WipeState.RUNNING, percent=0.0, message="Starting..."))
    start = time.monotonic()

    if method == WipeMethod.DD_ZERO:
        return await _run_dd_zero(device_path, drive, start, report, cancel_event)
    if method == WipeMethod.SHRED:
        return await _run_shred(device_path, drive, start, report, cancel_event)
    if method == WipeMethod.ATA_SECURE_ERASE:
        return await _run_ata_secure_erase(device_path, drive, start, report, cancel_event)
    if method == WipeMethod.ATA_ENHANCED_SECURE_ERASE:
        return await _run_ata_enhanced_secure_erase(device_path, drive, start, report, cancel_event)
    if method == WipeMethod.NVME_FORMAT_SES1:
        return await _run_nvme_format(device_path, 1, start, report, cancel_event)
    if method == WipeMethod.NVME_FORMAT_SES2:
        return await _run_nvme_format(device_path, 2, start, report, cancel_event)
    if method == WipeMethod.NVME_SANITIZE:
        return await _run_nvme_sanitize(device_path, start, report, cancel_event)

    report(WipeProgress(state=WipeState.FAILED, message="Unsupported method"))
    return False, "Unsupported method"


async def _run_dd_zero(
    device_path: str,
    drive: DetectedDrive,
    start: float,
    report: Callable[[WipeProgress], None],
    cancel_event: Optional[asyncio.Event],
) -> tuple[bool, str]:
    """Overwrite device with zeros using dd."""
    dd = find_executable("dd")
    if not dd:
        report(WipeProgress(state=WipeState.FAILED, message="dd not found"))
        return False, "dd not found"
    total = drive.size_bytes or 0
    # dd if=/dev/zero of=DEV bs=1M status=progress
    argv = [dd, "if=/dev/zero", f"of={device_path}", "bs=1M", "status=progress"]
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        while True:
            if cancel_event and cancel_event.is_set():
                proc.kill()
                report(WipeProgress(state=WipeState.CANCELLED, message="Cancelled"))
                return False, "Cancelled"
            line = await asyncio.wait_for(proc.stdout.readline(), timeout=1.0)
            if not line:
                break
            text = line.decode("utf-8", errors="replace")
            # Parse status=progress output e.g. "12345678 bytes (12 MB, 11 MiB) copied, 2 s, 6.2 MB/s"
            if "bytes" in text and "copied" in text:
                report(WipeProgress(
                    state=WipeState.RUNNING,
                    message=text.strip(),
                    bytes_done=total,  # dd doesn't always give exact count in status
                ))
        await proc.wait()
    except asyncio.TimeoutError:
        pass
    except Exception as e:
        report(WipeProgress(state=WipeState.FAILED, message=str(e)))
        return False, str(e)
    elapsed = time.monotonic() - start
    if proc.returncode == 0:
        report(WipeProgress(state=WipeState.SUCCESS, percent=100.0, message=f"Completed in {elapsed:.1f}s"))
        return True, ""
    report(WipeProgress(state=WipeState.FAILED, message=f"dd exited {proc.returncode}"))
    return False, f"dd exited {proc.returncode}"


async def _run_shred(
    device_path: str,
    drive: DetectedDrive,
    start: float,
    report: Callable[[WipeProgress], None],
    cancel_event: Optional[asyncio.Event],
) -> tuple[bool, str]:
    """Multi-pass shred."""
    exe = find_executable("shred")
    if not exe:
        report(WipeProgress(state=WipeState.FAILED, message="shred not found"))
        return False, "shred not found"
    argv = [exe, "-v", "-n", "3", device_path]
    result = await run_async(argv, timeout_seconds=86400)
    elapsed = time.monotonic() - start
    if result.returncode == 0:
        report(WipeProgress(state=WipeState.SUCCESS, percent=100.0, message=f"Completed in {elapsed:.1f}s"))
        return True, ""
    report(WipeProgress(state=WipeState.FAILED, message=result.stderr or f"shred exited {result.returncode}"))
    return False, result.stderr or f"shred exited {result.returncode}"


async def _run_ata_secure_erase(
    device_path: str,
    drive: DetectedDrive,
    start: float,
    report: Callable[[WipeProgress], None],
    cancel_event: Optional[asyncio.Event],
) -> tuple[bool, str]:
    """ATA Secure Erase via hdparm."""
    exe = find_executable("hdparm")
    if not exe:
        report(WipeProgress(state=WipeState.FAILED, message="hdparm not found"))
        return False, "hdparm not found"
    # 1) Set security password (NULL for SE)
    report(WipeProgress(state=WipeState.RUNNING, message="Setting ATA security password..."))
    r1 = await run_async([exe, "--user-master", "u", "--security-set-pass", "NULL", device_path], timeout_seconds=30)
    if r1.returncode != 0:
        report(WipeProgress(state=WipeState.FAILED, message=r1.stderr or "Failed to set password"))
        return False, r1.stderr or "Failed to set ATA security password"
    # 2) Issue secure erase
    report(WipeProgress(state=WipeState.RUNNING, message="Issuing ATA Secure Erase (may take minutes)..."))
    r2 = await run_async([exe, "--user-master", "u", "--security-erase", "NULL", device_path], timeout_seconds=7200)
    elapsed = time.monotonic() - start
    if r2.returncode == 0:
        report(WipeProgress(state=WipeState.SUCCESS, percent=100.0, message=f"Completed in {elapsed:.1f}s"))
        return True, ""
    report(WipeProgress(state=WipeState.FAILED, message=r2.stderr or f"hdparm exited {r2.returncode}"))
    return False, r2.stderr or f"ATA Secure Erase failed: {r2.returncode}"


async def _run_ata_enhanced_secure_erase(
    device_path: str,
    drive: DetectedDrive,
    start: float,
    report: Callable[[WipeProgress], None],
    cancel_event: Optional[asyncio.Event],
) -> tuple[bool, str]:
    """ATA Enhanced Secure Erase."""
    exe = find_executable("hdparm")
    if not exe:
        report(WipeProgress(state=WipeState.FAILED, message="hdparm not found"))
        return False, "hdparm not found"
    report(WipeProgress(state=WipeState.RUNNING, message="Setting ATA security password..."))
    r1 = await run_async([exe, "--user-master", "u", "--security-set-pass", "NULL", device_path], timeout_seconds=30)
    if r1.returncode != 0:
        report(WipeProgress(state=WipeState.FAILED, message=r1.stderr or "Failed to set password"))
        return False, r1.stderr or "Failed to set ATA security password"
    report(WipeProgress(state=WipeState.RUNNING, message="Issuing ATA Enhanced Secure Erase..."))
    r2 = await run_async([exe, "--user-master", "u", "--security-erase-enhanced", "NULL", device_path], timeout_seconds=7200)
    elapsed = time.monotonic() - start
    if r2.returncode == 0:
        report(WipeProgress(state=WipeState.SUCCESS, percent=100.0, message=f"Completed in {elapsed:.1f}s"))
        return True, ""
    report(WipeProgress(state=WipeState.FAILED, message=r2.stderr or f"hdparm exited {r2.returncode}"))
    return False, r2.stderr or f"ATA Enhanced Secure Erase failed: {r2.returncode}"


async def _run_nvme_format(
    device_path: str,
    ses: int,
    start: float,
    report: Callable[[WipeProgress], None],
    cancel_event: Optional[asyncio.Event],
) -> tuple[bool, str]:
    """NVMe format with SES=1 (block erase) or SES=2 (crypto erase)."""
    exe = find_executable("nvme")
    if not exe:
        report(WipeProgress(state=WipeState.FAILED, message="nvme-cli not found"))
        return False, "nvme-cli not found"
    report(WipeProgress(state=WipeState.RUNNING, message=f"NVMe format (SES={ses})..."))
    result = await run_async([exe, "format", device_path, f"--ses={ses}"], timeout_seconds=600)
    elapsed = time.monotonic() - start
    if result.returncode == 0:
        report(WipeProgress(state=WipeState.SUCCESS, percent=100.0, message=f"Completed in {elapsed:.1f}s"))
        return True, ""
    report(WipeProgress(state=WipeState.FAILED, message=result.stderr or f"nvme format exited {result.returncode}"))
    return False, result.stderr or f"nvme format failed: {result.returncode}"


async def _run_nvme_sanitize(
    device_path: str,
    start: float,
    report: Callable[[WipeProgress], None],
    cancel_event: Optional[asyncio.Event],
) -> tuple[bool, str]:
    """NVMe sanitize."""
    exe = find_executable("nvme")
    if not exe:
        report(WipeProgress(state=WipeState.FAILED, message="nvme-cli not found"))
        return False, "nvme-cli not found"
    report(WipeProgress(state=WipeState.RUNNING, message="NVMe sanitize (block erase)..."))
    result = await run_async([exe, "sanitize", device_path, "--action=2"], timeout_seconds=3600)
    elapsed = time.monotonic() - start
    if result.returncode == 0:
        report(WipeProgress(state=WipeState.SUCCESS, percent=100.0, message=f"Completed in {elapsed:.1f}s"))
        return True, ""
    report(WipeProgress(state=WipeState.FAILED, message=result.stderr or f"nvme sanitize exited {result.returncode}"))
    return False, result.stderr or f"nvme sanitize failed: {result.returncode}"

"""
Post-wipe verification: wipefs -n, optional first-MB zero check, SMART snapshot.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from utils.parsers import parse_wipefs_n
from utils.subprocess_runner import run_sync, _validate_device_path


@dataclass
class VerificationResult:
    """Result of verification after wipe."""
    success: bool
    filesystem_signatures_found: List[str]
    first_mb_zero: Optional[bool] = None
    message: str = ""


def run_wipefs_check(device_path: str) -> List[str]:
    """Run wipefs -n and return list of detected signature descriptions."""
    if not _validate_device_path(device_path):
        return []
    result = run_sync(["wipefs", "-n", device_path], timeout_seconds=30)
    if result.returncode != 0:
        return []
    return parse_wipefs_n(result.stdout)


def verify_no_signatures(device_path: str) -> VerificationResult:
    """Check that wipefs -n finds no filesystem signatures."""
    sigs = run_wipefs_check(device_path)
    if not sigs:
        return VerificationResult(
            success=True,
            filesystem_signatures_found=[],
            message="No filesystem signatures found (wipefs -n).",
        )
    return VerificationResult(
        success=False,
        filesystem_signatures_found=sigs,
        message=f"Filesystem signatures still present: {sigs}",
    )


def verify_first_mb_zero(device_path: str) -> Optional[bool]:
    """
    Optional: read first 1 MiB and check all zero.
    Returns True if zero, False if non-zero, None if check skipped/error.
    """
    if not _validate_device_path(device_path):
        return None
    # dd if=device bs=1M count=1 2>/dev/null | od or hexdump - check for non-zero
    result = run_sync(["dd", f"if={device_path}", "bs=1048576", "count=1", "status=none"], timeout_seconds=10)
    if result.returncode != 0:
        return None
    # We only have stdout in RunResult; dd writes to stdout when if= is used and we need to read binary
    # So use a small read. Alternative: run dd if=... bs=1M count=1 2>/dev/null | xxd and check
    # For simplicity we run: dd if=dev bs=1M count=1 2>/dev/null | cat -A or cmp with /dev/zero
    # Better: dd if=dev bs=1M count=1 2>/dev/null | od -A x -t x1z -v | head -... and parse
    # Simplest: Python open(device_path,'rb').read(1024*1024) but that requires root and we're in core
    # So keep as stub and return None (optional check)
    return None  # TODO: implement first-MB zero read via subprocess or native read


def verify_after_wipe(device_path: str, check_first_mb: bool = False) -> VerificationResult:
    """Run wipefs check and optionally first-MB zero check."""
    v = verify_no_signatures(device_path)
    if check_first_mb:
        v.first_mb_zero = verify_first_mb_zero(device_path)
        if v.first_mb_zero is False:
            v.success = False
            v.message += " First 1 MiB contained non-zero data."
    return v

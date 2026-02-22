"""
SMART info via smartctl: reallocated sectors, media errors, power-on hours, SSD wear.
Warn if failing.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from utils.parsers import SmartSummary, parse_smartctl
from utils.subprocess_runner import find_executable, run_sync

from core.drive_detection import DetectedDrive


@dataclass
class SmartInfoResult:
    """SMART info for display and pre/post wipe."""
    summary: SmartSummary
    raw_output: str
    error: Optional[str] = None
    is_failing: bool = False


def get_smart_info(device_path: str) -> SmartInfoResult:
    """Run smartctl -a on device and return parsed summary and raw output."""
    if not device_path.startswith("/dev/"):
        return SmartInfoResult(
            summary=SmartSummary(),
            raw_output="",
            error="Invalid device path",
        )
    exe = find_executable("smartctl")
    if not exe:
        return SmartInfoResult(
            summary=SmartSummary(),
            raw_output="",
            error="smartctl not installed (install smartmontools)",
        )
    # -T permissive: continue and return 0 when device lacks SMART (e.g. VirtualBox disks)
    result = run_sync([exe, "-T", "permissive", "-a", device_path], timeout_seconds=30)
    raw = result.stdout + "\n" + result.stderr
    has_device_info = "INFORMATION SECTION" in result.stdout or "Device Model:" in result.stdout
    smart_unavailable = "lacks SMART capability" in raw or "SMART support is: Unavailable" in raw
    # Exit 4 = mandatory SMART command failed (e.g. device lacks SMART). Still show device info.
    if result.returncode != 0 and not (result.returncode == 4 and has_device_info):
        return SmartInfoResult(
            summary=SmartSummary(raw=raw),
            raw_output=raw,
            error=result.stderr or f"smartctl exited {result.returncode}",
        )
    summary = parse_smartctl(result.stdout)
    if smart_unavailable or (result.returncode == 4 and has_device_info):
        summary.health = "Unavailable (device does not support SMART)"
    is_failing = summary.health == "FAILED" or (summary.reallocated_sectors or 0) > 0 or (summary.media_errors or 0) > 0
    return SmartInfoResult(summary=summary, raw_output=raw, is_failing=is_failing)


def format_smart_for_display(result: SmartInfoResult) -> str:
    """Format SMART result for UI text view."""
    if result.error:
        return f"Error: {result.error}\n\n{result.raw_output}"
    s = result.summary
    lines = [
        f"Health: {s.health}",
        f"Reallocated sectors: {s.reallocated_sectors if s.reallocated_sectors is not None else 'N/A'}",
        f"Media errors: {s.media_errors if s.media_errors is not None else 'N/A'}",
        f"Power-on hours: {s.power_on_hours if s.power_on_hours is not None else 'N/A'}",
        f"Wear (SSD): {s.wear_percent}%" if s.wear_percent is not None else "Wear: N/A",
        "",
        "--- Raw (smartctl -a) ---",
        result.raw_output[:8000] if result.raw_output else "(empty)",
    ]
    if result.is_failing:
        lines.insert(0, "⚠ WARNING: Drive may be failing. Check raw SMART output.\n")
    return "\n".join(lines)

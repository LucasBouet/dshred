"""
Safety layer: root check, block mounted/root/swap, double confirmation, frozen state.
Critical: never auto-execute; never wipe system disk; validate device before commands.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from utils.subprocess_runner import _validate_device_path

# Module-level: we cache root device and mounts once per check
_root_device: Optional[str] = None
_mounts: list[tuple[str, str]] = []  # (device, mountpoint)


class SafetyError(Exception):
    """Raised when a safety check fails."""
    pass


def require_root() -> None:
    """Require root (uid 0). Raises SafetyError if not root."""
    if os.geteuid() != 0:
        raise SafetyError("This application must be run as root (e.g. sudo).")


def _read_mounts() -> list[tuple[str, str]]:
    """Read /proc/mounts for block device -> mountpoint."""
    out: list[tuple[str, str]] = []
    try:
        with open("/proc/mounts") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    device, mountpoint = parts[0], parts[1]
                    if device.startswith("/dev/"):
                        out.append((device, mountpoint))
    except OSError:
        pass
    return out


def _get_root_block_device() -> Optional[str]:
    """Determine root block device (e.g. /dev/sda2 or /dev/nvme0n1p2)."""
    try:
        st = os.stat("/")
        major, minor = os.major(st.st_dev), os.minor(st.st_dev)
        # Find block device with this dev number in /sys
        for blk in Path("/sys/block").iterdir():
            for part in [blk] + list(blk.glob(f"{blk.name}*")):
                try:
                    dev = (part / "dev").read_text().strip()
                    m, n = map(int, dev.split(":"))
                    if (m, n) == (major, minor):
                        return f"/dev/{part.name}"
                except (OSError, ValueError):
                    continue
    except OSError:
        pass
    return None


def refresh_system_state() -> None:
    """Refresh cached root device and mount list."""
    global _root_device, _mounts
    _root_device = _get_root_block_device()
    _mounts = _read_mounts()


def get_root_device() -> str:
    """Return root block device path (e.g. /dev/sda2)."""
    refresh_system_state()
    return _root_device or ""


def is_device_mounted(device_path: str) -> bool:
    """True if device or any of its partitions are mounted."""
    if not _validate_device_path(device_path):
        return True  # treat invalid as "mounted" to block
    refresh_system_state()
    base = Path(device_path).name
    for dev, _ in _mounts:
        d = Path(dev).name
        if d == base or d.startswith(base) or base.startswith(d.split("p")[0]):
            return True
    return False


def is_root_device(device_path: str) -> bool:
    """True if device is the root filesystem's block device or its parent disk."""
    if not _validate_device_path(device_path):
        return True
    refresh_system_state()
    root = _root_device or ""
    if not root:
        return False
    # Same device
    if Path(device_path).resolve() == Path(root).resolve():
        return True
    # Root is partition of this disk (e.g. root=/dev/sda2, device=/dev/sda)
    root_base = root.replace("/dev/", "").rstrip("0123456789p")
    dev_base = device_path.replace("/dev/", "").rstrip("0123456789p")
    return root_base == dev_base or root.startswith(device_path) or device_path.startswith(root.split("p")[0])


def is_swap_device(device_path: str) -> bool:
    """True if device is in use as swap."""
    if not _validate_device_path(device_path):
        return True
    try:
        with open("/proc/swaps") as f:
            for line in f:
                parts = line.split()
                if parts and parts[0] == device_path:
                    return True
    except OSError:
        pass
    return False


def validate_safe_to_wipe(device_path: str) -> None:
    """
    Raises SafetyError if device must not be wiped:
    - invalid path
    - mounted
    - root device (or disk containing root)
    - active swap
    """
    require_root()
    if not _validate_device_path(device_path):
        raise SafetyError(f"Invalid or unsafe device path: {device_path!r}")
    if is_device_mounted(device_path):
        raise SafetyError(f"Device {device_path} or its partitions are mounted. Unmount first.")
    if is_root_device(device_path):
        raise SafetyError("Cannot wipe the root device or the disk containing the running system.")
    if is_swap_device(device_path):
        raise SafetyError(f"Device {device_path} is in use as swap. Disable swap first.")


def device_exists(device_path: str) -> bool:
    """Check that block device exists and is a block device."""
    if not _validate_device_path(device_path):
        return False
    p = Path(device_path)
    return p.exists() and p.is_block_device()


def confirmation_phrase(device_path: str) -> str:
    """Exact phrase user must type to confirm: WIPE /dev/sdX."""
    return f"WIPE {device_path}"


def user_confirmation_matches(user_input: str, device_path: str) -> bool:
    """Return True only if user typed the exact confirmation phrase."""
    return user_input.strip() == confirmation_phrase(device_path)

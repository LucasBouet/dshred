"""
Drive detection via lsblk. Classify HDD, SATA SSD, NVMe, USB.
Display model, size, serial, transport; highlight removable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from utils.parsers import LsblkDevice, parse_lsblk
from utils.subprocess_runner import run_sync

# Prefer JSON for reliable parsing; fallback to column output
LSBLK_JSON_ARGS = [
    "lsblk", "-d", "-J",
    "-o", "NAME,ROTA,TRAN,MODEL,SIZE,SERIAL,TYPE",
]
LSBLK_HEADER_ARGS = [
    "lsblk", "-d",
    "-o", "NAME,ROTA,TRAN,MODEL,SIZE,SERIAL,TYPE",
]


class DriveType(str, Enum):
    HDD = "hdd"
    SATA_SSD = "sata_ssd"
    NVME = "nvme"
    USB = "usb"
    UNKNOWN = "unknown"


@dataclass
class DetectedDrive:
    """A single detected block disk with classification."""
    name: str
    path: str  # /dev/NAME
    drive_type: DriveType
    model: str
    size: str
    size_bytes: Optional[int]
    serial: str
    transport: str
    is_rotational: bool
    is_removable: bool = False
    _raw: Optional[LsblkDevice] = None

    @property
    def display_name(self) -> str:
        return f"{self.model} ({self.path})" if self.model and self.model != "—" else self.path


def _classify(dev: LsblkDevice) -> DriveType:
    if dev.transport == "nvme":
        return DriveType.NVME
    if dev.transport == "usb":
        return DriveType.USB
    if dev.transport == "sata":
        return DriveType.SATA_SSD if not dev.is_rotational else DriveType.HDD
    if dev.is_rotational:
        return DriveType.HDD
    return DriveType.UNKNOWN


def _is_removable(dev_path: str) -> bool:
    """Check /sys/block/.../removable."""
    name = dev_path.replace("/dev/", "").strip()
    if not name:
        return False
    try:
        p = f"/sys/block/{name}/removable"
        with open(p) as f:
            return f.read().strip() == "1"
    except (OSError, FileNotFoundError):
        return False


def run_lsblk() -> str:
    """Run lsblk and return stdout. Prefer JSON for parsing."""
    result = run_sync(LSBLK_JSON_ARGS, timeout_seconds=10)
    if result.returncode != 0:
        result = run_sync(LSBLK_HEADER_ARGS, timeout_seconds=10)
    if result.returncode != 0:
        return ""
    return result.stdout


def detect_drives() -> list[DetectedDrive]:
    """
    Detect block disks using lsblk. Returns list of DetectedDrive with type, model, size, serial.
    """
    stdout = run_lsblk()
    devices = parse_lsblk(stdout)
    drives: list[DetectedDrive] = []
    for dev in devices:
        path = f"/dev/{dev.name}"
        drive_type = _classify(dev)
        is_removable = _is_removable(path)
        drives.append(
            DetectedDrive(
                name=dev.name,
                path=path,
                drive_type=drive_type,
                model=dev.model or "—",
                size=dev.size or "—",
                size_bytes=dev.size_bytes,
                serial=dev.serial or "—",
                transport=dev.transport or "—",
                is_rotational=dev.is_rotational,
                is_removable=is_removable,
                _raw=dev,
            )
        )
    return drives

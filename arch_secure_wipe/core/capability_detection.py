"""
Capability detection: SATA (hdparm -I), NVMe (nvme id-ctrl / id-ns).
Detect security supported, frozen, enhanced secure erase, TCG Opal;
NVMe format/sanitize/crypto erase, FNA, namespace count.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from utils.parsers import (
    HdparmSecurity,
    NvmeCapabilities,
    build_nvme_capabilities,
    parse_hdparm_i,
    parse_nvme_id_ctrl,
)
from utils.subprocess_runner import find_executable, run_sync

from core.drive_detection import DriveType, DetectedDrive


class CapabilityKind(str, Enum):
    NONE = "none"
    SATA = "sata"
    NVME = "nvme"


@dataclass
class DriveCapabilities:
    """Unified capability view for UI and method selection."""
    kind: CapabilityKind
    # SATA
    security_supported: bool = False
    security_enabled: bool = False
    frozen: bool = False
    enhanced_secure_erase: bool = False
    tcg_opal: bool = False
    # NVMe
    format_support: bool = False
    sanitize_support: bool = False
    crypto_erase_support: bool = False
    nvme_fna: int = 0
    namespace_count: int = 0
    # Raw for advanced display
    raw_sata: Optional[str] = None
    raw_nvme_ctrl: Optional[str] = None
    raw_nvme_ns: Optional[str] = None
    error: Optional[str] = None


def detect_sata_capabilities(device_path: str) -> DriveCapabilities:
    """Run hdparm -I on device and parse security capabilities."""
    cap = DriveCapabilities(kind=CapabilityKind.SATA)
    if not device_path.startswith("/dev/"):
        cap.error = "Invalid device path"
        return cap
    exe = find_executable("hdparm")
    if not exe:
        cap.error = "hdparm not installed"
        return cap
    result = run_sync([exe, "-I", device_path], timeout_seconds=30)
    cap.raw_sata = result.stdout + "\n" + result.stderr
    if result.returncode != 0:
        cap.error = result.stderr or f"hdparm exited {result.returncode}"
        return cap
    h = parse_hdparm_i(result.stdout)
    cap.security_supported = h.supported
    cap.security_enabled = h.enabled
    cap.frozen = h.frozen
    cap.enhanced_secure_erase = h.enhanced_secure_erase
    cap.tcg_opal = h.tcg_opal
    return cap


def detect_nvme_capabilities(device_path: str) -> DriveCapabilities:
    """Run nvme id-ctrl and id-ns on device and parse capabilities."""
    cap = DriveCapabilities(kind=CapabilityKind.NVME)
    if not device_path.startswith("/dev/") or "nvme" not in device_path:
        cap.error = "Invalid NVMe device path"
        return cap
    exe = find_executable("nvme")
    if not exe:
        cap.error = "nvme-cli not installed"
        return cap
    # id-ctrl needs the controller device (e.g. /dev/nvme0), not the namespace (/dev/nvme0n1)
    base = device_path.replace("/dev/", "").strip()
    # Match controller name: nvme + digits (e.g. nvme0 from nvme0n1)
    ctrl_match = re.match(r"(nvme\d+)", base, re.IGNORECASE)
    if ctrl_match:
        ctrl_dev = f"/dev/{ctrl_match.group(1)}"
    else:
        ctrl_dev = device_path
    result_ctrl = run_sync([exe, "id-ctrl", ctrl_dev], timeout_seconds=10)
    result_ns = run_sync([exe, "id-ns", device_path], timeout_seconds=10) if device_path != ctrl_dev else None
    id_ctrl_out = result_ctrl.stdout if result_ctrl.returncode == 0 else ""
    id_ns_out = (result_ns.stdout if result_ns and result_ns.returncode == 0 else "") if result_ns else ""
    if not id_ctrl_out and result_ctrl.returncode != 0:
        cap.error = result_ctrl.stderr or f"nvme id-ctrl exited {result_ctrl.returncode}"
        cap.raw_nvme_ctrl = result_ctrl.stdout + "\n" + result_ctrl.stderr
        return cap
    nv = build_nvme_capabilities(id_ctrl_out, id_ns_out)
    cap.format_support = nv.format_support
    cap.sanitize_support = nv.sanitize_support
    cap.crypto_erase_support = nv.crypto_erase_support
    cap.nvme_fna = nv.fna
    cap.namespace_count = nv.namespace_count
    cap.raw_nvme_ctrl = id_ctrl_out
    cap.raw_nvme_ns = id_ns_out
    return cap


def detect_capabilities(drive: DetectedDrive) -> DriveCapabilities:
    """Dispatch to SATA or NVMe capability detection based on drive type."""
    if drive.drive_type == DriveType.NVME:
        return detect_nvme_capabilities(drive.path)
    if drive.drive_type in (DriveType.SATA_SSD, DriveType.HDD):
        return detect_sata_capabilities(drive.path)
    return DriveCapabilities(kind=CapabilityKind.NONE, error="Unknown drive type")

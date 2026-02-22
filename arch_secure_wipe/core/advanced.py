"""
Advanced features (stubs): LUKS header destroy, compliance presets, batch queue, dry-run, export certificate.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional


# --- LUKS header destroy (stub) ---
def luks_header_destroy_supported(device_path: str) -> bool:
    # TODO: Check for cryptsetup and LUKS header on device
    return False


def luks_header_destroy(device_path: str) -> tuple[bool, str]:
    # TODO: cryptsetup luksErase or overwrite LUKS header sector
    return False, "LUKS header destroy not implemented"


# --- Compliance presets (stub) ---
class CompliancePreset(str, Enum):
    NIST_CLEAR = "nist_clear"
    NIST_PURGE = "nist_purge"


def get_preset_method(preset: CompliancePreset) -> str:
    # TODO: Map NIST Clear/Purge to method and options
    return "overwrite"


def apply_compliance_preset(preset: CompliancePreset, device_path: str) -> tuple[bool, str]:
    # TODO: Apply preset (e.g. NIST Clear = clear; NIST Purge = purge with verification)
    return False, "Compliance presets not implemented"


# --- Batch wipe queue (stub) ---
@dataclass
class BatchWipeItem:
    device_path: str
    method: str
    status: str = "pending"


def batch_wipe_queue_add(device_path: str, method: str) -> None:
    # TODO: Add to queue
    pass


def batch_wipe_queue_run() -> List[tuple[bool, str]]:
    # TODO: Run queue sequentially, return list of (success, error) per item
    return []


# --- Dry-run (stub) ---
def set_dry_run(enabled: bool) -> None:
    # TODO: Global flag; when True, wipe executor logs command but does not run
    pass


def is_dry_run() -> bool:
    return False


# --- Export wipe certificate (stub) ---
def export_wipe_certificate_json(wipe_id: str, output_path: str) -> tuple[bool, str]:
    # TODO: Export log entry as JSON certificate
    return False, "Export certificate (JSON) not implemented"


def export_wipe_certificate_pdf(wipe_id: str, output_path: str) -> tuple[bool, str]:
    # TODO: PDF export (stub)
    return False, "Export certificate (PDF) not implemented"

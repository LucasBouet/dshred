"""
Method selection logic: suggest wipe method by drive type and capabilities.
User can override. Table: HDD→dd/shred, SATA SSD→ATA SE, NVMe→nvme format/sanitize.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional

from core.capability_detection import DriveCapabilities, CapabilityKind
from core.drive_detection import DetectedDrive, DriveType


class WipeMethod(str, Enum):
    # HDD
    DD_ZERO = "dd_zero"
    SHRED = "shred"
    # SATA
    ATA_SECURE_ERASE = "ata_secure_erase"
    ATA_ENHANCED_SECURE_ERASE = "ata_enhanced_secure_erase"
    # NVMe
    NVME_FORMAT_SES1 = "nvme_format_ses1"
    NVME_FORMAT_SES2 = "nvme_format_ses2"
    NVME_SANITIZE = "nvme_sanitize"
    # Fallback
    OVERWRITE = "overwrite"


@dataclass
class MethodSuggestion:
    """Suggested method with reason and optional alternatives."""
    primary: WipeMethod
    reason: str
    alternatives: List[WipeMethod] = None
    blocked: Optional[str] = None  # e.g. "frozen"

    def __post_init__(self) -> None:
        if self.alternatives is None:
            self.alternatives = []


def suggest_method(drive: DetectedDrive, caps: DriveCapabilities) -> MethodSuggestion:
    """
    Automatic suggestion:
    - HDD → dd or shred
    - SATA SSD → ATA Secure Erase (Enhanced if supported)
    - NVMe → nvme format; if crypto erase supported suggest crypto; if sanitize support suggest sanitize
    - If unsupported → fallback to overwrite
    """
    if drive.drive_type == DriveType.HDD:
        return MethodSuggestion(
            primary=WipeMethod.DD_ZERO,
            reason="HDD: overwrite with zeros is reliable.",
            alternatives=[WipeMethod.SHRED],
        )
    if drive.drive_type == DriveType.SATA_SSD:
        if caps.frozen:
            return MethodSuggestion(
                primary=WipeMethod.ATA_SECURE_ERASE,
                reason="SATA SSD: ATA Secure Erase recommended but drive is FROZEN. Suspend and resume (e.g. from another OS or after sleep) to unlock.",
                alternatives=[],
                blocked="Drive is in FROZEN state. Unfreeze before using ATA SE.",
            )
        if caps.enhanced_secure_erase and caps.security_supported:
            return MethodSuggestion(
                primary=WipeMethod.ATA_ENHANCED_SECURE_ERASE,
                reason="SATA SSD: Enhanced Secure Erase supported.",
                alternatives=[WipeMethod.ATA_SECURE_ERASE],
            )
        if caps.security_supported:
            return MethodSuggestion(
                primary=WipeMethod.ATA_SECURE_ERASE,
                reason="SATA SSD: ATA Secure Erase supported.",
                alternatives=[WipeMethod.ATA_ENHANCED_SECURE_ERASE] if caps.enhanced_secure_erase else [],
            )
        return MethodSuggestion(
            primary=WipeMethod.DD_ZERO,
            reason="SATA SSD: ATA SE not supported; fallback to overwrite.",
            alternatives=[WipeMethod.SHRED],
        )
    if drive.drive_type == DriveType.NVME:
        if caps.crypto_erase_support:
            return MethodSuggestion(
                primary=WipeMethod.NVME_FORMAT_SES2,
                reason="NVMe: Cryptographic Erase (SES=2) supported.",
                alternatives=[WipeMethod.NVME_FORMAT_SES1, WipeMethod.NVME_SANITIZE] if caps.sanitize_support else [WipeMethod.NVME_FORMAT_SES1],
            )
        if caps.sanitize_support:
            return MethodSuggestion(
                primary=WipeMethod.NVME_SANITIZE,
                reason="NVMe: Sanitize supported.",
                alternatives=[WipeMethod.NVME_FORMAT_SES1],
            )
        if caps.format_support:
            return MethodSuggestion(
                primary=WipeMethod.NVME_FORMAT_SES1,
                reason="NVMe: Format (Block Erase) supported.",
                alternatives=[],
            )
        return MethodSuggestion(
            primary=WipeMethod.DD_ZERO,
            reason="NVMe: Format/Sanitize not detected; fallback to overwrite.",
            alternatives=[WipeMethod.SHRED],
        )
    # USB / unknown
    return MethodSuggestion(
        primary=WipeMethod.DD_ZERO,
        reason="Drive type unknown or USB; overwrite recommended.",
        alternatives=[WipeMethod.SHRED],
    )


def get_available_methods(drive: DetectedDrive, caps: DriveCapabilities) -> List[WipeMethod]:
    """Return list of methods that are valid for this drive (for override selector)."""
    base: List[WipeMethod] = [WipeMethod.DD_ZERO, WipeMethod.SHRED]
    if drive.drive_type == DriveType.HDD:
        return base
    if drive.drive_type == DriveType.SATA_SSD:
        if caps.security_supported:
            base = [WipeMethod.ATA_SECURE_ERASE, WipeMethod.ATA_ENHANCED_SECURE_ERASE] + base
        return base
    if drive.drive_type == DriveType.NVME:
        if caps.format_support:
            base = [WipeMethod.NVME_FORMAT_SES1, WipeMethod.NVME_FORMAT_SES2] + base
        if caps.sanitize_support:
            base = [WipeMethod.NVME_SANITIZE] + base
        return base
    return base


def method_display_name(m: WipeMethod) -> str:
    """Human-readable label for UI."""
    return {
        WipeMethod.DD_ZERO: "Overwrite with zeros (dd)",
        WipeMethod.SHRED: "Shred (multi-pass)",
        WipeMethod.ATA_SECURE_ERASE: "ATA Secure Erase",
        WipeMethod.ATA_ENHANCED_SECURE_ERASE: "ATA Enhanced Secure Erase",
        WipeMethod.NVME_FORMAT_SES1: "NVMe Format (Block Erase, SES=1)",
        WipeMethod.NVME_FORMAT_SES2: "NVMe Format (Crypto Erase, SES=2)",
        WipeMethod.NVME_SANITIZE: "NVMe Sanitize",
        WipeMethod.OVERWRITE: "Overwrite",
    }.get(m, m.value)

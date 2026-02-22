"""
Parsers for lsblk, hdparm, nvme, smartctl, wipefs output.
No shell; consume pre-captured stdout strings.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Optional


# --- lsblk ---


@dataclass
class LsblkDevice:
    name: str
    rota: str  # "0" or "1"
    tran: str  # "sata" | "nvme" | "usb" | ""
    model: str
    size: str
    serial: str
    dev_type: str  # "disk" | "part" etc.
    # Derived
    is_rotational: bool = False
    transport: str = ""
    size_bytes: Optional[int] = None

    def __post_init__(self) -> None:
        self.is_rotational = self.rota.strip() == "1"
        self.transport = (self.tran or "").strip().lower()
        self.size_bytes = _parse_size_to_bytes(self.size)


def _parse_size_to_bytes(size_str: str) -> Optional[int]:
    """Parse lsblk SIZE (e.g. '512G', '1T') to approximate bytes."""
    if not size_str or not size_str.strip():
        return None
    s = size_str.strip().upper()
    mult = 1
    if s.endswith("G"):
        mult = 1024**3
        s = s[:-1]
    elif s.endswith("T"):
        mult = 1024**4
        s = s[:-1]
    elif s.endswith("M"):
        mult = 1024**2
        s = s[:-1]
    elif s.endswith("K"):
        mult = 1024
        s = s[:-1]
    try:
        return int(float(s) * mult)
    except ValueError:
        return None


def parse_lsblk_json(stdout: str) -> list[LsblkDevice]:
    """Parse lsblk -J -d -o NAME,ROTA,TRAN,MODEL,SIZE,SERIAL,TYPE output."""
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return []
    blockdevices = data.get("blockdevices") or []
    devices: list[LsblkDevice] = []
    for b in blockdevices:
        if (b.get("type") or "").lower() != "disk":
            continue
        name = (b.get("name") or "").strip()
        if not name:
            continue
        rota = str(b.get("rota", "")).strip()
        tran = (b.get("tran") or "").strip().lower()
        model = (b.get("model") or "").strip() or "—"
        sz = b.get("size")
        size = str(sz).strip() if sz is not None else "—"
        serial = (b.get("serial") or "").strip() or "—"
        dev_type = (b.get("type") or "disk").strip()
        devices.append(
            LsblkDevice(
                name=name,
                rota=rota,
                tran=tran,
                model=model,
                size=size,
                serial=serial,
                dev_type=dev_type,
            )
        )
    return devices


def parse_lsblk(stdout: str) -> list[LsblkDevice]:
    """
    Parse lsblk -d -o NAME,ROTA,TRAN,MODEL,SIZE,SERIAL,TYPE output.
    Tries JSON first if output starts with '{'; otherwise expects header line and columns.
    """
    s = stdout.strip()
    if s.startswith("{"):
        return parse_lsblk_json(stdout)
    lines = [l for l in s.splitlines() if l.strip()]
    if not lines:
        return []
    header = lines[0].upper()
    if "NAME" not in header or "ROTA" not in header:
        return []
    devices: list[LsblkDevice] = []
    for line in lines[1:]:
        parts = _split_lsblk_line(line)
        if len(parts) < 7:
            continue
        name, rota, tran, model, size, serial, dev_type = parts[0], parts[1], parts[2], parts[3], parts[4], parts[5], parts[6]
        if dev_type.upper() != "DISK":
            continue
        devices.append(
            LsblkDevice(
                name=name,
                rota=rota,
                tran=tran,
                model=model or "—",
                size=size or "—",
                serial=serial or "—",
                dev_type=dev_type,
            )
        )
    return devices


def _split_lsblk_line(line: str) -> list[str]:
    """Split lsblk line; lsblk uses space alignment, so we split on 2+ spaces or use simple split."""
    # lsblk -P gives KEY="val" which we don't use here; -o gives columns
    parts = re.split(r"\s{2,}", line.strip(), maxsplit=6)
    if len(parts) >= 7:
        return [p.strip() for p in parts[:7]]
    return line.split(None, 6) if line.strip() else []


# --- hdparm -I ---


@dataclass
class HdparmSecurity:
    supported: bool = False
    enabled: bool = False
    frozen: bool = False
    enhanced_secure_erase: bool = False
    tcg_opal: bool = False


def parse_hdparm_i(stdout: str) -> HdparmSecurity:
    """Parse hdparm -I /dev/sdX for security capabilities."""
    out = stdout.upper()
    supported = "SECURITY SUPPORTED" in out or "supported:\t\tyes" in out
    enabled = re.search(r"^\s*security:\s*([^\s]+)", stdout, re.MULTILINE | re.IGNORECASE)
    if enabled:
        enabled = "enabled" in (enabled.group(1) or "").lower()
    else:
        enabled = "SECURITY ENABLED" in out
    frozen = "FROZEN" in out or "frozen" in stdout
    enhanced = "ENHANCED ERASE" in out or "enhanced erase" in stdout.lower()
    tcg_opal = "TCG" in out and "OPAL" in out
    return HdparmSecurity(
        supported=supported,
        enabled=bool(enabled),
        frozen=frozen,
        enhanced_secure_erase=enhanced,
        tcg_opal=tcg_opal,
    )


# --- nvme id-ctrl / id-ns ---


@dataclass
class NvmeCapabilities:
    format_support: bool = False
    sanitize_support: bool = False
    crypto_erase_support: bool = False
    fna: int = 0
    namespace_count: int = 0
    raw_id_ctrl: str = ""
    raw_id_ns: str = ""


def parse_nvme_id_ctrl(stdout: str) -> dict[str, bool | int]:
    """Parse nvme id-ctrl for format/sanitize/crypto."""
    info: dict[str, bool | int] = {
        "format_support": False,
        "sanitize_support": False,
        "crypto_erase_support": False,
        "fna": 0,
        "nn": 0,
    }
    for line in stdout.splitlines():
        line = line.strip()
        if "Format NVM" in line or "fn" in line.lower():
            if ":" in line:
                val = line.split(":", 1)[-1].strip()
                info["format_support"] = "1" in val or "yes" in val.lower()
        if "Sanitize" in line or "sanitize" in line.lower():
            if ":" in line:
                val = line.split(":", 1)[-1].strip()
                info["sanitize_support"] = "1" in val or "yes" in val.lower()
        if "Crypto Erase" in line or "crypto" in line.lower():
            if ":" in line:
                val = line.split(":", 1)[-1].strip()
                info["crypto_erase_support"] = "1" in val or "yes" in val.lower()
        if "FNA" in line or "fna" in line.lower():
            if ":" in line:
                try:
                    info["fna"] = int(line.split(":")[-1].strip().split()[0], 16)
                except (ValueError, IndexError):
                    pass
        if "NN" in line and "namespace" not in line.lower():
            if ":" in line:
                try:
                    info["nn"] = int(line.split(":")[-1].strip(), 16)
                except (ValueError, IndexError):
                    pass
    return info


def parse_nvme_id_ns(stdout: str) -> dict[str, bool]:
    """Parse nvme id-ns if needed for format/sanitize per-ns."""
    return {"format_support": "LBA Format" in stdout or "lbaf" in stdout.lower()}


def build_nvme_capabilities(id_ctrl_stdout: str, id_ns_stdout: str = "") -> NvmeCapabilities:
    """Build NvmeCapabilities from id-ctrl and optional id-ns output."""
    ctrl = parse_nvme_id_ctrl(id_ctrl_stdout)
    ns = parse_nvme_id_ns(id_ns_stdout) if id_ns_stdout else {}
    return NvmeCapabilities(
        format_support=bool(ctrl.get("format_support") or ns.get("format_support")),
        sanitize_support=bool(ctrl.get("sanitize_support")),
        crypto_erase_support=bool(ctrl.get("crypto_erase_support")),
        fna=int(ctrl.get("fna") or 0),
        namespace_count=int(ctrl.get("nn") or 0),
        raw_id_ctrl=id_ctrl_stdout,
        raw_id_ns=id_ns_stdout,
    )


# --- smartctl ---


@dataclass
class SmartSummary:
    reallocated_sectors: Optional[int] = None
    media_errors: Optional[int] = None
    power_on_hours: Optional[int] = None
    wear_percent: Optional[int] = None
    health: str = "UNKNOWN"
    raw: str = ""


def parse_smartctl(stdout: str) -> SmartSummary:
    """Extract key SMART attributes from smartctl -a output."""
    raw = stdout
    realloc = None
    media_err = None
    pow_hrs = None
    wear = None
    health = "UNKNOWN"
    for line in stdout.splitlines():
        line_lower = line.lower()
        if "reallocated_sector" in line_lower or "reallocated sector" in line_lower:
            m = re.search(r"(\d+)\s*$", line)
            if m:
                realloc = int(m.group(1))
        if "media_and_interface" in line_lower or "media error" in line_lower:
            m = re.search(r"(\d+)\s*$", line)
            if m:
                media_err = int(m.group(1))
        if "power_on_hours" in line_lower or "power_on_hours" in line_lower:
            m = re.search(r"(\d+)\s*$", line)
            if m:
                pow_hrs = int(m.group(1))
        if "wear_leveling" in line_lower or "percentage_used" in line_lower or "wear" in line_lower:
            m = re.search(r"(\d+)\s*%?", line)
            if m:
                wear = int(m.group(1))
        if "overall-health" in line_lower or "health status" in line_lower:
            if "passed" in line_lower or "ok" in line_lower:
                health = "PASSED"
            elif "fail" in line_lower:
                health = "FAILED"
    return SmartSummary(
        reallocated_sectors=realloc,
        media_errors=media_err,
        power_on_hours=pow_hrs,
        wear_percent=wear,
        health=health,
        raw=raw,
    )


# --- wipefs ---


def parse_wipefs_n(stdout: str) -> list[str]:
    """Parse wipefs -n output; returns list of detected signature descriptions."""
    signatures: list[str] = []
    for line in stdout.strip().splitlines():
        line = line.strip()
        if line and not line.startswith("DEVICE"):
            # wipefs -n prints "device: offset type" or similar
            signatures.append(line)
    return signatures

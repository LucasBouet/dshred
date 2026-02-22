"""
Structured JSON logging for wipe operations.
Each log entry includes timestamp, drive info, method, duration, verification, UUID, SHA256.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

# Log directory: prefer XDG_STATE_HOME or fallback to ~/.local/state
def _log_dir() -> Path:
    d = Path(os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))) / "arch-secure-wipe"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class WipeLogEntry:
    wipe_id: str = ""
    timestamp: str = ""
    drive_model: str = ""
    drive_serial: str = ""
    device_path: str = ""
    method_used: str = ""
    duration_seconds: float = 0.0
    smart_before: Optional[dict[str, Any]] = None
    smart_after: Optional[dict[str, Any]] = None
    verification_result: Optional[dict[str, Any]] = None
    success: bool = False
    error: Optional[str] = None
    log_sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        # Exclude log_sha256 from the content we hash
        to_hash = {k: v for k, v in d.items() if k != "log_sha256"}
        payload = json.dumps(to_hash, sort_keys=True)
        d["log_sha256"] = hashlib.sha256(payload.encode()).hexdigest()
        return d

    def to_json(self) -> str:
        d = self.to_dict()
        return json.dumps(d, indent=2)

    def write_to_file(self) -> Path:
        """Append to logs file and return path. Thread-safe by single writer."""
        self.wipe_id = self.wipe_id or str(uuid.uuid4())
        self.timestamp = self.timestamp or datetime.now(tz=timezone.utc).isoformat()
        log_file = _log_dir() / "wipe_log.jsonl"
        line = json.dumps(self.to_dict()) + "\n"
        with open(log_file, "a") as f:
            f.write(line)
        return log_file


def create_wipe_log(
    device_path: str,
    drive_model: str,
    drive_serial: str,
    method_used: str,
    duration_seconds: float,
    success: bool,
    *,
    smart_before: Optional[dict[str, Any]] = None,
    smart_after: Optional[dict[str, Any]] = None,
    verification_result: Optional[dict[str, Any]] = None,
    error: Optional[str] = None,
) -> WipeLogEntry:
    """Create and persist a wipe log entry."""
    entry = WipeLogEntry(
        wipe_id=str(uuid.uuid4()),
        timestamp=datetime.now(tz=timezone.utc).isoformat(),
        drive_model=drive_model,
        drive_serial=drive_serial,
        device_path=device_path,
        method_used=method_used,
        duration_seconds=duration_seconds,
        smart_before=smart_before,
        smart_after=smart_after,
        verification_result=verification_result,
        success=success,
        error=error,
    )
    entry.write_to_file()
    return entry


def get_log_directory() -> Path:
    return _log_dir()


def list_recent_logs(limit: int = 100) -> list[dict[str, Any]]:
    """Read recent log lines from wipe_log.jsonl (newest last in file)."""
    log_file = _log_dir() / "wipe_log.jsonl"
    if not log_file.exists():
        return []
    entries: list[dict[str, Any]] = []
    with open(log_file) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries[-limit:] if limit else entries

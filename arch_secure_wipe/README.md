# Arch Secure Wipe

Production-grade GTK4 (PyGObject) application for Arch Linux to safely detect storage devices and perform secure erase operations depending on drive type (HDD, SATA SSD, NVMe).

**This is a destructive tool.** Safety and correctness are prioritized over speed. The application requires root and never auto-executes a wipe.

## Requirements

- Arch Linux (or compatible with util-linux, hdparm, nvme-cli, smartmontools)
- Python 3.10+
- GTK4 and PyGObject (system packages):

  ```bash
  sudo pacman -S python-gobject gtk4
  ```

- Optional for full functionality: `hdparm`, `nvme-cli`, `smartmontools`, `wipefs`, `dd`, `shred`

## Run

Must be run as root:

```bash
sudo python3 main.py
# or
sudo ./main.py
```

## Features

- **Drive detection**: HDD, SATA SSD, NVMe, USB via `lsblk` (JSON or column output)
- **Capability detection**: SATA (hdparm -I), NVMe (nvme id-ctrl/id-ns); security, frozen, sanitize, crypto erase
- **Method selection**: Automatic suggestion with user override (dd/shred, ATA SE, NVMe format/sanitize)
- **Wipe execution**: Async, with progress; supports dd, shred, ATA Secure/Enhanced Erase, NVMe format/sanitize
- **Safety**: Root required; blocks mounted/root/swap; double confirmation (type `WIPE /dev/sdX`)
- **Verification**: wipefs -n after wipe; optional first-MB zero check (stub)
- **SMART**: smartctl summary and raw output; failure warnings
- **Logging**: Structured JSON logs (timestamp, drive, method, duration, verification, UUID, SHA256) under `$XDG_STATE_HOME/arch-secure-wipe/`

## Project layout

- `main.py` – Entry point; enforces root
- `ui/` – Main window, dialogs (confirmation, progress, error/info)
- `core/` – Drive detection, capability detection, method selector, wipe executor, verification, SMART, logger, safety
- `utils/` – Subprocess runner, parsers (lsblk, hdparm, nvme, smartctl, wipefs)

## Advanced (stubs)

- LUKS header destroy
- Compliance presets (NIST Clear / NIST Purge)
- Batch wipe queue
- Dry-run mode
- Export wipe certificate (JSON/PDF)

## Safety rules

- Never auto-execute wipe; always require explicit user action
- Never allow wiping the current system disk
- Validate device path and existence before running commands
- Subprocess errors are caught and shown in the GUI

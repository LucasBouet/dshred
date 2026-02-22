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

The app must run as root and needs your desktop session (D-Bus, display) to show the GUI. Use one of:

```bash
# Preserve session so GTK can use D-Bus (recommended)
sudo -E env "PATH=$PATH" python3 main.py

# Or preserve only what the GUI needs
sudo --preserve-env=DBUS_SESSION_BUS_ADDRESS,DISPLAY,XAUTHORITY python3 main.py
```

Plain `sudo python3 main.py` often fails with “Unable to acquire session bus” because the root environment has no D-Bus session.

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

## Packaging / Distribution

To build an Arch package that others can install with `pacman -U`:

1. **From the project directory** (the one that contains `PKGBUILD`, `main.py`, etc.) run:
   ```bash
   makepkg -sf
   ```
   `-s` installs dependencies (python, gtk4, python-gobject); `-f` forces overwriting an existing package file.

2. You get a `.pkg.tar.zst` file (e.g. `arch-secure-wipe-1.0.0-1-any.pkg.tar.zst`). Share that file; others install with:
   ```bash
   sudo pacman -U arch-secure-wipe-1.0.0-1-any.pkg.tar.zst
   ```

3. **After installing**, users can run:
   - From the menu: **Arch Secure Wipe** (prompts for password via polkit).
   - From terminal: `arch-secure-wipe` (run with `sudo -E env "PATH=$PATH" arch-secure-wipe` if you need the session for D-Bus).

**Optional:** To publish on the AUR, add a `source` URL (e.g. GitHub release tarball), update `sha256sums`, and upload the PKGBUILD (and optionally `.SRCINFO` generated with `makepkg --printsrcinfo > .SRCINFO`).

## Safety rules

- Never auto-execute wipe; always require explicit user action
- Never allow wiping the current system disk
- Validate device path and existence before running commands
- Subprocess errors are caught and shown in the GUI

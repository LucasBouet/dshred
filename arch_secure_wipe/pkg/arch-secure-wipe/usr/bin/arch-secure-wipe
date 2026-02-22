#!/bin/sh
# Launcher for Arch Secure Wipe. When run via pkexec, pass session env so GTK/D-Bus works.
INSTALL_DIR="/usr/share/arch-secure-wipe"
export PYTHONPATH="${INSTALL_DIR}:${PYTHONPATH}"
exec python3 "${INSTALL_DIR}/main.py" "$@"

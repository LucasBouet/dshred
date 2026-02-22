#!/usr/bin/env python3
"""
Arch Secure Wipe - Production-grade secure erase for HDD, SATA SSD, NVMe.
Requires root. Destructive tool - safety and correctness over speed.
"""
from __future__ import annotations

import sys
import os

# Ensure we can import from project
_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)


def main() -> int:
    from core.safety import require_root, SafetyError
    from ui.main_window import ArchSecureWipeApp

    try:
        require_root()
    except SafetyError as e:
        print(f"Fatal: {e}", file=sys.stderr)
        return 1

    app = ArchSecureWipeApp(application_id="org.arch.securewipe")
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())

"""Entry point (also what PyInstaller builds)."""

import sys

from reimburse.ui.app import main

if __name__ == "__main__":
    sys.exit(main())

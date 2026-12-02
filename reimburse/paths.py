"""Where the app looks for config.json and keeps per-user data, on every OS."""

import os
import sys
from pathlib import Path

APP_NAME = "MetRocketryReimburse"


def app_dir() -> Path:
    """Folder holding the executable (frozen) or the project root (from source)."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        # macOS: .../Foo.app/Contents/MacOS/Foo -> folder containing Foo.app
        if sys.platform == "darwin" and exe.parent.name == "MacOS":
            return exe.parents[3]
        return exe.parent
    return Path(__file__).resolve().parent.parent


def resource(rel: str) -> Path:
    """A file bundled with the app (e.g. assets/icon.png). PyInstaller unpacks
    bundled files to sys._MEIPASS; from source they're in the project root."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / rel


def user_data_dir() -> Path:
    """Per-user writable folder (profile, logs). Created on first use."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    d = base / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d

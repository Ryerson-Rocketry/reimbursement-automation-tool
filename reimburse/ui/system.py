"""Open links and files in the user's own programs (browser, PDF viewer,
file manager), on every OS, from source or from the packaged app.

Why not just webbrowser.open / xdg-open: in the PyInstaller build on Linux,
the app runs with LD_LIBRARY_PATH pointing at its bundled libraries. Programs
started from it inherit that, load the wrong libraries and quietly fail, so
links and files never open. We start them with the environment the user had
before the app launched.
"""

import os
import subprocess
import sys
import webbrowser
from pathlib import Path


def _external_env() -> dict[str, str]:
    """The environment minus what PyInstaller changed for its own use."""
    env = dict(os.environ)
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle is None:                       # running from source: nothing changed
        return env
    for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        orig = env.pop(key + "_ORIG", None)  # PyInstaller saves the original here
        if orig is not None:
            env[key] = orig
        else:
            env.pop(key, None)
    for key in ("TCL_LIBRARY", "TK_LIBRARY"):  # point inside the bundle
        if env.get(key, "").startswith(bundle):
            env.pop(key)
    return env


def _launch(cmd: list[str]) -> None:
    subprocess.Popen(cmd, env=_external_env(), start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def open_path(path: Path | str) -> None:
    """Open a file or folder with its default program."""
    path = str(path)
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 (Windows only; unaffected by the issue)
    elif sys.platform == "darwin":
        _launch(["open", path])
    else:
        _launch(["xdg-open", path])


def open_url(url: str) -> None:
    """Open a web link in the default browser."""
    if sys.platform.startswith("linux") and getattr(sys, "frozen", False):
        try:
            _launch(["xdg-open", url])
            return
        except OSError:
            pass   # no xdg-open: fall back to Python's search for a browser
    webbrowser.open(url)

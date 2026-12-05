"""Main window."""

import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..config import ConfigError, import_config, load_config
from ..paths import resource
from ..profile import load_profile
from ..sheet_client import SheetClient
from .files_tab import FilesTab
from .items_tab import ItemsTab
from .profile_tab import ProfileTab
from .submit_tab import SubmitTab
from .widgets import Worker

TITLE = "MetRocketry Reimbursements"
SPLASH_MS = 500        # how long the team logo shows at startup


def set_window_icon(root: tk.Tk) -> None:
    """Window/taskbar icon from assets/icon.png (all platforms). Never fatal."""
    if sys.platform == "win32":
        # Own taskbar group/icon instead of Python's when run from source.
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "MetRocketry.Reimbursements")
        except Exception:
            pass
    # Tk loads the pre-sized PNGs itself (made by tools/make_icons.py).
    # Pillow's ImageTk isn't used: it fails inside the PyInstaller bundle.
    try:
        imgs = [tk.PhotoImage(master=root, file=str(resource(f"assets/icon-{s}.png")))
                for s in (256, 64, 32, 16)]
        root.iconphoto(True, *imgs)
        root._icon_images = imgs   # keep references or Tk drops the images
    except Exception:
        pass


def show_splash(root: tk.Tk) -> tk.Toplevel | None:
    """Borderless window with the team logo, centred on screen. Never fatal.
    assets/splash.png is a small copy of team-logo.png (tools/make_icons.py),
    so it appears instantly."""
    try:
        img = tk.PhotoImage(master=root, file=str(resource("assets/splash.png")))
        win = tk.Toplevel(root)
        win.overrideredirect(True)           # no title bar or border
        tk.Label(win, image=img, borderwidth=0).pack()
        win._img = img                       # keep a reference or Tk drops it
        w, h = img.width(), img.height()
        x = (win.winfo_screenwidth() - w) // 2
        y = (win.winfo_screenheight() - h) // 2
        win.geometry(f"{w}x{h}+{x}+{y}")
        win.lift()
        win.update()                         # draw it now, before the app is built
        return win
    except Exception:
        return None


class App(tk.Tk):
    def __init__(self, cfg: dict):
        super().__init__()
        self.withdraw()                      # hidden until the splash is done
        splash = show_splash(self)
        shown = time.monotonic()
        self.title(TITLE)
        set_window_icon(self)
        self.geometry("1100x760")
        self.minsize(820, 620)
        if sys.platform.startswith("linux"):
            ttk.Style(self).theme_use("clam")

        self.cfg = cfg
        self.profile = load_profile()
        self.options = {
            "categories": cfg.get("fallback_categories", []),
            "types": cfg.get("fallback_types", ["PCard", "Reimbursement", "Income"]),
            "currencies": cfg.get("fallback_currencies", ["CAD", "USD"]),
        }

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=6, pady=6)
        self.profile_tab = ProfileTab(self.notebook, self)
        self.items_tab = ItemsTab(self.notebook, self)
        self.files_tab = FilesTab(self.notebook, self)
        self.submit_tab = SubmitTab(self.notebook, self)
        for tab, text in ((self.profile_tab, "1. Profile"), (self.items_tab, "2. Items"),
                          (self.files_tab, "3. Receipts"), (self.submit_tab, "4. Review & Run")):
            self.notebook.add(tab, text=text)
        self.notebook.bind("<<NotebookTabChanged>>", lambda _: self.on_items_changed())

        self.status = ttk.Label(self, text="Loading dropdowns from Team Books...",
                                anchor="w", padding=(8, 2))
        self.status.pack(fill="x", side="bottom")

        if self.profile.missing():
            self.notebook.select(self.profile_tab)
        else:
            self.notebook.select(self.items_tab)
        self._load_options()

        def reveal():
            if splash is not None:
                splash.destroy()
            self.deiconify()
            self.lift()
            self.focus_force()
        # The window is built while the logo shows, so startup isn't slower.
        elapsed = int((time.monotonic() - shown) * 1000)
        self.after(max(0, SPLASH_MS - elapsed), reveal)

    def _load_options(self):
        sheet = SheetClient(self.cfg["apps_script_url"], self.cfg["apps_script_key"], timeout=30)

        def done(opts, err):
            if err is not None:
                self.status.config(text=f"Couldn't read dropdowns from the sheet, using "
                                        f"built-in lists ({err})", foreground="darkorange")
                return
            for k in ("categories", "types", "currencies"):
                if opts.get(k):
                    self.options[k] = opts[k]
            self.items_tab.set_options(self.options)
            self.status.config(text=f"Connected to Team Books tab '{opts['sheet']}'",
                               foreground="")

        Worker(self, lambda _log: sheet.get_options(), lambda _m: None, done)

    def on_items_changed(self):
        if hasattr(self, "submit_tab"):
            self.submit_tab.on_inputs_changed()

    def lock_inputs(self, locked: bool):
        """Once rows are written, items/receipts must not change for this run."""
        for tab in (self.profile_tab, self.items_tab, self.files_tab):
            self.notebook.tab(tab, state="disabled" if locked else "normal")


def ask_for_config(parent: tk.Misc, reason: str) -> dict | None:
    """Let the user pick config.json; it's checked and saved for next time.
    Returns the config, or None if they cancel."""
    msg = (f"{reason}\n\nThe app needs the team's config.json file (ask the finance "
           "lead or whoever set up the app). Choose it now? A copy is saved on this "
           "computer, so you only do this once.")
    while messagebox.askokcancel(TITLE, msg, parent=parent):
        path = filedialog.askopenfilename(
            parent=parent, title="Choose config.json",
            filetypes=[("Config file", "*.json"), ("All files", "*")])
        if not path:
            continue
        try:
            return import_config(path)
        except ConfigError as e:
            msg = f"That file didn't work:\n{e}\n\nChoose another file?"
    return None


def main() -> int:
    try:
        cfg = load_config()
    except ConfigError as e:
        root = tk.Tk()
        set_window_icon(root)
        root.withdraw()
        cfg = ask_for_config(root, str(e))
        root.destroy()
        if cfg is None:
            return 1
    App(cfg).mainloop()
    return 0

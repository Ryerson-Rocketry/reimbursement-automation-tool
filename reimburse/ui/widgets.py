"""Small reusable Tkinter pieces."""

import queue
import threading
import tkinter as tk
from tkinter import ttk
from typing import Callable

PAD = 6


class FilterCombobox(ttk.Combobox):
    """Combobox whose list narrows to entries containing the typed text."""

    def __init__(self, master, values: list[str], **kw):
        super().__init__(master, values=values, **kw)
        self._all = list(values)
        self.bind("<KeyRelease>", self._on_key)
        self.bind("<FocusOut>", self._on_focus_out)

    def set_values(self, values: list[str]) -> None:
        self._all = list(values)
        self["values"] = self._all

    def _on_key(self, event):
        if event.keysym in ("Up", "Down", "Return", "Escape", "Tab"):
            return
        text = self.get().lower()
        self["values"] = [v for v in self._all if text in v.lower()] or self._all

    def _on_focus_out(self, _):
        self["values"] = self._all

    def valid(self) -> bool:
        return self.get() in self._all


class Worker:
    """Run a function off the UI thread; deliver log lines and the result
    back on the UI thread (Tkinter isn't thread-safe)."""

    def __init__(self, root: tk.Misc, fn: Callable, on_log: Callable[[str], None],
                 on_done: Callable[[object, BaseException | None], None]):
        self.root, self.q = root, queue.Queue()
        self.on_log, self.on_done = on_log, on_done

        def target():
            try:
                res = fn(lambda msg: self.q.put(("log", msg)))
                self.q.put(("done", (res, None)))
            except BaseException as e:   # report everything to the UI
                self.q.put(("done", (None, e)))

        threading.Thread(target=target, daemon=True).start()
        self._poll()

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.on_log(payload)
                else:
                    self.on_done(*payload)
                    return
        except queue.Empty:
            pass
        self.root.after(100, self._poll)


def form_row(parent, row: int, label: str, widget: tk.Widget, hint: str = "") -> tk.Widget:
    ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=PAD, pady=3)
    widget.grid(row=row, column=1, sticky="ew", padx=PAD, pady=3)
    if hint:
        ttk.Label(parent, text=hint, foreground="gray").grid(
            row=row, column=2, sticky="w", padx=PAD)
    return widget

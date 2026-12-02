"""Tab 3: receipts / order confirmations to combine into one PDF."""

import os
import subprocess
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .. import pdf_builder
from .widgets import PAD

FILETYPES = [("PDFs and images", " ".join(f"*{e}" for e in sorted(pdf_builder.SUPPORTED_EXT))),
             ("All files", "*")]


def open_with_system(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 (Windows only)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class FilesTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.files: list[Path] = []

        ttk.Label(self, wraplength=700, justify="left", text=(
            "Add the documents for every item, in this order (they are combined into one "
            "PDF in the order listed below):\n"
            "  1. Invoice / receipt / order confirmation\n"
            "  2. Credit card or bank statement showing the purchase\n\n"
            "The statement must show the total amount, the company name and the last 4 "
            "digits of the card. On a bank statement, blur or black out everything that "
            "isn't about this purchase (other transactions, balances, account numbers).\n\n"
            "PDFs and images (photos, screenshots) both work. If any purchase was from a "
            "vendor outside Ontario, include its supporting documents here too.")).pack(anchor="w")

        mid = ttk.Frame(self)
        mid.pack(fill="both", expand=True, pady=PAD)
        self.lb = tk.Listbox(mid, height=12, activestyle="none")
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.lb.yview)
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")

        side = ttk.Frame(mid, padding=(PAD, 0))
        side.pack(side="left", fill="y")
        for text, cmd in (("Add files...", self._add), ("Remove", self._remove),
                          ("Move up", lambda: self._move(-1)),
                          ("Move down", lambda: self._move(1)),
                          ("Preview PDF", self._preview)):
            ttk.Button(side, text=text, command=cmd, width=14).pack(pady=2)

        self.count = ttk.Label(self, text="")
        self.count.pack(anchor="w")
        self.refresh()

    def _add(self):
        paths = filedialog.askopenfilenames(parent=self, title="Add receipts",
                                            filetypes=FILETYPES)
        bad = []
        for p in map(Path, paths):
            if p.suffix.lower() not in pdf_builder.SUPPORTED_EXT:
                bad.append(p.name)
            elif p not in self.files:
                self.files.append(p)
        if bad:
            messagebox.showwarning("Unsupported files",
                                   "Skipped (not a PDF or image):\n" + "\n".join(bad), parent=self)
        self.refresh()

    def _remove(self):
        for i in reversed(self.lb.curselection()):
            del self.files[i]
        self.refresh()

    def _move(self, delta: int):
        sel = self.lb.curselection()
        if not sel:
            return
        i = sel[0]
        j = i + delta
        if 0 <= j < len(self.files):
            self.files[i], self.files[j] = self.files[j], self.files[i]
            self.refresh()
            self.lb.selection_set(j)

    def _preview(self):
        if not self.files:
            return
        out = Path(tempfile.gettempdir()) / "reimbursement_preview.pdf"
        try:
            pdf_builder.combine(self.files, out)
        except pdf_builder.PdfBuildError as e:
            messagebox.showerror("Preview", str(e), parent=self)
            return
        open_with_system(out)

    def refresh(self):
        self.lb.delete(0, "end")
        for i, p in enumerate(self.files, 1):
            self.lb.insert("end", f"{i}. {p.name}    ({p.parent})")
        self.count.config(text=f"{len(self.files)} file(s)")
        self.app.on_items_changed()

    def reset(self):
        self.files = []
        self.refresh()

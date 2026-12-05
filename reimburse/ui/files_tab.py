"""Tab 3: receipts / statements, plus quotes when buying from outside Ontario.
Everything is combined into one supporting-documents PDF."""

import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .. import pdf_builder, workflow
from .system import open_path
from .widgets import PAD

FILETYPES = [("PDFs and images", " ".join(f"*{e}" for e in sorted(pdf_builder.SUPPORTED_EXT))),
             ("All files", "*")]


class FileList(ttk.Frame):
    """A list of files with Add / Remove (and optionally Move up / down)."""

    def __init__(self, master, title: str, on_change, height: int = 6,
                 reorder: bool = False, extra_buttons=()):
        super().__init__(master)
        self.files: list[Path] = []
        self.title, self.on_change = title, on_change
        self.lb = tk.Listbox(self, height=height, activestyle="none")
        sb = ttk.Scrollbar(self, orient="vertical", command=self.lb.yview)
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        side = ttk.Frame(self, padding=(PAD, 0, 0, 0))
        side.pack(side="left", fill="y")
        buttons = [("Add files...", self._add), ("Remove", self._remove)]
        if reorder:
            buttons += [("Move up", lambda: self._move(-1)), ("Move down", lambda: self._move(1))]
        for text, cmd in buttons + list(extra_buttons):
            ttk.Button(side, text=text, command=cmd, width=13).pack(pady=2)

    def _add(self):
        paths = filedialog.askopenfilenames(parent=self, title=self.title, filetypes=FILETYPES)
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
        i, j = sel[0], sel[0] + delta
        if 0 <= j < len(self.files):
            self.files[i], self.files[j] = self.files[j], self.files[i]
            self.refresh()
            self.lb.selection_set(j)

    def refresh(self):
        self.lb.delete(0, "end")
        for i, p in enumerate(self.files, 1):
            self.lb.insert("end", f"{i}. {p.name}    ({p.parent})")
        self.on_change()

    def reset(self):
        self.files = []
        self.refresh()


class FilesTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app

        ttk.Label(self, wraplength=1000, justify="left", text=(
            "Add the documents for every item, in this order (combined into one PDF):\n"
            "  1. Invoice / receipt / order confirmation\n"
            "  2. Credit card or bank statement showing the purchase: it must show the "
            "total amount, the company name and the last 4 digits of the card. On a bank "
            "statement, blur out everything that isn't about this purchase.\n"
            "PDFs and images (photos, screenshots) both work.")).pack(anchor="w")

        self.receipts = FileList(self, "Add receipts and statements", self._changed,
                                 height=7, reorder=True,
                                 extra_buttons=[("Preview PDF", self._preview)])
        self.receipts.pack(fill="both", expand=True, pady=PAD)

        # ---- vendors outside Ontario (BOBIA) ---------------------------------
        box = ttk.LabelFrame(self, text="Vendors outside Ontario", padding=PAD)
        box.pack(fill="x")
        self.outside = tk.BooleanVar(value=False)
        ttk.Checkbutton(box, text="Some purchases were from vendors based outside Ontario",
                        variable=self.outside, command=self._toggle_outside).pack(anchor="w")
        self.outside_box = ttk.Frame(box)
        ob = self.outside_box
        ob.columnconfigure(0, weight=1, uniform="q")
        ob.columnconfigure(1, weight=1, uniform="q")
        ttk.Label(ob, wraplength=1000, justify="left", foreground="gray", text=(
            "Ontario rules (BOBIA) need a quote from the non-Ontario vendor AND one from an "
            "Ontario vendor. These go in the form's own supporting-documentation field "
            "(not the receipts PDF).")).grid(row=0, column=0, columnspan=2, sticky="w")
        self.mode = tk.StringVar(value="quotes")
        modes = ttk.Frame(ob)
        modes.grid(row=1, column=0, columnspan=2, sticky="w", pady=PAD)
        for value, text in (("quotes", "Quotes from both vendors"),
                            ("unavailable", "Not available from any Ontario vendor"),
                            ("exempt", "BOBIA-exempt")):
            ttk.Radiobutton(modes, text=text, value=value, variable=self.mode,
                            command=self._layout_outside).pack(side="left", padx=(0, PAD * 2))

        self.non_lbl = ttk.Label(ob, text="Quote(s) from the non-Ontario vendor *")
        self.on_lbl = ttk.Label(ob, text="Quote(s) from an Ontario vendor *")
        self.non_ontario = FileList(ob, "Add non-Ontario vendor quotes", self._changed, height=3)
        self.ontario = FileList(ob, "Add Ontario vendor quotes", self._changed, height=3)
        self.reason_lbl = ttk.Label(ob, text="")
        self.reason = tk.StringVar()
        self.reason.trace_add("write", lambda *_: self._changed())
        self.reason_entry = ttk.Entry(ob, textvariable=self.reason)
        self._layout_outside()

        self.count = ttk.Label(self, text="")
        self.count.pack(anchor="w", pady=(PAD, 0))
        self._changed()

    # ---- state -------------------------------------------------------------

    @property
    def files(self) -> list[Path]:
        """Receipts and statements (kept for the other tabs)."""
        return self.receipts.files

    def outside_docs(self) -> workflow.OutsideOntarioDocs | None:
        if not self.outside.get():
            return None
        mode = self.mode.get()
        return workflow.OutsideOntarioDocs(
            mode=mode,
            non_ontario_quotes=[] if mode == "exempt" else list(self.non_ontario.files),
            ontario_quotes=list(self.ontario.files) if mode == "quotes" else [],
            reason=self.reason.get().strip() if mode != "quotes" else "")

    def problems(self) -> list[str]:
        out = []
        if not self.files:
            out.append("No receipts added")
        if self.outside.get():
            mode = self.mode.get()
            if mode != "exempt" and not self.non_ontario.files:
                out.append("Outside Ontario: add the non-Ontario vendor's quote")
            if mode == "quotes" and not self.ontario.files:
                out.append("Outside Ontario: add an Ontario vendor's quote (or choose "
                           "'Not available from any Ontario vendor' / 'BOBIA-exempt')")
            if mode != "quotes" and not self.reason.get().strip():
                out.append("Outside Ontario: give the reason "
                           + ("it's BOBIA-exempt" if mode == "exempt"
                              else "it's not available from an Ontario vendor"))
        return out

    def _layout_outside(self):
        """Show only what the chosen option needs."""
        mode = self.mode.get()
        for w in (self.non_lbl, self.on_lbl, self.non_ontario, self.ontario,
                  self.reason_lbl, self.reason_entry):
            w.grid_remove()
        if mode != "exempt":
            self.non_lbl.grid(row=2, column=0, sticky="w")
            self.non_ontario.grid(row=3, column=0, sticky="nsew")
        if mode == "quotes":
            self.on_lbl.grid(row=2, column=1, sticky="w", padx=(PAD * 2, 0))
            self.ontario.grid(row=3, column=1, sticky="nsew", padx=(PAD * 2, 0))
        else:
            col, span = (1, 1) if mode == "unavailable" else (0, 2)
            pad = (PAD * 2, 0) if col == 1 else 0
            self.reason_lbl.config(text=(
                "Why isn't it available from any Ontario vendor? *" if mode == "unavailable"
                else "Why is this purchase BOBIA-exempt? *"))
            self.reason_lbl.grid(row=2, column=col, columnspan=span, sticky="w", padx=pad)
            self.reason_entry.grid(row=3, column=col, columnspan=span, sticky="new", padx=pad)
        self._changed()

    def _toggle_outside(self):
        if self.outside.get():
            self.outside_box.pack(fill="x", pady=(PAD, 0))
        else:
            self.outside_box.pack_forget()
        self._changed()

    def _changed(self):
        if not hasattr(self, "count"):
            return            # still building the tab
        text = f"{len(self.files)} receipt file(s)"
        if self.outside.get():
            mode = self.mode.get()
            if mode == "exempt":
                text += ", outside Ontario: BOBIA-exempt"
            else:
                text += f", {len(self.non_ontario.files)} non-Ontario quote(s), " + (
                    f"{len(self.ontario.files)} Ontario quote(s)" if mode == "quotes"
                    else "not available in Ontario")
        self.count.config(text=text)
        self.app.on_items_changed()

    def _preview(self):
        """Combine the receipts and statements exactly as they will be submitted."""
        if not self.files:
            return
        out = Path(tempfile.gettempdir()) / "reimbursement_preview.pdf"
        try:
            pdf_builder.combine(self.files, out)
        except pdf_builder.PdfBuildError as e:
            messagebox.showerror("Preview", str(e), parent=self)
            return
        open_path(out)

    def reset(self):
        self.outside.set(False)
        self.mode.set("quotes")
        self.reason.set("")
        for fl in (self.receipts, self.non_ontario, self.ontario):
            fl.files = []
            fl.lb.delete(0, "end")
        self._layout_outside()
        self._toggle_outside()

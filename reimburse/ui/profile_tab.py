"""Tab 1: payee details (saved for next time) and the Atlassian token."""

import tkinter as tk
from tkinter import messagebox, ttk

from ..config import find_config
from ..jira_client import PROVINCES, delete_token, get_token
from ..profile import Profile, save_profile
from .token_dialog import TokenDialog
from .widgets import PAD, form_row

FIELDS = [  # (attribute, label, hint)
    ("first_name", "Legal first name", "as on your student record"),
    ("last_name", "Legal last name", ""),
    ("preferred_name", "Preferred name", "your name in Team Books and the file name"),
    ("tmu_email", "TMU email", "also your Atlassian login"),
    ("student_id", "Student ID", ""),
    ("street_address", "Street address", ""),
    ("unit_number", "Unit number", "only if apartment"),
    ("city", "City", ""),
    ("postal_code", "Postal code", ""),
]


class ProfileTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        p = app.profile
        self.vars: dict[str, tk.Variable] = {}

        box = ttk.LabelFrame(self, text="Payee details (saved on this computer)", padding=PAD)
        box.pack(fill="x")
        box.columnconfigure(1, weight=1)
        row = 0
        for attr, label, hint in FIELDS:
            v = self.vars[attr] = tk.StringVar(value=getattr(p, attr))
            w = form_row(box, row, label, ttk.Entry(box, textvariable=v, width=40), hint)
            if attr == "unit_number":
                self.unit_entry = w
            row += 1
            if attr == "street_address":
                v = self.vars["is_apartment"] = tk.BooleanVar(value=p.is_apartment)
                form_row(box, row, "", ttk.Checkbutton(
                    box, text="This is an apartment", variable=v,
                    command=self._toggle_unit))
                row += 1
        v = self.vars["province"] = tk.StringVar(value=p.province)
        form_row(box, row, "Province", ttk.Combobox(
            box, textvariable=v, values=list(PROVINCES), state="readonly"))
        self._toggle_unit()

        ttk.Button(self, text="Save profile", command=self.save).pack(anchor="e", pady=PAD)

        tok = ttk.LabelFrame(self, text="Atlassian API token", padding=PAD)
        tok.pack(fill="x", pady=(PAD, 0))
        self.token_status = ttk.Label(tok, text="")
        self.token_status.pack(side="left")
        ttk.Button(tok, text="Remove", command=self._remove_token).pack(side="right")
        ttk.Button(tok, text="Set up / replace token",
                   command=self.open_token_dialog).pack(side="right", padx=PAD)
        self.refresh_token_status()

        conf = ttk.LabelFrame(self, text="Team settings (config.json)", padding=PAD)
        conf.pack(fill="x", pady=(PAD, 0))
        ttk.Label(conf, text=f"Using: {find_config()}", foreground="gray").pack(side="left")
        ttk.Button(conf, text="Replace...", command=self._replace_config).pack(side="right")
        self.vars["tmu_email"].trace_add("write", lambda *_: self.refresh_token_status())

    def _replace_config(self):
        from .app import ask_for_config   # avoid a circular import at load time
        if ask_for_config(self, "Replace the team settings file (for example after "
                                "the key changed)."):
            messagebox.showinfo("Team settings", "Saved. Restart the app to use it.",
                                parent=self)

    def _toggle_unit(self):
        self.unit_entry.state(["!disabled"] if self.vars["is_apartment"].get() else ["disabled"])

    def read(self) -> Profile:
        """Profile from the form (not saved)."""
        p = Profile(**{k: (v.get().strip() if isinstance(v.get(), str) else v.get())
                       for k, v in self.vars.items()})
        p.last_account_code = self.app.profile.last_account_code
        return p

    def save(self, quiet: bool = False) -> bool:
        p = self.read()
        if "@" not in p.tmu_email:
            messagebox.showerror("Profile", "Enter your TMU email.", parent=self)
            return False
        old_email = self.app.profile.tmu_email
        save_profile(p)
        self.app.profile = p
        if p.tmu_email != old_email:
            self.refresh_token_status()
        if not quiet:
            missing = p.missing()
            msg = "Saved." + (f"\n\nStill needed before submitting: {', '.join(missing)}"
                              if missing else "")
            messagebox.showinfo("Profile", msg, parent=self)
        return True

    def refresh_token_status(self):
        email = self.vars["tmu_email"].get().strip()
        if "@" not in email:
            text, color = "Enter your TMU email above first.", "gray"
        elif get_token(email):
            text, color = f"Saved for {email}", "green"
        else:
            text, color = "Not set up yet", "red"
        self.token_status.config(text=text, foreground=color)

    def open_token_dialog(self):
        if not self.save(quiet=True):
            return
        TokenDialog(self.winfo_toplevel(), self.app.cfg, self.app.profile.tmu_email,
                    self.refresh_token_status)

    def _remove_token(self):
        email = self.app.profile.tmu_email
        if email and messagebox.askyesno("Remove token",
                                         f"Remove the saved token for {email}?", parent=self):
            delete_token(email)
            self.refresh_token_status()

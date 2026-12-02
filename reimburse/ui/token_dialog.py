"""First-run / expired-token dialog for the Atlassian API token."""

import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from ..jira_client import TOKEN_PAGE, AuthError, JiraClient, save_token
from .widgets import PAD, Worker

INSTRUCTIONS = (
    "The app submits reimbursements to the FEAS Jira portal as you, using a "
    "personal Atlassian API token.\n\n"
    "1. Click 'Open token page' and sign in with your TMU account.\n"
    "2. Click 'Create API token', name it e.g. 'Reimbursement app', and pick "
    "the longest expiry allowed.\n"
    "3. Copy the token, paste it below, and click 'Check and save'.\n\n"
    "The token is stored in your computer's password store (not in a file). "
    "When it expires the app will ask for a new one."
)


class TokenDialog(tk.Toplevel):
    def __init__(self, master, cfg: dict, email: str, on_saved):
        super().__init__(master)
        self.title("Atlassian API token")
        self.cfg, self.email, self.on_saved = cfg, email, on_saved
        self.transient(master)
        self.resizable(False, False)

        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=INSTRUCTIONS, wraplength=440, justify="left").grid(
            row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(f, text=f"Atlassian login: {email}").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(PAD, 0))
        ttk.Button(f, text="Open token page",
                   command=lambda: webbrowser.open(TOKEN_PAGE)).grid(
            row=2, column=0, sticky="w", pady=PAD)

        self.token = tk.StringVar()
        e = ttk.Entry(f, textvariable=self.token, show="•", width=50)
        e.grid(row=3, column=0, columnspan=2, sticky="ew")
        e.focus_set()

        self.status = ttk.Label(f, text="")
        self.status.grid(row=4, column=0, columnspan=2, sticky="w", pady=PAD)
        self.btn = ttk.Button(f, text="Check and save", command=self._check)
        self.btn.grid(row=5, column=1, sticky="e")
        ttk.Button(f, text="Cancel", command=self.destroy).grid(row=5, column=0, sticky="w")
        self.bind("<Return>", lambda _: self._check())
        self.grab_set()

    def _check(self):
        token = self.token.get().strip()
        if not token:
            return
        self.btn.state(["disabled"])
        self.status.config(text="Checking with Jira...", foreground="")

        def work(_log):
            JiraClient(self.cfg["jira_site"], self.email, token,
                       self.cfg["jira_service_desk_id"],
                       self.cfg["jira_request_type_id"]).validate()
            save_token(self.email, token)

        def done(_res, err):
            if not self.winfo_exists():
                return
            self.btn.state(["!disabled"])
            if err is None:
                messagebox.showinfo("Token saved", "Token is valid and saved.", parent=self)
                self.on_saved()
                self.destroy()
            elif isinstance(err, AuthError):
                self.status.config(text="Jira rejected this token. Check the email in "
                                   "your profile and the token, then try again.",
                                   foreground="red")
            else:
                self.status.config(text=f"Error: {err}", foreground="red")

        Worker(self, work, lambda _m: None, done)

"""Tab 4: review, certifications, and run the pipeline."""

import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

from .. import workflow
from ..codes import ACTIVITY_CODE
from ..jira_client import ACTIVITY_CODE_RE, AuthError, JointPurchase, get_token
from ..models import describe, total
from .system import open_path, open_url
from .profile_tab import FIELDS as PROFILE_FIELDS
from .widgets import PAD, Worker

CERTIFICATIONS = [
    "I have not requested or received reimbursement for these receipts from any "
    "other organization, internal or external to TMU.",
    "I will not submit these receipts to any other organization, internal or "
    "external to TMU, for reimbursement.",
    "I have uploaded all supporting documentation, including bank statements and "
    "receipts, in one PDF file.",
    "I have uploaded the reimbursement summary in Excel format.",
]


class SubmitTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.state: workflow.RunState | None = None
        self.desc_edited = False
        self.dry_run = not app.cfg.get("jira_submit_enabled", False)

        cols = ttk.Frame(self)
        cols.pack(fill="x")
        cols.columnconfigure(0, weight=1, uniform="cols")   # equal halves
        cols.columnconfigure(1, weight=1, uniform="cols")

        chk = ttk.LabelFrame(cols, text="Checklist", padding=PAD)
        chk.grid(row=0, column=0, sticky="nsew", padx=(0, PAD))
        self.check_lbl = ttk.Label(chk, text="", justify="left")
        self.check_lbl.pack(anchor="w", fill="x")
        self.check_lbl.bind("<Configure>", lambda e: self.check_lbl.config(
            wraplength=max(e.width, 200)))

        form = ttk.LabelFrame(cols, text="Form answers", padding=PAD)
        form.grid(row=0, column=1, sticky="nsew")
        ttk.Label(form, text=f"Student group: SA52 - MetRocketry (activity code {ACTIVITY_CODE})"
                  ).pack(anchor="w")
        ttk.Label(form, text="Filling out on behalf of someone else: No").pack(anchor="w")
        self.outside_lbl = ttk.Label(form, text="")     # set from the Receipts tab
        self.outside_lbl.pack(anchor="w")

        # "Is this a joint purchase?" (required; Yes asks three more questions)
        jrow = ttk.Frame(form)
        jrow.pack(anchor="w", pady=(PAD, 0))
        ttk.Label(jrow, text="Is this a joint purchase? *").pack(side="left")
        self.joint = tk.StringVar(value="No")
        for v in ("No", "Yes"):
            ttk.Radiobutton(jrow, text=v, value=v, variable=self.joint,
                            command=self._toggle_joint).pack(side="left", padx=(PAD, 0))
        ttk.Label(form, text="(collab with MUES Internal or another student group)",
                  foreground="gray").pack(anchor="w")
        self.joint_box = ttk.Frame(form)
        self.joint_box.columnconfigure(1, weight=1)
        self.joint_partner, self.joint_code = tk.StringVar(), tk.StringVar()
        self.joint_split, self.joint_other = tk.StringVar(value="equal"), tk.StringVar()
        # Row 0: partner + their code; row 1: split. Kept to two rows so the
        # tab still fits on short screens.
        ttk.Label(self.joint_box, text="With").grid(row=0, column=0, sticky="w")
        ttk.Entry(self.joint_box, textvariable=self.joint_partner).grid(
            row=0, column=1, sticky="ew", padx=PAD)
        ttk.Label(self.joint_box, text="Their code").grid(row=0, column=2, sticky="w")
        ttk.Entry(self.joint_box, textvariable=self.joint_code, width=6).grid(
            row=0, column=3, sticky="w", padx=(PAD, 0))
        ttk.Label(self.joint_box, text="Split").grid(row=1, column=0, sticky="w", pady=(3, 0))
        srow = ttk.Frame(self.joint_box)
        srow.grid(row=1, column=1, columnspan=3, sticky="ew", padx=(PAD, 0), pady=(3, 0))
        ttk.Radiobutton(srow, text="Equal (50%)", value="equal",
                        variable=self.joint_split).pack(side="left")
        ttk.Radiobutton(srow, text="Other:", value="other",
                        variable=self.joint_split).pack(side="left", padx=(PAD, 0))
        ttk.Entry(srow, textvariable=self.joint_other).pack(side="left", fill="x", expand=True)
        for var in (self.joint_partner, self.joint_code, self.joint_split, self.joint_other):
            var.trace_add("write", lambda *_: self.on_inputs_changed())

        ttk.Label(self, text="Description and justification of purchases "
                  "(sent on the form; edit if needed):").pack(anchor="w", pady=(PAD, 0))
        self.desc = tk.Text(self, height=4, wrap="word", font="TkDefaultFont")
        self.desc.pack(fill="x")
        self.desc.bind("<Key>", lambda _: setattr(self, "desc_edited", True))

        cert = ttk.LabelFrame(self, text="Certifications", padding=PAD)
        cert.pack(fill="x", pady=(PAD, 0))
        cert.columnconfigure(1, weight=1)
        self.certs = []
        for r, text in enumerate(CERTIFICATIONS):
            v = tk.BooleanVar(value=True)
            ttk.Checkbutton(cert, variable=v, command=self.on_inputs_changed).grid(
                row=r, column=0, sticky="nw")
            lbl = ttk.Label(cert, text=text, justify="left")
            lbl.grid(row=r, column=1, sticky="w")
            # Re-wrap to the available width when the window resizes.
            lbl.bind("<Configure>", lambda e, l=lbl: l.config(wraplength=max(e.width, 200)))
            self.certs.append(v)

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=PAD)
        mode = ("DRY RUN: fills the sheet and makes the summary, but does NOT send "
                "the Jira request" if self.dry_run else "LIVE: submits to Jira")
        ttk.Label(bar, text=mode, foreground="darkorange" if self.dry_run else "red"
                  ).pack(side="left")
        self.run_btn = ttk.Button(bar, text="Run", command=self._run)
        self.run_btn.pack(side="right")
        self.new_btn = ttk.Button(bar, text="Start new reimbursement", command=self._new)
        self.folder_btn = ttk.Button(bar, text="Open saved files", command=self._open_folder)
        self.drive_btn = ttk.Button(bar, text="Open summary in Drive", command=self._open_drive)

        self.log = scrolledtext.ScrolledText(self, height=6, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True)
        self.on_inputs_changed()

    # ---- readiness ---------------------------------------------------------

    def problems(self) -> list[str]:
        p, out = self.app.profile, []
        if p.missing():
            labels = {attr: label for attr, label, _ in PROFILE_FIELDS}
            labels["province"] = "Province"
            out.append("Profile incomplete: " + ", ".join(labels.get(m, m) for m in p.missing()))
        if p.tmu_email and not get_token(p.tmu_email):
            out.append("Atlassian token not set up (Profile tab)")
        if not self.app.items_tab.items:
            out.append("No items added")
        out += self.app.files_tab.problems()
        if not all(v.get() for v in self.certs):
            out.append("All certifications must be ticked")
        if self.joint.get() == "Yes":
            if not self.joint_partner.get().strip():
                out.append("Joint purchase: who you're collaborating with")
            if not ACTIVITY_CODE_RE.match(self.joint_code.get().strip()):
                out.append("Joint purchase: their activity code (SAxx or SBxx, e.g. SA51)")
            if self.joint_split.get() == "other" and not self.joint_other.get().strip():
                out.append("Joint purchase: describe the split")
        return out

    def _toggle_joint(self):
        if self.joint.get() == "Yes":
            self.joint_box.pack(fill="x", pady=(PAD // 2, 0))
        else:
            self.joint_box.pack_forget()
        self.on_inputs_changed()

    def joint_answer(self) -> JointPurchase | None:
        if self.joint.get() != "Yes":
            return None
        return JointPurchase(
            partner=self.joint_partner.get().strip(),
            activity_code=self.joint_code.get().strip().upper(),
            split=self.joint_other.get().strip() if self.joint_split.get() == "other" else "")

    def on_inputs_changed(self):
        items = self.app.items_tab.items if hasattr(self.app, "items_tab") else []
        files = self.app.files_tab.files if hasattr(self.app, "files_tab") else []
        if not self.desc_edited:
            self.desc.delete("1.0", "end")
            self.desc.insert("1.0", describe(items))
        lines = [f"{len(items)} item(s), total ${total(items):,.2f}",
                 f"{len(files)} receipt file(s)"]
        probs = self.problems() if hasattr(self.app, "files_tab") else []
        lines += [f"✗ {x}" for x in probs] or ["✓ Ready"]
        self.check_lbl.config(text="\n".join(lines))
        docs = self.app.files_tab.outside_docs() if hasattr(self.app, "files_tab") else None
        self.outside_lbl.config(text="Vendors outside Ontario: " + (
            "No" if docs is None else "Yes (BOBIA-exempt)" if docs.mode == "exempt"
            else "Yes, documents from the Receipts tab"))

    # ---- run ---------------------------------------------------------------

    def _write(self, msg: str):
        self.log.configure(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _run(self):
        self.app.profile_tab.save(quiet=True)
        self.on_inputs_changed()
        probs = self.problems()
        if probs:
            messagebox.showerror("Not ready", "\n".join(probs), parent=self)
            return
        items = self.app.items_tab.items
        if self.state is None:
            what = ("This will:\n"
                    f"• add {len(items)} row(s) to Team Books\n"
                    "• create the summary sheet in Drive\n"
                    "• upload the PDF and Excel summary to Jira\n")
            what += ("• NOT send the Jira request (dry run)" if self.dry_run else
                     f"• SUBMIT a reimbursement request for ${total(items):,.2f}")
            if not messagebox.askokcancel("Confirm", what, parent=self):
                return
            self.state = workflow.RunState()
        sub = workflow.Submission(
            profile=self.app.profile, items=list(items),
            receipts=list(self.app.files_tab.files),
            description=self.desc.get("1.0", "end").strip(),
            outside_ontario_docs=self.app.files_tab.outside_docs(),
            joint=self.joint_answer())
        token = get_token(self.app.profile.tmu_email)
        self.app.lock_inputs(True)
        self.run_btn.state(["disabled"])
        self._write("-" * 40)

        def work(log):
            return workflow.run(self.app.cfg, sub, token, self.state, self.dry_run, log)

        Worker(self, work, self._write, self._done)

    def _done(self, _state, err):
        self.run_btn.state(["!disabled"])
        if self.state and self.state.out_dir:
            self.folder_btn.pack(side="right", padx=PAD)
        if self.state and self.state.summary:
            self.drive_btn.pack(side="right")
        if err is None:
            self.run_btn.pack_forget()
            self.new_btn.pack(side="right", padx=PAD)
            messagebox.showinfo("Finished", "Dry run finished." if self.dry_run else
                                f"Submitted as {self.state.issue_key}.", parent=self)
            return
        self._write(f"ERROR: {err}")
        if isinstance(err, AuthError):
            self._write("Your Atlassian token was rejected; set it up again on the Profile tab.")
        if self.state and self.state.rows is None:
            # Nothing written yet: inputs can still be edited.
            self.state = None
            self.app.lock_inputs(False)
            self.run_btn.config(text="Run")
        else:
            self.run_btn.config(text="Retry")
            self._write("Click Retry to continue from the failed step "
                        "(steps already done are not repeated).")

    def _open_folder(self):
        if self.state and self.state.out_dir:
            open_path(self.state.out_dir)

    def _open_drive(self):
        if self.state and self.state.summary:
            open_url(self.state.summary["url"])

    def _new(self):
        if not messagebox.askyesno("New reimbursement", "Clear items and receipts?", parent=self):
            return
        self.state = None
        self.desc_edited = False
        for b in (self.new_btn, self.folder_btn, self.drive_btn):
            b.pack_forget()
        self.run_btn.config(text="Run")
        self.run_btn.pack(side="right")
        self.joint.set("No")
        for var in (self.joint_partner, self.joint_code, self.joint_other):
            var.set("")
        self.joint_split.set("equal")
        self._toggle_joint()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.app.lock_inputs(False)
        self.app.items_tab.reset()
        self.app.files_tab.reset()
        self.app.notebook.select(self.app.items_tab)

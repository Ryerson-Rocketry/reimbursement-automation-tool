"""The reimbursement pipeline, independent of the UI.

Steps run in order and record their results in RunState, so if one fails
(network blip, Jira error) a retry continues where it stopped instead of
adding the rows or creating the summary twice.
"""

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import requests

from . import pdf_builder
from .jira_client import JiraClient, JointPurchase
from .models import Item, summary_name
from .paths import user_data_dir
from .profile import Profile
from .sheet_client import SheetClient


@dataclass
class OutsideOntarioDocs:
    """Answer to "Have you made any purchases from vendors based outside of
    Ontario?" = Yes, with what BOBIA needs. `mode` is one of:
      "quotes"      - quotes from the non-Ontario AND an Ontario vendor
      "unavailable" - non-Ontario quote; not sold by any Ontario vendor (reason)
      "exempt"      - BOBIA-exempt (reason); the form's file field stays blank
    Quotes go into the form's own attachment question, not the receipts PDF."""
    mode: str = "quotes"
    non_ontario_quotes: list[Path] = field(default_factory=list)
    ontario_quotes: list[Path] = field(default_factory=list)
    reason: str = ""                # for "unavailable" and "exempt"

    def description_note(self) -> str:
        if self.mode == "exempt":
            return f"Vendors outside Ontario: this purchase is BOBIA-exempt. Reason: {self.reason}"
        if self.mode == "unavailable":
            return ("Vendors outside Ontario: not available from any Ontario-based vendor. "
                    f"Reason: {self.reason}")
        return ""


@dataclass
class Submission:
    """Everything the user entered."""
    profile: Profile
    items: list[Item]
    receipts: list[Path]
    description: str
    # "Have you made any purchases from vendors based outside of Ontario?"
    # Yes = documents given (they go into the supporting-documents PDF).
    outside_ontario_docs: OutsideOntarioDocs | None = None
    joint: JointPurchase | None = None   # None = "Is this a joint purchase?" No

    @property
    def outside_ontario(self) -> bool:
        return self.outside_ontario_docs is not None


@dataclass
class RunState:
    """What has been done so far (kept between retries of one submission)."""
    out_dir: Path | None = None
    pdf_path: Path | None = None
    rows: list[int] | None = None
    req_no: int | None = None
    summary: dict | None = None
    xlsx_path: Path | None = None
    attachment_ids: list[str] | None = None
    quote_files: list[Path] | None = None     # for the outside-Ontario question
    quote_ids: list[str] | None = None
    quotes_checked: bool = False              # confirmed on the request after submit
    request_body: dict | None = None
    issue_key: str | None = None
    # Set while a submit's outcome is unknown (sent, but no reply arrived).
    submit_started_at: float | None = None
    marked: bool = False
    done: bool = False        # set when the run (real or dry) completed


Log = Callable[[str], None]


def submissions_dir() -> Path:
    d = user_data_dir() / "submissions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def outside_ontario_files(docs: OutsideOntarioDocs, out_dir: Path) -> list[Path]:
    """Files for the form's outside-Ontario attachment question ([] if exempt).
    For "unavailable", a one-page note with the reason is added (the form asks
    for that note in the supporting documentation)."""
    if docs.mode == "exempt":
        return []
    files = list(docs.non_ontario_quotes)
    if docs.mode == "quotes":
        files += docs.ontario_quotes
    else:
        files.append(pdf_builder.text_page(
            "Not available from an Ontario vendor",
            ["The item(s) bought from the non-Ontario vendor are not available from "
             "any Ontario-based vendor, so no Ontario vendor quote is included.",
             f"Reason: {docs.reason}"],
            out_dir / "Ontario availability note.pdf"))
    return files


def _check_quotes(jira: JiraClient, state: RunState, log: Log,
                  tries: int = 4, wait: float = 5.0) -> None:
    """Jira's pre-check can't tell whether files on a form question are really
    kept, so look for them on the created request. If they're missing, attach
    them to the request as regular attachments, so the quotes are never lost."""
    log("Checking the outside-Ontario documents reached the request...")
    stems = [p.stem for p in state.quote_files]
    names = None
    for attempt in range(tries):
        names = jira.request_attachment_names(state.issue_key)
        if names is not None and all(any(n.startswith(st) for n in names) for st in stems):
            log("  OK: they're on the request")
            state.quotes_checked = True
            return
        if attempt < tries - 1:
            time.sleep(wait)          # form files may be copied over a moment later
    if names is None:
        log(f"  WARNING: Jira didn't let the app check. Open {state.issue_key} in the "
            "portal and make sure the quotes are attached; if not, add them there.")
    else:
        log("  Not found on the request; attaching them as regular attachments...")
        jira.attach_to_request(
            state.issue_key, state.quote_files,
            "Supporting documentation for purchases from vendors outside Ontario "
            "(BOBIA): vendor quotes.")
        log("  attached")
    state.quotes_checked = True


def run(cfg: dict, sub: Submission, token: str, state: RunState,
        dry_run: bool, log: Log) -> RunState:
    sheet = SheetClient(cfg["apps_script_url"], cfg["apps_script_key"])
    jira = JiraClient(cfg["jira_site"], sub.profile.tmu_email, token,
                      cfg["jira_service_desk_id"], cfg["jira_request_type_id"])

    log("Checking Atlassian token...")
    jira.validate()

    # Before writing anything: read the live form and make sure Jira accepts our
    # answers (files aren't uploaded yet, so a missing-attachment error is fine).
    log("Checking the answers against the current Jira form...")
    questions = jira.fetch_form_questions()
    jira.validate_request(
        jira.build_request(sub.profile, sub.items, sub.description, questions, [],
                           sub.outside_ontario, sub.joint),
        questions, ignore_missing_attachment=True)

    if state.pdf_path is None:
        log("Combining receipts into one PDF...")
        tmp = submissions_dir() / "_in_progress"
        tmp.mkdir(exist_ok=True)
        state.pdf_path = pdf_builder.combine(sub.receipts, tmp / "receipts.pdf")

    if state.rows is None:
        log("Adding items to Team Books...")
        state.rows, state.req_no = sheet.append_items(sub.items)
        log(f"  rows {state.rows[0]}-{state.rows[-1]}, Req# {state.req_no:03d}")

    name = summary_name(state.req_no, sub.profile.display_name, sub.items)
    if state.out_dir is None:
        state.out_dir = submissions_dir() / name
        state.out_dir.mkdir(parents=True, exist_ok=True)
        final_pdf = state.out_dir / f"{name}.pdf"
        state.pdf_path.replace(final_pdf)
        state.pdf_path = final_pdf

    if state.summary is None:
        log("Creating summary sheet in Drive...")
        state.summary = sheet.create_summary(name, sub.items)
        log(f"  {state.summary['url']}")

    if state.xlsx_path is None:
        log("Downloading summary as Excel...")
        xlsx = state.out_dir / f"{name}.xlsx"
        xlsx.write_bytes(sheet.export_xlsx(state.summary["id"]))
        state.xlsx_path = xlsx

    if state.attachment_ids is None:
        log("Uploading files to Jira (temporary attachments)...")
        state.attachment_ids = jira.upload_temp([state.pdf_path, state.xlsx_path])

    docs = sub.outside_ontario_docs
    if state.quote_ids is None:
        state.quote_files = outside_ontario_files(docs, state.out_dir) if docs else []
        if state.quote_files:
            log(f"Uploading {len(state.quote_files)} outside-Ontario document(s)...")
        state.quote_ids = jira.upload_temp(state.quote_files) if state.quote_files else []

    # Rebuilt on every attempt, so a retry uses the current description.
    note = docs.description_note() if docs else ""
    description = "\n\n".join(x for x in (sub.description, note) if x)
    state.request_body = jira.build_request(
        sub.profile, sub.items, description, questions, state.attachment_ids,
        sub.outside_ontario, sub.joint, state.quote_ids)
    (state.out_dir / "jira_request.json").write_text(
        json.dumps(state.request_body, indent=2), encoding="utf-8")
    if state.issue_key is None:
        log("Checking the full request with Jira (nothing is created)...")
        jira.validate_request(state.request_body, questions)

    if dry_run:
        state.done = True
        log("DRY RUN: the Jira request was NOT sent. "
            f"It was saved to {state.out_dir / 'jira_request.json'}.")
        log("Team Books rows stay 'Not Submitted'.")
        return state

    if state.issue_key is None and state.submit_started_at is not None:
        # Last attempt was sent but its reply was lost: it may have been created.
        log("Checking whether the last attempt reached Jira...")
        found = jira.find_recent_request(state.submit_started_at - 120)
        if found:
            state.issue_key = found
            log(f"  it did: {found} (not submitting again)")
        state.submit_started_at = None

    if state.issue_key is None:
        log("Submitting reimbursement request to Jira...")
        state.submit_started_at = time.time()
        try:
            state.issue_key = jira.submit(state.request_body, dry_run=False)["issueKey"]
        except requests.RequestException:
            # Timeout / dropped connection: outcome unknown, keep submit_started_at
            # so Retry checks Jira before sending again.
            raise
        except Exception:
            # Jira answered with an error: definitely not created.
            state.submit_started_at = None
            raise
        state.submit_started_at = None
        log(f"  created {state.issue_key}")

    if state.quote_files and not state.quotes_checked:
        _check_quotes(jira, state, log)

    if not state.marked:
        log("Updating Team Books (REIMB #, status In-progress)...")
        sheet.mark_submitted(state.rows, sub.items, state.issue_key)
        state.marked = True

    state.done = True
    log(f"Done. Files saved in {state.out_dir}")
    return state

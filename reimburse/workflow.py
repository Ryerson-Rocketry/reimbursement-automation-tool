"""The reimbursement pipeline, independent of the UI.

Steps run in order and record their results in RunState, so if one fails
(network blip, Jira error) a retry continues where it stopped instead of
adding the rows or creating the summary twice.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import pdf_builder
from .jira_client import JiraClient
from .models import Item, summary_name
from .paths import user_data_dir
from .profile import Profile
from .sheet_client import SheetClient


@dataclass
class Submission:
    """Everything the user entered."""
    profile: Profile
    items: list[Item]
    receipts: list[Path]
    description: str
    outside_ontario: bool    # form Q35; supporting docs go in the receipts PDF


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
    request_body: dict | None = None
    issue_key: str | None = None
    marked: bool = False
    done: bool = False        # set when the run (real or dry) completed


Log = Callable[[str], None]


def submissions_dir() -> Path:
    d = user_data_dir() / "submissions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def run(cfg: dict, sub: Submission, token: str, state: RunState,
        dry_run: bool, log: Log) -> RunState:
    sheet = SheetClient(cfg["apps_script_url"], cfg["apps_script_key"])
    jira = JiraClient(cfg["jira_site"], sub.profile.tmu_email, token,
                      cfg["jira_service_desk_id"], cfg["jira_request_type_id"])

    log("Checking Atlassian token...")
    jira.validate()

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

    if state.request_body is None:
        state.request_body = jira.build_request(
            sub.profile, sub.items, sub.description,
            cfg["jira_student_group_choice_id"], state.attachment_ids,
            sub.outside_ontario)
        (state.out_dir / "jira_request.json").write_text(
            json.dumps(state.request_body, indent=2), encoding="utf-8")

    if dry_run:
        state.done = True
        log("DRY RUN: the Jira request was NOT sent. "
            f"It was saved to {state.out_dir / 'jira_request.json'}.")
        log("Team Books rows stay 'Not Submitted'.")
        return state

    if state.issue_key is None:
        log("Submitting reimbursement request to Jira...")
        state.issue_key = jira.submit(state.request_body, dry_run=False)["issueKey"]
        log(f"  created {state.issue_key}")

    if not state.marked:
        log("Updating Team Books (REIMB #, status In-progress)...")
        sheet.mark_submitted(state.rows, sub.items, state.issue_key)
        state.marked = True

    state.done = True
    log(f"Done. Files saved in {state.out_dir}")
    return state

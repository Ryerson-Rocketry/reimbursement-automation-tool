"""End-to-end check of everything except the real Jira submission.

WRITES TO THE SHEET IN config.json: point it at a TEST copy of Team Books.
Run from the project root:

    .venv/bin/python -m tools.smoke_test you@torontomu.ca receipt1.pdf photo.jpg ...

Steps: read dropdowns -> add 2 test rows -> create summary -> export .xlsx ->
combine receipts -> check Jira token -> upload attachments -> build the
request (DRY RUN, not sent) -> mark rows submitted with a fake REIMB #.
"""

import json
import sys
from datetime import date
from pathlib import Path

from reimburse import pdf_builder
from reimburse.codes import ACTIVITY_CODE
from reimburse.config import load_config
from reimburse.jira_client import JiraClient, get_token
from reimburse.models import Item, summary_name
from reimburse.profile import load_profile
from reimburse.sheet_client import SheetClient

OUT = Path("smoke_out")


def step(msg):
    print(f"\n== {msg}")


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 1
    email, receipts = sys.argv[1], [Path(p) for p in sys.argv[2:]]
    cfg = load_config()
    sheet = SheetClient(cfg["apps_script_url"], cfg["apps_script_key"])

    step("Reading dropdowns")
    opts = sheet.get_options()
    print(json.dumps(opts, indent=2))
    if input(f"\nThis will WRITE test rows to tab '{opts['sheet']}'. Continue? [y/N] ") != "y":
        return 1

    today = date.today()
    items = [
        Item(today, "SMOKE TEST bolts", "Test", "Test", opts["categories"][0] if opts["categories"] else "General",
             "Reimbursement", before_tax=10.00, tax=1.30, vendor="Test Vendor",
             invoice_no="INV-1", account_code="7066", activity_code=ACTIVITY_CODE),
        Item(today, "SMOKE TEST epoxy", "Test", "Test", "General", "Reimbursement",
             before_tax=20.00, tax=2.60, vendor="Test Vendor 2", invoice_no="INV-2",
             account_code="7091", activity_code=ACTIVITY_CODE),
    ]

    step("Adding rows to Team Books")
    rows, req_no = sheet.append_items(items)
    print(f"rows {rows}, Req# {req_no}")

    step("Creating summary sheet")
    name = summary_name(req_no, "Smoke Test", items)
    summ = sheet.create_summary(name, items)
    print(f"{summ['name']}\n{summ['url']}")

    step("Exporting summary as .xlsx")
    OUT.mkdir(exist_ok=True)
    xlsx = OUT / f"{name}.xlsx"
    xlsx.write_bytes(sheet.export_xlsx(summ["id"]))
    print(f"wrote {xlsx} ({xlsx.stat().st_size} bytes)")

    step("Combining receipts")
    pdf = pdf_builder.combine(receipts, OUT / f"{name}.pdf")
    print(f"wrote {pdf}")

    step("Checking Jira token")
    token = get_token(email)
    if not token:
        print("No saved token; run: .venv/bin/python -m tools.jira_token")
        return 1
    jira = JiraClient(cfg["jira_site"], email, token,
                      cfg["jira_service_desk_id"], cfg["jira_request_type_id"])
    jira.validate()
    print("token OK")

    step("Uploading temporary attachments (expire unused; no request is created)")
    ids = jira.upload_temp([pdf, xlsx])
    print(f"{len(ids)} temporary attachment(s)")

    step("Building Jira request (DRY RUN, not sent)")
    profile = load_profile()          # real details: Jira validates every required answer
    questions = jira.fetch_form_questions()
    body = jira.build_request(profile, items, "", questions, ids, outside_ontario=False)
    jira.validate_request(body, questions, ignore_missing_attachment=True)
    print("Jira validate: OK")
    (OUT / "jira_request.json").write_text(json.dumps(body, indent=2))
    print(json.dumps(jira.submit(body, dry_run=True), indent=2)[:1500])

    step("Marking rows submitted with fake REIMB-0")
    sheet.mark_submitted(rows, items, "REIMB-0")
    print("done; check the test sheet, then delete the test rows and summary file")
    return 0


if __name__ == "__main__":
    sys.exit(main())

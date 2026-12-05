# MetRocketry Reimbursements

A desktop app that automates the MetRocketry (TMU) reimbursement process. A team
member enters their purchases and adds their receipts, and the app:

1. Combines the receipts (PDFs and images) into one PDF.
2. Adds the items to the **Team Books** Google Sheet with the next **Req# in Drive**
   and status *Not Submitted*.
3. Copies the **expense summary template** into the reimbursements folder as
   `### - Name - Items` and fills one row per item.
4. Downloads the summary as Excel.
5. Submits the **Student Group Reimbursement Request** on the FEAS Jira portal,
   with the PDF and Excel attached and the form questions answered.
6. Writes the Jira key (e.g. `REIMB-1234`) into **REIMB #** and sets the status
   to *In-progress*.

> **Jira submission is off by default.** Until `"jira_submit_enabled": true` is
> set in `config.json`, the app does a dry run: it does steps 1–4 and saves the
> Jira request it would have sent, but doesn't send it.

Runs on Windows, macOS and Linux. Teammates don't need Python installed.

---

## For team members

### Install
1. Open this repo's **Releases** page and download the file for your computer:
   - **Windows:** `MetRocketryReimburse-windows.zip` → `MetRocketryReimburse.exe`.
     If SmartScreen warns you, click *More info → Run anyway*.
   - **macOS (Apple Silicon):** `MetRocketryReimburse-macos.zip` → `MetRocketryReimburse.app`.
     The first time, right-click it and choose *Open*.
   - **Linux:** `MetRocketryReimburse-linux.tar.gz` → `MetRocketryReimburse`.
2. Unzip it and run the app.
3. When asked, choose the team's **`config.json`** (get it from the finance lead).
   The app keeps a copy, so you only do this once.

### First-time setup (Profile tab)
- Fill in your legal name, student ID, TMU email and address. These are used on
  the Jira form and saved on your computer.
- **Preferred name** should be the name you go by in Team Books. It's used as
  *Requested by* / *Payer* and in the summary file name.
- Click **Set up / replace token** and follow the steps to create an
  [Atlassian API token](https://id.atlassian.com/manage-profile/security/api-tokens).
  The token is stored in your system's password store (Windows Credential
  Manager, macOS Keychain, or GNOME Keyring/KWallet), never in a file.
  When it expires, the app asks for a new one.

### Each reimbursement
1. **Items:** add each purchase with its vendor, invoice #, category, type,
   account code, before-tax amount and tax. The total is calculated for you.
2. **Receipts:** add the documents, **invoice first, then the credit card or bank
   statement**. The statement must show the total amount, the company name and
   the last 4 digits of the card. On a bank statement, blur out everything that
   isn't about the purchase.
   If anything was bought from a **vendor outside Ontario**, tick that box and
   choose one option. These are required by Ontario's BOBIA rules.
   - **Quotes from both vendors:** add the non-Ontario vendor's quote and an
     Ontario vendor's quote.
   - **Not available from any Ontario vendor:** add the non-Ontario quote and
     say why. The app adds a one-page note with your reason.
   - **BOBIA-exempt:** give the reason. No quotes are needed.

   The quotes go into the form's own supporting-documentation field, not the
   receipts PDF. Any reason is also added to the description. After a real
   submission, the app checks the quotes are on the request. If they aren't,
   it attaches them to the request directly.
3. **Review & Run:** answer **Is this a joint purchase?** (default *No*). For
   *Yes*, also enter who you're collaborating with, their activity code
   (`SAxx` or `SBxx`) and the split. Then check the description and
   certifications, and click **Run**.
   If a step fails, **Retry** continues from that step without adding anything twice.

Copies of the PDF, the Excel summary and the Jira request are saved under
`MetRocketryReimburse/submissions/` in your user settings folder:
- Windows: `%APPDATA%`
- macOS: `~/Library/Application Support`
- Linux: `~/.config`

---

## For developers

### Run from source
Requires Python 3.11+ with Tkinter (on Debian/Ubuntu: `sudo apt install python3-tk`).

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt     # Windows: .venv\Scripts\pip
cp config.example.json config.json                 # then fill in the URL and key
.venv/bin/python main.py
```

### Helper scripts
| Command | What it does |
|---|---|
| `python -m tools.jira_token` | Save, check (`--delete`: remove) your Atlassian token |
| `python -m tools.smoke_test EMAIL FILES...` | Whole pipeline except the Jira submit. **Writes to the sheet in `config.json`, so use a test copy.** |
| `python -m tools.jira_validate REQUEST.json [--bisect]` | Ask Jira whether a saved `jira_request.json` would be accepted. Creates nothing. `--bisect` finds the bad answer. |
| `python -m tools.jira_transitions EMAIL` | Read-only: lists your recent requests and what you can do with them (e.g. cancel) |

### Project layout
```
main.py                     entry point (also what PyInstaller builds)
reimburse/
  workflow.py               the pipeline; resumable via RunState
  sheet_client.py           calls the Apps Script web app
  jira_client.py            JSM API: token (keyring), uploads, form answers
  pdf_builder.py            PDFs + images -> one PDF (pypdf, img2pdf, Pillow)
  models.py                 Item, totals, summary file name
  profile.py                saved payee details
  config.py, paths.py       config.json lookup/import, per-OS folders
  codes.py                  MUES account codes, activity code SA52
  ui/                       Tkinter app (one file per tab)
assets/                     icon.png (app icon), team-logo.png (startup splash);
                            the other files are made by tools/make_icons.py
apps_script/ReimburseApi.gs Apps Script web app (pasted into Apps Script)
tools/                      helper scripts above
```

### config.json
Copy `config.example.json` and fill in `apps_script_url` and `apps_script_key`.
The other values are the Jira site and IDs for the request type, plus fallback
dropdown lists in case the sheet can't be reached.

The app looks for the file in this order:
1. its own saved copy in the user settings folder (`MetRocketryReimburse/config.json`)
2. `config.json` next to the program

A file chosen in the app, or one found next to the packaged program, is copied
into the settings folder. After that, the original can be deleted. When running
from source, the project's `config.json` is read directly and not copied.

**Never commit `config.json`.** It's in `.gitignore`.

---

## Google Sheets backend (Apps Script)

The app doesn't use the Google Sheets API or any Google sign-in. It sends JSON to
an **Apps Script web app** attached to the Team Books spreadsheet. The script
runs as the account that deployed it, and it checks a shared key on every request.

### Setup
1. Open the Team Books spreadsheet, then **Extensions → Apps Script**. Use the
   existing project, which also holds the Discord reminder bot.
2. Add a script file (**+ → Script**) named `ReimburseApi` and paste in
   `apps_script/ReimburseApi.gs`. Everything in it is prefixed (`api…`, `API_…`)
   so it doesn't clash with the bot's code.
3. In **Project Settings → Script Properties**, add:

   | Property | Value |
   |---|---|
   | `API_KEY` | a random key: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` |
   | `TEMPLATE_ID` | the ID in the summary template's URL (between `/d/` and `/edit`) |
   | `SUMMARY_FOLDER_ID` | the ID at the end of the reimbursements folder's URL |
   | `BOOKS_SHEET` | *(optional)* tab name; by default the newest `Books YY-YY` tab is used |

4. Click **Deploy → New deployment → Web app**. Set *Execute as: Me* and
   *Who has access: Anyone*, then approve the prompts (Sheets + Drive).
5. Put the **Web app URL** (`…/exec`) and the key into `config.json`.

### Updating the script
Use **Deploy → Manage deployments → ✏️ → Version: New version → Deploy**. This
keeps the same URL. A *new* deployment creates a new URL, and every
`config.json` would then need updating.

### Ownership and continuity
- New summary files are owned by **whoever deployed the script**. Deploy from
  the team's persistent TMU account, not a personal one, so files don't
  disappear when a student's account is closed.
  - A **Shared Drive** is even safer, because its files belong to the drive.
- To switch accounts: the new account creates its own deployment and sets a
  **new** `API_KEY`, then sends out the updated `config.json`. Delete the old
  deployment afterwards.
- Generate a new key whenever someone with the config leaves the team.

### What the script does
- Finds columns by their header text in row 2: *Purchased, Added, Req# in Drive,
  REIMB #, Item, Req. By, Payer, Category, Type, Status, Paid In, Amount, Credit*.
- Never writes to *Credit*.
- Sets **Req#** to one more than the highest of:
  - the numbers in the Req# column
  - the numbers at the start of file names in the reimbursements folder

  This way a summary someone started but never finished keeps its number.
- Holds the script lock while writing, so two people submitting at once don't
  collide.

---

## Builds and releases

`.github/workflows/build.yml` builds with PyInstaller on Windows, macOS and Linux.

- **Every push:** test builds, available in the Actions run's *Artifacts* for 90 days.
- **Version tag:** the same builds, published as a **GitHub Release**:
  ```bash
  git tag v1.0.0
  git push origin v1.0.0
  ```
  Every tagged release, betas included, becomes the repo's **Latest** release.
- If the release step fails with *"Resource not accessible by integration"*, go
  to **Settings → Actions → General → Workflow permissions** and choose
  *Read and write permissions*.

To build locally, for the current OS only:
```bash
.venv/bin/pyinstaller --noconfirm --onefile --windowed --name MetRocketryReimburse \
  --hidden-import babel.numbers --collect-submodules keyring.backends \
  --icon assets/icon.ico --add-data assets:assets main.py
```
Use `assets/icon.icns` for `--icon` on macOS. Linux ignores `--icon`, but the
window still gets its icon from the bundled PNGs. After changing
`assets/icon.png` or `assets/team-logo.png`, run `python -m tools.make_icons`
to regenerate the `.ico`, `.icns` and `icon-*.png` files and `splash.png`
(the small copy of the logo shown for 0.5 s at startup).
PyInstaller can't cross-compile. A build made on Linux runs only on Linux, even
if you rename it to `.exe`.

---

## Security
- Never commit or share: `config.json`, Atlassian API tokens, or the Apps Script
  key or URL.
- Each person submits with **their own** Atlassian token. Tokens are never
  stored in config files.
- The web app only accepts its specific actions, and only with the key. It
  checks inputs, and won't update rows that have moved since they were written.
- Sheet mistakes can be undone with *File → Version history*.

## The Jira form
Finance can edit the reimbursement form at any time. On 2026-12-03, for example,
"Total Payment Due" became a new question and "Is this a joint purchase?" was
added. To cope with that, the app:
- reads the live form on every run and matches questions **by their wording**
  (`build_form_answers` in `reimburse/jira_client.py`), so renumbered questions
  keep working;
- asks Jira's validate endpoint whether the answers are accepted **before
  writing to the sheet**, then checks the full request again before submitting.
  If finance adds a required question the app doesn't know, it stops with the
  question's wording, and nothing is written or submitted.

To support a new or reworded question, add its wording to `by_label` in
`build_form_answers`.

Answer formats that Jira accepts (confirmed with the validate endpoint):
- text, email and number questions: `{"text": "3.39"}`
- dates: `{"date": "2026-12-04"}`
- radio buttons and dropdowns: `{"choices": ["<option id>"]}`
- an "Other…" option with free text: `{"choices": ["<other option id>"], "text": "..."}`
- rich text (the description): `{"adf": <Atlassian Document Format>}`
- file questions: `{"files": ["<temporary attachment id>", ...]}`

Plain text sent to a rich-text question counts as blank.

Jira's validate check doesn't look at file IDs: even a made-up ID passes. So
after a real submission the app lists the request's attachments to confirm the
outside-Ontario quotes arrived. Files from form questions show up there too,
sometimes as `name (<id>).ext`. If the quotes are missing, the app attaches
them to the request directly. It can't read the form back instead, because
students are portal customers and Jira's Forms API answers them with 404.

Answers the app always gives:
- **Student group:** SA52 MetRocketry.
- **Filling out on behalf of someone else:** No. Each student submits their
  own request with their own token, and the payee details come from their
  profile.

## Known gaps
- **Students can't delete or cancel Jira requests.** Jira's permission check
  says they can delete, but the actual delete is refused with HTTP 403, and
  the request has no cancel option. A finance agent has to remove test
  requests. Use dry run and `tools.jira_validate` for testing, and keep real
  test submissions rare: mark them "TEST, please ignore" and warn finance
  first.
- No real submission has yet used a joint purchase with an "Other…" split.
  Jira's check accepts the format, but whether the text is stored is
  unconfirmed.
- Submitting on behalf of someone else isn't supported (see above).
- Neither the app nor Retry can undo sheet rows or Drive summaries from a
  test. Remove those by hand.

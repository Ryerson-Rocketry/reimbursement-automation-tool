"""Atlassian JSM client: per-user API token (keyring), attachment upload, and
building/submitting the Student Group Reimbursement Request (desk 4, type 34).

Submission is DRY RUN by default: build_request() returns the exact payload
and nothing is sent until submit(..., dry_run=False) is called.

The form (an Atlassian "Form", formerly ProForma) is read live on every run and
questions are matched by their wording, not their ID: finance edits the form
(e.g. on 2026-12-03 "Total Payment Due" moved from question 18 to 37 and a
required "Is this a joint purchase?" was added). Requests are checked with
Jira's validate endpoint before anything is written or submitted.
"""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import keyring
import keyring.errors
import requests

from .codes import ACTIVITY_CODE
from .models import Item, describe, total
from .profile import Profile

KEYRING_SERVICE = "MetRocketryReimburse-atlassian"
TOKEN_PAGE = "https://id.atlassian.com/manage-profile/security/api-tokens"

# Province names as the form lists them (for the Profile tab dropdown).
PROVINCES = ["Alberta", "British Columbia", "Manitoba", "New Brunswick",
             "Newfoundland and Labrador", "Northwest Territories", "Nunavut",
             "Ontario", "Prince Edward Island", "Quebec", "Saskatchewan", "Yukon"]


class JiraError(Exception):
    pass


@dataclass
class JointPurchase:
    """Answers for "Is this a joint purchase?" = Yes (collab with MUES Internal
    or another student group)."""
    partner: str              # "Who are you collaborating with?"
    activity_code: str        # their code, e.g. SA51 or SB00
    split: str = ""           # "" = Equal Split (50%); otherwise the custom split


# The form question that takes the outside-Ontario (BOBIA) quotes.
OUTSIDE_ONTARIO_FILES_LABEL = "if yes, please provide attachment for supporting documentation"


# The form's own rule for "What is their activity code?".
ACTIVITY_CODE_RE = re.compile(r"^[sS][A-Ba-b]\d{2}$")


@dataclass
class OtherChoice:
    """Answer a choice question with its free-text "Other..." option."""
    text: str


class FormError(JiraError):
    """The live Jira form doesn't accept our answers (usually: finance changed it)."""


class AuthError(JiraError):
    """Token missing, wrong, or expired: show the token setup screen again."""


# ---- token storage -------------------------------------------------------

def get_token(email: str) -> str | None:
    try:
        return keyring.get_password(KEYRING_SERVICE, email)
    except keyring.errors.KeyringError:
        return None


def save_token(email: str, token: str) -> None:
    try:
        keyring.set_password(KEYRING_SERVICE, email, token)
    except keyring.errors.KeyringError as e:
        raise JiraError(
            "Could not save the token in the system keychain. On Linux, make sure "
            f"a keyring service (GNOME Keyring / KWallet) is running. ({e})") from e


def delete_token(email: str) -> None:
    try:
        keyring.delete_password(KEYRING_SERVICE, email)
    except keyring.errors.KeyringError:
        pass


# ---- API -----------------------------------------------------------------

class JiraClient:
    def __init__(self, site: str, email: str, token: str,
                 desk_id: str, request_type_id: str, timeout: int = 60):
        self.site = site.rstrip("/")
        self.desk_id, self.request_type_id = str(desk_id), str(request_type_id)
        self.timeout = timeout
        self.s = requests.Session()
        self.s.auth = (email, token)
        self.s.headers["Accept"] = "application/json"

    def _check(self, r: requests.Response) -> requests.Response:
        if r.status_code in (401, 403):
            # Atlassian's own reason helps tell a wrong email from a bad token.
            detail = " ".join(r.text.split())[:200] if r.text else ""
            raise AuthError(f"Atlassian rejected the email/API token (HTTP {r.status_code})"
                            + (f": {detail}" if detail else "."))
        if not r.ok:
            raise JiraError(f"Jira HTTP {r.status_code}: {r.text[:500]}")
        return r

    def validate(self) -> None:
        """Cheap authenticated call; raises AuthError if the token is bad."""
        self._check(self.s.get(f"{self.site}/rest/servicedeskapi/servicedesk",
                               timeout=self.timeout))

    def upload_temp(self, paths: list[Path]) -> list[str]:
        """Upload files as temporary attachments; returns their IDs."""
        ids = []
        for p in paths:
            with open(p, "rb") as f:
                r = self.s.post(
                    f"{self.site}/rest/servicedeskapi/servicedesk/{self.desk_id}"
                    "/attachTemporaryFile",
                    headers={"X-Atlassian-Token": "no-check",
                             "X-ExperimentalApi": "opt-in"},
                    files={"file": (p.name, f)}, timeout=self.timeout)
            ids += [a["temporaryAttachmentId"]
                    for a in self._check(r).json()["temporaryAttachments"]]
        return ids

    def _forms_api(self) -> str:
        """Base URL of the Forms REST API for this site (basic auth works here)."""
        if not getattr(self, "_forms_base", None):
            try:
                cloud = requests.get(f"{self.site}/_edge/tenant_info",
                                     timeout=self.timeout).json()["cloudId"]
            except (requests.RequestException, ValueError, KeyError) as e:
                raise JiraError(f"Could not identify the Jira site: {e}") from e
            self._forms_base = f"https://api.atlassian.com/jira/forms/cloud/{cloud}"
        return self._forms_base

    def fetch_form_questions(self) -> dict:
        """The request type's form questions as they are right now: {id: question}."""
        r = self.s.get(f"{self._forms_api()}/servicedesk/{self.desk_id}/requesttype/"
                       f"{self.request_type_id}/form",
                       headers={"X-ExperimentalApi": "opt-in"}, timeout=self.timeout)
        return self._check(r).json()["design"]["questions"]

    def request_attachment_names(self, issue_key: str) -> list[str] | None:
        """File names attached to a request, as the customer sees them
        (None if Jira won't say). Files given on form questions show up here
        too, as "name (<id>).ext"."""
        try:
            r = self.s.get(f"{self.site}/rest/servicedeskapi/request/{issue_key}/attachment",
                           headers={"X-ExperimentalApi": "opt-in"},
                           params={"limit": 100}, timeout=self.timeout)
            if not r.ok:
                return None
            return [a.get("filename", "") for a in r.json().get("values", [])]
        except (requests.RequestException, ValueError):
            return None

    def attach_to_request(self, issue_key: str, paths: list[Path], comment: str) -> None:
        """Add files to an existing request as regular attachments, with a comment."""
        ids = self.upload_temp(paths)
        r = self.s.post(f"{self.site}/rest/servicedeskapi/request/{issue_key}/attachment",
                        headers={"X-ExperimentalApi": "opt-in"},
                        json={"temporaryAttachmentIds": ids, "public": True,
                              "additionalComment": {"body": comment}},
                        timeout=self.timeout)
        self._check(r)

    def validate_request(self, body: dict, questions: dict,
                         ignore_missing_attachment: bool = False) -> None:
        """Ask Jira whether `body` would be accepted. Creates nothing.
        Raises FormError listing each problem by question wording."""
        r = self.s.post(f"{self.site}/rest/servicedeskapi/request/validate",
                        headers={"X-ExperimentalApi": "opt-in"}, json=body,
                        timeout=self.timeout)
        if r.status_code in (401, 403):
            self._check(r)
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.ok and data.get("valid", True):
            return
        problems = []
        for e in data.get("formErrors", []):
            qids = [c["id"] for c in e.get("context", []) if c.get("type") == "question"]
            labels = [questions.get(q, {}).get("label", f"question {q}") for q in qids]
            problems.append(f'"{", ".join(labels) or "form"}": {e.get("detail", e.get("title"))}')
        for e in data.get("fieldErrors", []):
            if ignore_missing_attachment and e.get("field") == "attachment":
                continue
            problems.append(f'{e.get("field")}: {e.get("message")}')
        if not problems and ignore_missing_attachment and data.get("fieldErrors"):
            return   # the only complaint was "no files yet" (they're uploaded later)
        if not problems:
            problems.append(data.get("errorMessage") or "; ".join(data.get("errorMessages", []))
                            or f"HTTP {r.status_code}: {r.text[:300]}")
        raise FormError("Jira would not accept this request:\n- " + "\n- ".join(problems)
                        + "\n\nThe reimbursement form may have changed; the app may need "
                        "an update. Nothing was submitted.")

    def build_request(self, profile: Profile, items: list[Item], description: str,
                      questions: dict, attachment_ids: list[str],
                      outside_ontario: bool, joint: JointPurchase | None = None,
                      outside_ontario_file_ids: list[str] | None = None) -> dict:
        """Full POST /rest/servicedeskapi/request body (nothing is sent)."""
        answers = build_form_answers(questions, profile, items, description,
                                     outside_ontario, joint, outside_ontario_file_ids)
        return {
            "serviceDeskId": self.desk_id,
            "requestTypeId": self.request_type_id,
            # Type 34 exposes only 'attachment'; everything else is form answers.
            "requestFieldValues": {"attachment": attachment_ids},
            "form": {"answers": answers},
            "isAdfRequest": False,
        }

    def find_recent_request(self, since_epoch: float) -> str | None:
        """Key of your newest request of this type created after `since_epoch`
        (seconds), or None. Used after a submit whose reply never arrived."""
        r = self._check(self.s.get(
            f"{self.site}/rest/servicedeskapi/request",
            params={"requestOwnership": "OWNED_REQUESTS", "serviceDeskId": self.desk_id,
                    "requestTypeId": self.request_type_id, "limit": 10},
            timeout=self.timeout))
        recent = [v for v in r.json().get("values", [])
                  if v.get("createdDate", {}).get("epochMillis", 0) / 1000 >= since_epoch]
        recent.sort(key=lambda v: v["createdDate"]["epochMillis"], reverse=True)
        return recent[0]["issueKey"] if recent else None

    def submit(self, body: dict, dry_run: bool = True) -> dict:
        """Create the request. With dry_run=True, returns the body unsent."""
        if dry_run:
            return {"dry_run": True, "body": body}
        r = self.s.post(f"{self.site}/rest/servicedeskapi/request",
                        headers={"X-ExperimentalApi": "opt-in"},
                        json=body, timeout=self.timeout)
        return self._check(r).json()   # contains issueKey, e.g. "FEAS-123"


def _norm(text) -> str:
    return " ".join(str(text).lower().split())


def adf_doc(text: str) -> dict:
    """Plain text -> Atlassian Document Format (needed by rich-text questions)."""
    lines = [ln for ln in text.splitlines() if ln.strip()] or [""]
    return {"version": 1, "type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": ln}] if ln else []}
        for ln in lines]}


def _answer(question: dict, value) -> dict:
    """Format `value` the way this question's type needs it."""
    kind = question.get("type")
    if kind in ("cs", "cd", "cm"):                    # radio / dropdown / checkboxes
        choices = question.get("choices", [])
        if isinstance(value, OtherChoice):
            for c in choices:
                if c.get("other"):
                    return {"choices": [c["id"]], "text": value.text}
            raise FormError(f'The Jira form question "{question.get("label")}" has no '
                            '"Other" option. The form may have changed.')
        want = _norm(value)
        for match in (lambda lab: lab == want, lambda lab: lab.startswith(want)):
            for c in choices:
                if match(_norm(c["label"])):
                    return {"choices": [c["id"]]}
        raise FormError(f'The Jira form question "{question.get("label")}" has no '
                        f'option "{value}". The form may have changed.')
    if kind == "at":                                  # attachment question
        return {"files": list(value)}
    if kind == "rt":                                  # rich text
        return {"adf": adf_doc(str(value))}
    if kind == "da":
        return {"date": str(value)}
    return {"text": str(value)}                       # short/long/email text, number


def build_form_answers(questions: dict, profile: Profile, items: list[Item],
                       description: str, outside_ontario: bool,
                       joint: JointPurchase | None = None,
                       outside_ontario_file_ids: list[str] | None = None) -> dict:
    """Answers for the live form, matching questions by their wording."""
    yes_no = lambda b: "Yes" if b else "No"
    by_label = {
        "are you filling out this form on behalf of someone else?": "No",
        "payee first name": profile.first_name,
        "payee last name": profile.last_name,
        "payee tmu email": profile.tmu_email,
        "payee tmu student id": profile.student_id,
        "street address": profile.street_address,
        "is this an apartment?": yes_no(profile.is_apartment),
        "what is your unit number?": profile.unit_number if profile.is_apartment else "n/a",
        "city": profile.city,
        "province": profile.province,
        "postal code": profile.postal_code,
        "student group": ACTIVITY_CODE,               # option "SA52 - MetRocketry"
        "total payment due": f"{total(items):.2f}",
        "description and justification of purchases": description or describe(items),
        "have you made any purchases from vendors based outside of ontario?":
            yes_no(outside_ontario),
        "is this a joint purchase?": yes_no(joint),
        "please sign your name": profile.full_name,
        "date of signature": date.today().isoformat(),
    }
    if outside_ontario_file_ids:   # quotes (BOBIA); left blank when exempt
        by_label[OUTSIDE_ONTARIO_FILES_LABEL] = outside_ontario_file_ids
    if joint:   # these questions only appear on the form when the answer is Yes
        by_label.update({
            "who are you collaborating with?": joint.partner,
            "what is their activity code?": joint.activity_code.upper(),
            "what is the split?": (OtherChoice(joint.split) if joint.split
                                   else "Equal Split (50%)"),
        })
    answers = {}
    for qid, q in questions.items():
        label = _norm(q.get("label", ""))
        if label.startswith("i certify"):             # every certification checkbox
            value = "Yes"
        elif label in by_label:
            value = by_label[label]
        else:
            continue          # unknown/optional; validation reports it if required
        answers[qid] = _answer(q, value)
    return answers

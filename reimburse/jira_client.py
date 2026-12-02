"""Atlassian JSM client: per-user API token (keyring), attachment upload, and
building/submitting the Student Group Reimbursement Request (desk 4, type 34).

Submission is DRY RUN by default: build_request() returns the exact payload
and nothing is sent until submit(..., dry_run=False) is called.
"""

from datetime import date
from pathlib import Path

import keyring
import keyring.errors
import requests

from .models import Item, describe, total
from .profile import Profile

KEYRING_SERVICE = "MetRocketryReimburse-atlassian"
TOKEN_PAGE = "https://id.atlassian.com/manage-profile/security/api-tokens"

YES, NO = "1", "2"
# Province choice IDs from form_template.json (question 16).
PROVINCES = {"Alberta": "1", "British Columbia": "2", "Manitoba": "3",
             "New Brunswick": "4", "Newfoundland and Labrador": "5",
             "Northwest Territories": "6", "Nunavut": "7", "Ontario": "8",
             "Prince Edward Island": "9", "Quebec": "10", "Saskatchewan": "11",
             "Yukon": "12"}


class JiraError(Exception):
    pass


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

    def build_request(self, profile: Profile, items: list[Item], description: str,
                      student_group_choice: str, attachment_ids: list[str],
                      outside_ontario: bool) -> dict:
        """Full POST /rest/servicedeskapi/request body (nothing is sent)."""
        answers = build_form_answers(profile, items, description,
                                     student_group_choice, outside_ontario)
        return {
            "serviceDeskId": self.desk_id,
            "requestTypeId": self.request_type_id,
            # Type 34 exposes only 'attachment'; everything else is form answers.
            "requestFieldValues": {"attachment": attachment_ids},
            "form": {"answers": answers},
            "isAdfRequest": False,
        }

    def submit(self, body: dict, dry_run: bool = True) -> dict:
        """Create the request. With dry_run=True, returns the body unsent."""
        if dry_run:
            return {"dry_run": True, "body": body}
        r = self.s.post(f"{self.site}/rest/servicedeskapi/request",
                        headers={"X-ExperimentalApi": "opt-in"},
                        json=body, timeout=self.timeout)
        return self._check(r).json()   # contains issueKey, e.g. "FEAS-123"


def build_form_answers(profile: Profile, items: list[Item], description: str,
                       student_group_choice: str, outside_ontario: bool) -> dict:
    """Map our data to Atlassian Form question IDs (from form_template.json).

    NOTE: shapes for 'no' (number) and 'rt' (rich text) are not yet verified
    against a real submission; check them before the first test submission.
    """
    t = lambda s: {"text": str(s)}
    yes = {"choices": [YES]}
    return {
        "1":  {"choices": [NO]},                          # on behalf of someone else?
        "2":  t(profile.first_name),
        "3":  t(profile.last_name),
        "4":  t(profile.tmu_email),
        "5":  t(profile.student_id),
        "7":  t(profile.street_address),
        "30": {"choices": [YES if profile.is_apartment else NO]},
        "31": t(profile.unit_number if profile.is_apartment else "n/a"),
        "28": t(profile.city),
        "16": {"choices": [PROVINCES.get(profile.province, PROVINCES["Ontario"])]},
        "15": t(profile.postal_code),
        "23": {"choices": [student_group_choice]},       # SA52 - MetRocketry
        "18": t(f"{total(items):.2f}"),   # Total Payment Due (number; shape unverified)
        "17": t(description or describe(items)),         # Description/justification
        "35": {"choices": [YES if outside_ontario else NO]},
        "19": yes, "20": yes, "24": yes, "25": yes,      # certifications
        "22": t(profile.full_name),                      # signature
        "21": {"date": date.today().isoformat()},
    }

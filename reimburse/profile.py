"""Payee details remembered between runs (stored in the per-user data folder).

The Atlassian API token is NOT stored here; see jira_client (keyring).
"""

import json
from dataclasses import asdict, dataclass, fields

from .paths import user_data_dir

PROFILE_PATH = user_data_dir() / "profile.json"


@dataclass
class Profile:
    first_name: str = ""          # legal name, for the Jira form
    last_name: str = ""
    preferred_name: str = ""      # used in the summary file name
    tmu_email: str = ""          # also used as the Atlassian login
    student_id: str = ""
    street_address: str = ""
    is_apartment: bool = False
    unit_number: str = ""
    city: str = "Toronto"
    province: str = "Ontario"
    postal_code: str = ""
    last_account_code: str = "7066"   # remembered default for new items

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def display_name(self) -> str:
        """Preferred name, falling back to the legal full name."""
        return self.preferred_name.strip() or self.full_name

    def missing(self) -> list[str]:
        """Names of required fields that are still empty."""
        skip = {"is_apartment", "preferred_name", "last_account_code"} | ({"unit_number"} if not self.is_apartment else set())
        return [f.name for f in fields(self)
                if f.name not in skip and not str(getattr(self, f.name)).strip()]


def load_profile() -> Profile:
    if not PROFILE_PATH.is_file():
        return Profile()
    try:
        data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return Profile()
    known = {f.name for f in fields(Profile)}
    return Profile(**{k: v for k, v in data.items() if k in known})


def save_profile(p: Profile) -> None:
    PROFILE_PATH.write_text(json.dumps(asdict(p), indent=2), encoding="utf-8")

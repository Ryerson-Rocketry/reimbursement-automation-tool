"""Client for the Apps Script web app (apps_script/Code.gs) that edits the sheet."""

import base64
from datetime import date

import requests

from .models import Item


class SheetError(Exception):
    pass


class SheetClient:
    def __init__(self, url: str, key: str, timeout: int = 60):
        self.url, self.key, self.timeout = url, key, timeout

    def _call(self, action: str, **payload) -> dict:
        payload.update(action=action, key=self.key)
        try:
            r = requests.post(self.url, json=payload, timeout=self.timeout)
            r.raise_for_status()
            result = r.json()
        except requests.RequestException as e:
            raise SheetError(f"Could not reach the Google Sheet script: {e}") from e
        except ValueError as e:
            # Apps Script returns an HTML page when the deployment is wrong.
            raise SheetError("The sheet script returned a non-JSON reply; "
                             "check the deployment URL and access settings.") from e
        if not result.get("ok"):
            raise SheetError(f"Sheet script error: {result.get('error', 'unknown')}")
        return result

    def get_options(self) -> dict:
        """{'sheet', 'categories', 'types', 'currencies'} from the sheet's dropdowns."""
        return self._call("options")

    def append_items(self, items: list[Item]) -> tuple[list[int], int]:
        """Add items to Team Books with status 'Not Submitted' and the next
        Req# in Drive. Returns (row numbers, req_no)."""
        res = self._call("append_items", added=date.today().isoformat(),
                         items=[i.to_json() for i in items])
        return res["rows"], int(res["req_no"])

    def create_summary(self, name: str, items: list[Item]) -> dict:
        """Copy the template into the subfolder as `name` (see models.summary_name),
        fill one row per item and drop the note columns. Returns {'id', 'url', 'name'}."""
        return self._call("create_summary", name=name,
                          items=[i.to_json() for i in items])

    def export_xlsx(self, file_id: str) -> bytes:
        res = self._call("export_xlsx", file_id=file_id)
        return base64.b64decode(res["data"])

    def mark_submitted(self, rows: list[int], items: list[Item], reimb_no: str) -> None:
        """Set Status to 'In-progress' and fill REIMB # (Jira key) on the rows.
        Item names are sent so the script can refuse if rows moved."""
        self._call("mark_submitted", rows=rows, items=[i.item for i in items],
                   reimb_no=reimb_no)

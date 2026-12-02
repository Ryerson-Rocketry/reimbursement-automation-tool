"""READ-ONLY: list your recent JSM requests and what you're allowed to do to
them (customer transitions like "Cancel request"), plus whether you have
Jira's Delete permission. Changes nothing.

    .venv/bin/python -m tools.jira_transitions you@torontomu.ca
"""

import sys

from reimburse.config import load_config
from reimburse.jira_client import JiraClient, get_token


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    email, cfg = sys.argv[1], load_config()
    token = get_token(email)
    if not token:
        print("No saved token; run: .venv/bin/python -m tools.jira_token")
        return 1
    j = JiraClient(cfg["jira_site"], email, token,
                   cfg["jira_service_desk_id"], cfg["jira_request_type_id"])
    base = f"{j.site}/rest/servicedeskapi"

    reqs = j._check(j.s.get(f"{base}/request", params={
        "requestOwnership": "OWNED_REQUESTS", "limit": 5}, timeout=60)).json()["values"]
    if not reqs:
        print("You have no requests on this site.")
    for r in reqs:
        key = r["issueKey"]
        status = r.get("currentStatus", {}).get("status", "?")
        rtype = r.get("requestTypeId")
        tr = j.s.get(f"{base}/request/{key}/transition", timeout=60)
        names = ([t["name"] for t in tr.json().get("values", [])] if tr.ok
                 else [f"(HTTP {tr.status_code})"])
        print(f"{key}  type {rtype}  status '{status}'  transitions: {names or 'none'}")

    perm = j.s.get(f"{j.site}/rest/api/3/mypermissions",
                   params={"permissions": "DELETE_ISSUES"}, timeout=60)
    if perm.ok:
        has = perm.json()["permissions"]["DELETE_ISSUES"]["havePermission"]
        print(f"\nDelete Issues permission (any project): {has}")
    else:
        print(f"\nCould not check Delete permission (HTTP {perm.status_code})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

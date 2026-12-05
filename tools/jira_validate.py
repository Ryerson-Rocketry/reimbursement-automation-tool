"""Check a Jira request body WITHOUT creating anything.

Sends it to POST /rest/servicedeskapi/request/validate, which runs the same
checks as a real submission (including the form) and reports what is wrong.

    .venv/bin/python -m tools.jira_validate path/to/jira_request.json

With --bisect, also validates the form with each answer left out in turn, to
find which answer makes the form "invalid".
"""

import json
import sys

from reimburse.config import load_config
from reimburse.jira_client import JiraClient, get_token
from reimburse.profile import load_profile


def validate(j: JiraClient, body: dict) -> tuple[int, dict | str]:
    r = j.s.post(f"{j.site}/rest/servicedeskapi/request/validate",
                 headers={"X-ExperimentalApi": "opt-in"}, json=body, timeout=60)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.text[:500]


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        print(__doc__)
        return 1
    body = json.load(open(args[0], encoding="utf-8"))
    cfg, email = load_config(), load_profile().tmu_email
    token = get_token(email)
    if not token:
        print("No saved token; run: .venv/bin/python -m tools.jira_token")
        return 1
    j = JiraClient(cfg["jira_site"], email, token,
                   cfg["jira_service_desk_id"], cfg["jira_request_type_id"])

    status, res = validate(j, body)
    print(f"full body -> HTTP {status}\n{json.dumps(res, indent=2)[:3000]}")

    if "--bisect" in sys.argv:
        answers = body["form"]["answers"]
        print("\nLeaving out one answer at a time:")
        for qid in list(answers):
            trial = json.loads(json.dumps(body))
            del trial["form"]["answers"][qid]
            status, res = validate(j, trial)
            msg = res.get("errorMessage", "") if isinstance(res, dict) else res
            print(f"  without {qid:>3} {list(answers[qid])[0]:8} -> HTTP {status} {msg[:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

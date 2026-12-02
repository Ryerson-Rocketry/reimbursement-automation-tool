"""Dev helper until the UI exists: save/check/remove your Atlassian API token.

The token goes in the OS keychain (keyring), never in config.json.
Run from the project root:  .venv/bin/python -m tools.jira_token
"""

import getpass
import sys
import webbrowser

from reimburse.config import load_config
from reimburse.jira_client import (TOKEN_PAGE, AuthError, JiraClient, delete_token,
                                   get_token, save_token)


def main() -> int:
    cfg = load_config()
    email = input("TMU email (Atlassian login): ").strip()
    if not email:
        return 1
    if "--delete" in sys.argv:
        delete_token(email)
        print("Token removed.")
        return 0

    token = get_token(email)
    if token:
        print("A token is already saved for this email; checking it...")
    else:
        if input("Open the API token page in your browser? [y/N] ").lower() == "y":
            webbrowser.open(TOKEN_PAGE)
        token = getpass.getpass("Paste API token (hidden): ").strip()

    client = JiraClient(cfg["jira_site"], email, token,
                        cfg["jira_service_desk_id"], cfg["jira_request_type_id"])
    try:
        client.validate()
    except AuthError as e:
        print(f"Rejected: {e}")
        return 1
    save_token(email, token)
    print("Token is valid and saved in the system keychain.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

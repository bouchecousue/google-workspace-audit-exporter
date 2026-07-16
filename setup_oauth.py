from __future__ import annotations

import os

from google_auth_oauthlib.flow import InstalledAppFlow

from web.exporter import CREDENTIALS_FILE, SCOPES, TOKEN_FILE, auth_status


def main() -> None:
    status = auth_status()
    if status["ready"]:
        print("Google Workspace authorization is ready.")
        return
    if TOKEN_FILE.exists():
        raise SystemExit(
            "token.json exists but is not usable. Preserve or move it aside, then run make auth again."
        )
    if not CREDENTIALS_FILE.exists():
        raise SystemExit(
            "credentials.json was not found. Download a Desktop app OAuth file and place it in the project root."
        )

    flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
    credentials = flow.run_local_server(port=0)
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(credentials.to_json())
        handle.write("\n")
    print("Authorization complete. token.json was created with owner-only permissions.")


if __name__ == "__main__":
    main()

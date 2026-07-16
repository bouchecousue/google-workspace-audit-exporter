# Google Workspace Audit Exporter

![BoucheCousue character securing documents in a verified audit export](docs/google-workspace-audit-exporter.webp)

Extract audit logs from Google Workspace **without being constrained by the Admin Console export limits** (10,000 or 100,000 rows depending on log type).

## The Problem

Google Workspace Admin Console has hard limits on log exports:
- **CSV exports**: capped at **100,000 rows**
- **Some log types** (e.g., email logs): capped at **10,000 rows**
- **Google Sheets exports** (Enterprise Plus only): up to 30M rows, but CSV remains limited

Large investigations can exceed those limits, leaving an incomplete export in the Admin Console.

## The Solution

This tool uses the **Google Workspace Reports API** (`activities.list` endpoint) to query audit logs directly, with full pagination support. It bypasses the UI export limits entirely and outputs raw JSON data that can be parsed, filtered, and analyzed.

**Reference**: [Google Workspace Log Extraction - SANS Institute](https://www.sans.org/blog/google-workspace-log-extraction)

## How It Works

1. Authenticates to the Google Workspace Admin SDK Reports API via OAuth 2.0
2. Queries Drive audit activity for one user, all users, or a specific shared drive
3. Applies focused presets for opens/downloads, sharing changes, or all Drive activity
4. Automatically paginates through all results using `nextPageToken`
5. Produces raw JSON, flattened CSV, and an optional SHA-256 evidence bundle

## Prerequisites

### 1. Google Cloud Project Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project (or use an existing one)
3. Enable the **Admin SDK API**:
   - Navigate to **APIs & Services > Library**
   - Search for "Admin SDK API" and enable it
4. Create **OAuth 2.0 credentials**:
   - Go to **APIs & Services > Credentials**
   - Click **Create Credentials > OAuth client ID**
   - Choose **Desktop app**
   - Download the JSON file and save it as `credentials.json` in this project directory

### 2. Admin Permissions

The Google Workspace account used for authentication must have **admin privileges** with access to audit logs (Super Admin or a custom role with Reports API access).

### 3. Local tools

- [UV](https://docs.astral.sh/uv/)
- Node.js 20 or newer
- GNU Make (included with standard macOS and Linux developer tools)

## Quick Start

```bash
make setup
make auth
make run
```

Before `make auth`, add the downloaded Desktop app OAuth file through the web interface or place it at `credentials.json` in the project root. The browser authorization flow creates a local `token.json` with owner-only permissions. Both files are ignored by Git.

Open [http://127.0.0.1:8787](http://127.0.0.1:8787). The interface shows exactly which setup step is incomplete and can re-check authorization without restarting the server.

### Get the OAuth credentials

1. Create or select a Google Cloud project, then enable the **Admin SDK API**.
2. Open **Google Auth platform > Branding**. Choose **Get Started** if the platform is not configured yet, then provide the app and contact information.
3. Under **Audience**, choose **Internal** for an app used only inside your Workspace organization.
4. Open **Google Auth platform > Clients**, choose **Create Client**, then select **Desktop app**.
5. Create the client and download its JSON file. Drop it onto the setup panel; the app validates it and stores it locally as `credentials.json`.

Google maintains the current console steps in the [Admin SDK Reports API Python quickstart](https://developers.google.com/workspace/admin/reports/v1/quickstart/python).

The upload endpoint accepts only a small Desktop OAuth JSON document, writes it once with owner-only permissions, and refuses to replace an existing credentials file. It never returns credential values to the browser.

### Output

- `output/drive_logs_YYYYMMDD_HHMMSS.json` — Raw JSON with all log entries
- `output/drive_logs_YYYYMMDD_HHMMSS.csv` — Flattened CSV for spreadsheet analysis
- Web evidence bundles contain raw JSON, flattened CSV, an evidence manifest, and SHA-256 checksums in one ZIP archive

## Web Interface

The local web app provides validated export controls, live page/event progress, export history,
and direct CSV, JSON, and evidence ZIP downloads. It binds to `127.0.0.1` and uses the existing
local OAuth files.

Available audit scopes:

- **User** — activity attributed to one Workspace account
- **All users** — domain-wide Drive activity using the Reports API `all` user key
- **Shared drive** — domain-wide activity narrowed with the shared drive ID filter

Available activity presets:

- **Opened or downloaded** — view, access, sync, prefetch, and download events
- **Downloads only** — explicit download events
- **Views and opens** — view, access, and prefetch events
- **Sharing and permission changes** — access, scope, owner, membership, publishing, and shared-drive setting changes
- **All Drive activity** — every Drive event returned for the selected scope and period

For frontend development, run `make run` and `make dev` in separate terminals.
Vite serves the UI at `http://127.0.0.1:5173` and proxies `/api` to the Python server.

### Evidence preservation

Each web export receives a unique directory under `output/web_exports/`. CSV, raw JSON, the
final manifest, and optional evidence bundle are created once with exclusive file writes. Existing
export directories and files are never reused or overwritten. Every downloadable file records its
SHA-256 digest in the run manifest; the ZIP also carries source-file checksums for independent
integrity verification.

## Command-Line Export

The web interface is recommended. For automation, the legacy CLI requires every case-specific value per run and has no personal defaults:

```bash
WORKSPACE_USER_EMAIL=auditor@example.com \
WORKSPACE_START_TIME=2025-01-01T00:00:00Z \
WORKSPACE_END_TIME=2025-01-02T00:00:00Z \
WORKSPACE_EVENT_NAME=download \
uv run python extract_drive_logs.py
```

## API Details

- **Endpoint**: `GET /admin/reports/v1/activity/users/{userKey}/applications/drive`
- **OAuth Scope**: `https://www.googleapis.com/auth/admin.reports.audit.readonly`
- **Pagination**: Automatic via `nextPageToken`, 1000 results per page by default
- **Retention**: Drive logs are available for the last 180 days

## Alternative Tools

- [ALFA](https://github.com/invictus-ir/ALFA) — Automated Audit Log Forensic Analysis with MITRE ATT&CK mapping
- [FOR509 GWS script](https://github.com/dlcowen/sansfor509/tree/main/GWS/gws-log-collection) — SANS forensics log collection script

## Before Publishing

Run the complete local gate:

```bash
make check
uv run pre-commit run --all-files
```

The public-safety hook rejects non-example email addresses, OAuth client identifiers, credential values, private keys, tracked OAuth files, and common evidence export filenames. The ignore rules cover credentials, environment files, build output, and raw exports.

The server intentionally binds to `127.0.0.1`. Do not expose it on a network interface without adding an authenticated access layer in front of the application.

## Data Safety

See [AGENTS.md](AGENTS.md) for strict data protection rules. **No delete operations are permitted** — all data must be preserved with full integrity.

No license has been selected. Add the appropriate license before accepting external reuse or contributions.

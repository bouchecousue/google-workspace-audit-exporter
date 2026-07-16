#!/usr/bin/env python3
"""
Google Workspace Drive Log Extractor

Extracts Drive audit logs via the Reports API, bypassing the Admin Console
export limits (10,000 / 100,000 rows). Handles full pagination automatically.

Usage:
    WORKSPACE_USER_EMAIL=auditor@example.com \
    WORKSPACE_START_TIME=2025-01-01T00:00:00Z \
    WORKSPACE_END_TIME=2025-01-02T00:00:00Z \
    uv run python extract_drive_logs.py
"""

import csv
import json
import os
import sys
import time
from datetime import datetime

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# =============================================================================
# CONFIGURATION - supplied per run through environment variables
# =============================================================================

# User whose Drive activity to extract
USER_EMAIL = os.environ.get("WORKSPACE_USER_EMAIL", "")

# Time window (RFC 3339 format, UTC)
# End time is exclusive, so use the day AFTER your last day of interest
START_TIME = os.environ.get("WORKSPACE_START_TIME", "")
END_TIME = os.environ.get("WORKSPACE_END_TIME", "")

# Drive event type: "download", "view", "edit", "create", "upload", etc.
EVENT_NAME = os.environ.get("WORKSPACE_EVENT_NAME", "download")

# Max results per API page (1000 is the API maximum)
MAX_RESULTS_PER_PAGE = 1000

# Output directory
OUTPUT_DIR = "output"

# =============================================================================
# AUTH CONFIGURATION
# =============================================================================

SCOPES = ["https://www.googleapis.com/auth/admin.reports.audit.readonly"]
CREDENTIALS_FILE = "credentials.json"
TOKEN_FILE = "token.json"


def authenticate():
    """Authenticate via OAuth 2.0 and return credentials."""
    creds = None

    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            print("Refreshing expired token...")
            creds.refresh(Request())
        else:
            if os.path.exists(TOKEN_FILE):
                print("ERROR: token.json exists but is not usable.")
                print("Preserve or move it aside, then run make auth to authorize again.")
                sys.exit(1)
            if not os.path.exists(CREDENTIALS_FILE):
                print(f"ERROR: {CREDENTIALS_FILE} not found.")
                print("Download OAuth 2.0 Desktop credentials from Google Cloud Console")
                print("and save them as credentials.json in this directory.")
                sys.exit(1)

            print("Starting OAuth flow - a browser window will open...")
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)

        with open(TOKEN_FILE, "x") as token:
            token.write(creds.to_json())
        print("Token saved.")

    return creds


def extract_logs(service):
    """Extract all Drive logs with full pagination."""
    all_activities = []
    page_count = 0
    next_page_token = None

    print(f"\nExtracting Drive '{EVENT_NAME}' events for: {USER_EMAIL}")
    print(f"Time range: {START_TIME} to {END_TIME}")
    print("-" * 60)

    while True:
        page_count += 1

        try:
            request_params = {
                "userKey": USER_EMAIL,
                "applicationName": "drive",
                "eventName": EVENT_NAME,
                "startTime": START_TIME,
                "endTime": END_TIME,
                "maxResults": MAX_RESULTS_PER_PAGE,
            }

            if next_page_token:
                request_params["pageToken"] = next_page_token

            results = service.activities().list(**request_params).execute()

        except HttpError as e:
            if e.resp.status == 429:
                # Rate limited — back off and retry
                wait_time = 30
                print(f"  Rate limited. Waiting {wait_time}s before retrying...")
                time.sleep(wait_time)
                continue
            else:
                print(f"  API error: {e}")
                raise

        activities = results.get("items", [])
        all_activities.extend(activities)

        print(f"  Page {page_count}: retrieved {len(activities)} events "
              f"(total so far: {len(all_activities)})")

        # Save intermediate results every 50 pages as a safety measure
        if page_count % 50 == 0:
            save_intermediate(all_activities, page_count)

        next_page_token = results.get("nextPageToken")
        if not next_page_token:
            break

        # Small delay to be respectful of rate limits
        time.sleep(0.5)

    print("-" * 60)
    print(f"Extraction complete: {len(all_activities)} total events across {page_count} pages")

    return all_activities


def save_intermediate(activities, page_count):
    """Save intermediate results to avoid data loss on long extractions."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    intermediate_file = os.path.join(OUTPUT_DIR, f"intermediate_page{page_count}.json")
    with open(intermediate_file, "x") as f:
        json.dump(activities, f, indent=2)
    print(f"  >> Intermediate save: {intermediate_file} ({len(activities)} events)")


def flatten_activity(activity):
    """Flatten a single activity record for CSV export."""
    row = {
        "time": activity.get("id", {}).get("time", ""),
        "actor_email": activity.get("actor", {}).get("email", ""),
        "actor_profile_id": activity.get("actor", {}).get("profileId", ""),
        "ip_address": activity.get("ipAddress", ""),
    }

    # Extract event details
    events = activity.get("events", [])
    if events:
        event = events[0]
        row["event_type"] = event.get("type", "")
        row["event_name"] = event.get("name", "")

        # Extract event parameters
        for param in event.get("parameters", []):
            name = param.get("name", "")
            # Parameters can have different value types
            value = (param.get("value")
                     or param.get("intValue")
                     or param.get("boolValue")
                     or param.get("multiValue")
                     or param.get("multiIntValue")
                     or "")
            if isinstance(value, list):
                value = "; ".join(str(v) for v in value)
            row[name] = value

    return row


def save_json(activities, filepath):
    """Save activities as JSON."""
    with open(filepath, "x") as f:
        json.dump(activities, f, indent=2)
    size_mb = os.path.getsize(filepath) / (1024 * 1024)
    print(f"JSON saved: {filepath} ({size_mb:.1f} MB)")


def save_csv(activities, filepath):
    """Save activities as flattened CSV."""
    if not activities:
        print("No activities to save as CSV.")
        return

    # Flatten all activities and collect all field names
    rows = [flatten_activity(a) for a in activities]
    all_fields = set()
    for row in rows:
        all_fields.update(row.keys())

    # Sort fields with common ones first
    priority_fields = [
        "time", "actor_email", "actor_profile_id", "ip_address",
        "event_type", "event_name", "doc_title", "doc_id", "doc_type",
        "owner", "primary_event",
    ]
    sorted_fields = [f for f in priority_fields if f in all_fields]
    sorted_fields += sorted(all_fields - set(priority_fields))

    with open(filepath, "x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=sorted_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    size_mb = os.path.getsize(filepath) / (1024 * 1024)
    print(f"CSV saved: {filepath} ({size_mb:.1f} MB, {len(rows)} rows)")


def main():
    print("=" * 60)

    missing = [
        name
        for name, value in (
            ("WORKSPACE_USER_EMAIL", USER_EMAIL),
            ("WORKSPACE_START_TIME", START_TIME),
            ("WORKSPACE_END_TIME", END_TIME),
        )
        if not value
    ]
    if missing:
        print(f"Missing required settings: {', '.join(missing)}")
        print("Use the web interface for guided setup, or provide these values per CLI run.")
        sys.exit(2)
    print("Google Workspace Drive Log Extractor")
    print("=" * 60)

    # Authenticate
    creds = authenticate()
    service = build("admin", "reports_v1", credentials=creds)

    # Extract logs
    activities = extract_logs(service)

    if not activities:
        print("\nNo events found for the specified criteria.")
        return

    # Save results
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    json_path = os.path.join(OUTPUT_DIR, f"drive_logs_{timestamp}.json")
    csv_path = os.path.join(OUTPUT_DIR, f"drive_logs_{timestamp}.csv")

    save_json(activities, json_path)
    save_csv(activities, csv_path)

    print(f"\nDone! {len(activities)} events extracted and saved.")


if __name__ == "__main__":
    main()

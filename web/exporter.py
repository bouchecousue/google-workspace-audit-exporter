from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import time
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_ROOT = Path(os.environ.get("WORKSPACE_AUDIT_HOME", BASE_DIR)).expanduser().resolve()
OUTPUT_ROOT = CONFIG_ROOT / "output" / "web_exports"
CREDENTIALS_FILE = CONFIG_ROOT / "credentials.json"
TOKEN_FILE = CONFIG_ROOT / "token.json"
SCOPES = ["https://www.googleapis.com/auth/admin.reports.audit.readonly"]
MAX_RESULTS_PER_PAGE = 1000

PRESET_EVENT_NAMES = {
    "opened_downloaded": {
        "download",
        "sync_item_content",
        "view",
        "access_item_content",
        "prefetch_item_content",
    },
    "downloads": {"download"},
    "views": {"view", "access_item_content", "prefetch_item_content"},
    "sharing_changes": {
        "change_acl_editors",
        "change_document_access_scope",
        "change_document_access_scope_hierarchy_reconciled",
        "change_owner",
        "change_user_access",
        "change_user_access_hierarchy_reconciled",
        "disable_inherited_permissions",
        "publish_change",
        "shared_drive_membership_change",
        "shared_drive_settings_change",
    },
    "all": None,
}

PRESET_LABELS = {
    "opened_downloaded": "Opened or downloaded",
    "downloads": "Downloads only",
    "views": "Views and opens",
    "sharing_changes": "Sharing and permission changes",
    "all": "All Drive activity",
}

ProgressCallback = Callable[[dict[str, Any]], None]


class ExportConfigurationError(ValueError):
    pass


class AuthenticationUnavailableError(RuntimeError):
    pass


@dataclass(frozen=True)
class ExportOptions:
    user_email: str | None
    start_time: datetime
    end_time: datetime
    preset: str
    formats: tuple[str, ...]
    timezone: str = "Europe/Paris"
    scope: str = "user"
    shared_drive_id: str | None = None

    @property
    def user_key(self) -> str:
        return self.user_email if self.scope == "user" and self.user_email else "all"

    @property
    def scope_label(self) -> str:
        if self.scope == "domain":
            return "All users"
        if self.scope == "shared_drive":
            return "Shared drive"
        return self.user_email or "User"

    def validate(self) -> None:
        if self.preset not in PRESET_EVENT_NAMES:
            raise ExportConfigurationError(f"Unknown activity preset: {self.preset}")
        if self.scope not in {"user", "domain", "shared_drive"}:
            raise ExportConfigurationError(f"Unknown export scope: {self.scope}")
        if self.scope == "user" and not self.user_email:
            raise ExportConfigurationError("A user email is required for user scope")
        if self.scope != "user" and self.user_email:
            raise ExportConfigurationError("User email is only valid for user scope")
        if self.scope == "shared_drive" and not self.shared_drive_id:
            raise ExportConfigurationError("A shared drive ID is required")
        if self.scope != "shared_drive" and self.shared_drive_id:
            raise ExportConfigurationError("Shared drive ID is only valid for shared drive scope")
        if self.shared_drive_id and not re.fullmatch(r"[A-Za-z0-9_-]{5,200}", self.shared_drive_id):
            raise ExportConfigurationError("Shared drive ID contains unsupported characters")
        if self.start_time.tzinfo is None or self.end_time.tzinfo is None:
            raise ExportConfigurationError("Start and end times must include a timezone")
        if self.end_time <= self.start_time:
            raise ExportConfigurationError("End time must be after start time")
        if not self.formats or not set(self.formats).issubset({"csv", "json", "bundle"}):
            raise ExportConfigurationError("Choose CSV, raw JSON, an evidence bundle, or a combination")
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ExportConfigurationError(f"Unknown timezone: {self.timezone}") from exc


def auth_status() -> dict[str, Any]:
    token_valid = False
    token_refreshable = False
    if TOKEN_FILE.exists():
        try:
            creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
            token_valid = bool(creds.valid)
            token_refreshable = bool(creds.refresh_token)
        except (ValueError, OSError):
            pass

    return {
        "credentials_present": CREDENTIALS_FILE.exists(),
        "token_present": TOKEN_FILE.exists(),
        "token_valid": token_valid,
        "token_refreshable": token_refreshable,
        "ready": CREDENTIALS_FILE.exists() and TOKEN_FILE.exists() and (
            token_valid or token_refreshable
        ),
    }


def load_credentials() -> Credentials:
    if not TOKEN_FILE.exists():
        raise AuthenticationUnavailableError(
            "token.json is missing. Run the command-line OAuth flow first."
        )

    creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds.valid:
        if not creds.expired or not creds.refresh_token:
            raise AuthenticationUnavailableError(
                "The saved Google authorization is no longer usable. Re-run OAuth."
            )
        creds.refresh(Request())
    return creds


def allocate_export_id(now: datetime | None = None) -> str:
    timestamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    return f"{timestamp}_{uuid.uuid4().hex[:10]}"


def _rfc3339(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _event_count(activities: list[dict[str, Any]]) -> int:
    return sum(max(1, len(activity.get("events", []))) for activity in activities)


def _filter_activities(
    activities: list[dict[str, Any]], event_names: set[str] | None
) -> list[dict[str, Any]]:
    if event_names is None:
        return activities

    filtered: list[dict[str, Any]] = []
    for activity in activities:
        matching_events = [
            event for event in activity.get("events", []) if event.get("name") in event_names
        ]
        if matching_events:
            filtered.append({**activity, "events": matching_events})
    return filtered


def _query_progress(query_index: int, query_count: int, page_count: int, complete: bool) -> int:
    query_fraction = 1.0 if complete else min(0.92, 1 - math.exp(-page_count / 6))
    overall_fraction = (query_index + query_fraction) / query_count
    return min(82, round(8 + 74 * overall_fraction))


def extract_activities(
    service: Any,
    options: ExportOptions,
    progress: ProgressCallback,
) -> tuple[list[dict[str, Any]], int]:
    event_names = PRESET_EVENT_NAMES[options.preset]
    query_event_names = sorted(event_names) if event_names else [None]
    activities: list[dict[str, Any]] = []
    total_page_count = 0

    for query_index, event_name in enumerate(query_event_names):
        query_page_count = 0
        next_page_token: str | None = None
        while True:
            query_page_count += 1
            total_page_count += 1
            request_params: dict[str, Any] = {
                "userKey": options.user_key,
                "applicationName": "drive",
                "startTime": _rfc3339(options.start_time),
                "endTime": _rfc3339(options.end_time),
                "maxResults": MAX_RESULTS_PER_PAGE,
            }
            if event_name:
                request_params["eventName"] = event_name
            if options.scope == "shared_drive" and options.shared_drive_id:
                request_params["filters"] = f"shared_drive_id=={options.shared_drive_id}"
            if next_page_token:
                request_params["pageToken"] = next_page_token

            while True:
                try:
                    results = service.activities().list(**request_params).execute()
                    break
                except HttpError as exc:
                    if exc.resp.status != 429:
                        raise
                    progress(
                        {
                            "stage": "rate_limited",
                            "message": "Google rate limit reached. Retrying in 30 seconds.",
                            "progress": _query_progress(
                                query_index,
                                len(query_event_names),
                                query_page_count,
                                False,
                            ),
                            "pages": total_page_count - 1,
                            "events": _event_count(activities),
                        }
                    )
                    time.sleep(30)

            page_items = results.get("items", [])
            if event_name:
                page_items = _filter_activities(page_items, {event_name})
            activities.extend(page_items)
            next_page_token = results.get("nextPageToken")
            progress(
                {
                    "stage": "fetching",
                    "message": (
                        f"Fetched {event_name or 'all events'} · "
                        f"query {query_index + 1} of {len(query_event_names)}"
                    ),
                    "progress": _query_progress(
                        query_index,
                        len(query_event_names),
                        query_page_count,
                        not next_page_token,
                    ),
                    "pages": total_page_count,
                    "events": _event_count(activities),
                }
            )

            if not next_page_token:
                break
            time.sleep(0.15)

    return activities, total_page_count


def _parameter_value(parameter: dict[str, Any]) -> Any:
    for key in ("value", "intValue", "boolValue", "multiValue", "multiIntValue"):
        if key in parameter:
            value = parameter[key]
            return "; ".join(str(item) for item in value) if isinstance(value, list) else value
    return ""


def flatten_activities(
    activities: list[dict[str, Any]], timezone_name: str
) -> list[dict[str, Any]]:
    timezone = ZoneInfo(timezone_name)
    rows: list[dict[str, Any]] = []

    for activity in activities:
        activity_time = activity.get("id", {}).get("time", "")
        local_time = ""
        local_date = ""
        local_hour = ""
        if activity_time:
            parsed = datetime.fromisoformat(activity_time.replace("Z", "+00:00"))
            localized = parsed.astimezone(timezone)
            local_time = localized.isoformat(timespec="seconds")
            local_date = localized.date().isoformat()
            local_hour = localized.strftime("%H:00")

        base_row = {
            "local_time": local_time,
            "local_date": local_date,
            "local_hour": local_hour,
            "time": activity_time,
            "actor_email": activity.get("actor", {}).get("email", ""),
            "actor_profile_id": activity.get("actor", {}).get("profileId", ""),
            "ip_address": activity.get("ipAddress", ""),
        }
        events = activity.get("events", []) or [{}]
        for event in events:
            row = {
                **base_row,
                "event_type": event.get("type", ""),
                "event_name": event.get("name", ""),
            }
            for parameter in event.get("parameters", []):
                row[parameter.get("name", "")] = _parameter_value(parameter)
            rows.append(row)

    return rows


def _field_order(rows: list[dict[str, Any]]) -> list[str]:
    all_fields = {field for row in rows for field in row}
    priority = [
        "local_time",
        "local_date",
        "local_hour",
        "time",
        "actor_email",
        "actor_profile_id",
        "ip_address",
        "event_type",
        "event_name",
        "doc_title",
        "doc_id",
        "doc_type",
        "owner",
        "primary_event",
    ]
    return [field for field in priority if field in all_fields] + sorted(
        all_fields - set(priority)
    )


def _safe_fragment(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", value).strip("_") or "export"


def _write_json_exclusive(path: Path, value: Any) -> None:
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)


def _write_csv_exclusive(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = _field_order(rows) if rows else ["time", "actor_email", "event_name"]
    with path.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _write_text_exclusive(path: Path, value: str) -> None:
    with path.open("x", encoding="utf-8") as handle:
        handle.write(value)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _manifest_request(options: ExportOptions) -> dict[str, Any]:
    data = asdict(options)
    data["start_time"] = options.start_time.isoformat()
    data["end_time"] = options.end_time.isoformat()
    data["formats"] = list(options.formats)
    data["preset_label"] = PRESET_LABELS[options.preset]
    data["scope_label"] = options.scope_label
    return data


def _file_metadata(path: Path) -> dict[str, Any]:
    return {
        "name": path.name,
        "bytes": path.stat().st_size,
        "sha256": _sha256(path),
    }


def run_export(
    export_id: str,
    options: ExportOptions,
    progress: ProgressCallback,
    output_root: Path = OUTPUT_ROOT,
    service_factory: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    options.validate()
    export_dir = output_root / export_id
    export_dir.mkdir(parents=True, exist_ok=False)
    started_at = datetime.now(UTC)
    manifest_path = export_dir / "manifest.json"

    try:
        progress(
            {
                "stage": "authenticating",
                "message": "Validating Google authorization",
                "progress": 4,
                "pages": 0,
                "events": 0,
            }
        )
        factory = service_factory or (
            lambda: build(
                "admin", "reports_v1", credentials=load_credentials(), cache_discovery=False
            )
        )
        service = factory()
        progress(
            {
                "stage": "starting",
                "message": "Starting Drive audit query",
                "progress": 8,
                "pages": 0,
                "events": 0,
            }
        )
        activities, page_count = extract_activities(service, options, progress)
        rows = flatten_activities(activities, options.timezone)
        files: dict[str, dict[str, Any]] = {}
        include_bundle = "bundle" in options.formats
        include_json = "json" in options.formats or include_bundle
        include_csv = "csv" in options.formats or include_bundle
        if options.scope == "user":
            scope_fragment = options.user_email or "user"
        elif options.scope == "shared_drive":
            scope_fragment = f"shared_drive_{options.shared_drive_id or 'unknown'}"
        else:
            scope_fragment = "all_users"
        stem = "_".join(
            (
                "drive_audit",
                _safe_fragment(scope_fragment),
                options.start_time.date().isoformat(),
                options.end_time.date().isoformat(),
                export_id,
            )
        )

        if include_json:
            progress(
                {
                    "stage": "writing_json",
                    "message": "Writing raw JSON evidence",
                    "progress": 87,
                    "pages": page_count,
                    "events": len(rows),
                }
            )
            json_path = export_dir / f"{stem}.json"
            _write_json_exclusive(json_path, activities)
            files["json"] = _file_metadata(json_path)

        if include_csv:
            progress(
                {
                    "stage": "writing_csv",
                    "message": "Writing flattened CSV",
                    "progress": 94,
                    "pages": page_count,
                    "events": len(rows),
                }
            )
            csv_path = export_dir / f"{stem}.csv"
            _write_csv_exclusive(csv_path, rows)
            files["csv"] = _file_metadata(csv_path)

        if include_bundle:
            progress(
                {
                    "stage": "bundling",
                    "message": "Building SHA-256 evidence bundle",
                    "progress": 97,
                    "pages": page_count,
                    "events": len(rows),
                }
            )
            evidence_manifest_path = export_dir / f"{stem}.evidence_manifest.json"
            checksums_path = export_dir / f"{stem}.checksums.sha256"
            bundle_path = export_dir / f"{stem}.zip"
            evidence_manifest = {
                "id": export_id,
                "created_at": started_at.isoformat(),
                "request": _manifest_request(options),
                "events": len(rows),
                "activities": len(activities),
                "pages": page_count,
                "files": {key: files[key] for key in ("json", "csv")},
            }
            _write_json_exclusive(evidence_manifest_path, evidence_manifest)
            evidence_files = [json_path, csv_path, evidence_manifest_path]
            checksum_lines = [f"{_sha256(path)}  {path.name}" for path in evidence_files]
            _write_text_exclusive(checksums_path, "\n".join(checksum_lines) + "\n")
            with zipfile.ZipFile(
                bundle_path,
                mode="x",
                compression=zipfile.ZIP_DEFLATED,
                compresslevel=6,
            ) as archive:
                archive.write(json_path, arcname=json_path.name)
                archive.write(csv_path, arcname=csv_path.name)
                archive.write(evidence_manifest_path, arcname="evidence_manifest.json")
                archive.write(checksums_path, arcname="checksums.sha256")
            files["bundle"] = _file_metadata(bundle_path)

        completed_at = datetime.now(UTC)
        manifest = {
            "id": export_id,
            "status": "completed",
            "created_at": started_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "elapsed_seconds": round((completed_at - started_at).total_seconds(), 3),
            "request": _manifest_request(options),
            "events": len(rows),
            "activities": len(activities),
            "pages": page_count,
            "files": files,
        }
        _write_json_exclusive(manifest_path, manifest)
        progress(
            {
                "stage": "completed",
                "message": f"Export complete with {len(rows):,} events",
                "progress": 100,
                "pages": page_count,
                "events": len(rows),
                "manifest": manifest,
            }
        )
        return manifest
    except Exception as exc:
        failed_at = datetime.now(UTC)
        failure_manifest = {
            "id": export_id,
            "status": "failed",
            "created_at": started_at.isoformat(),
            "completed_at": failed_at.isoformat(),
            "elapsed_seconds": round((failed_at - started_at).total_seconds(), 3),
            "request": _manifest_request(options),
            "events": 0,
            "activities": 0,
            "pages": 0,
            "files": {},
            "error": str(exc),
        }
        if not manifest_path.exists():
            _write_json_exclusive(manifest_path, failure_manifest)
        progress(
            {
                "stage": "failed",
                "message": str(exc),
                "progress": 100,
                "error": str(exc),
                "manifest": failure_manifest,
            }
        )
        raise


def list_manifests(output_root: Path = OUTPUT_ROOT) -> list[dict[str, Any]]:
    if not output_root.exists():
        return []
    manifests: list[dict[str, Any]] = []
    for path in output_root.glob("*/manifest.json"):
        try:
            with path.open(encoding="utf-8") as handle:
                manifests.append(json.load(handle))
        except (json.JSONDecodeError, OSError):
            continue
    return sorted(manifests, key=lambda item: item.get("created_at", ""), reverse=True)


def resolve_download(export_id: str, file_format: str, output_root: Path = OUTPUT_ROOT) -> Path:
    if not re.fullmatch(r"[0-9TZ_]+[a-f0-9]{10}", export_id):
        raise FileNotFoundError(export_id)
    if file_format not in {"csv", "json", "bundle"}:
        raise FileNotFoundError(file_format)

    export_dir = (output_root / export_id).resolve()
    manifest_path = export_dir / "manifest.json"
    with manifest_path.open(encoding="utf-8") as handle:
        manifest = json.load(handle)
    filename = manifest.get("files", {}).get(file_format, {}).get("name")
    if not filename:
        raise FileNotFoundError(file_format)
    path = (export_dir / Path(filename).name).resolve()
    if path.parent != export_dir or not path.is_file():
        raise FileNotFoundError(file_format)
    return path

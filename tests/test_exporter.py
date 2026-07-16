import csv
import hashlib
import json
import zipfile
from datetime import UTC, datetime

import pytest

from web.exporter import ExportOptions, flatten_activities, run_export


def activity(event_names: list[str], *, title: str = "Evidence.pdf") -> dict:
    return {
        "id": {"time": "2025-01-15T13:00:00.000Z"},
        "actor": {"email": "auditor@example.com", "profileId": "example-profile"},
        "ipAddress": "192.0.2.1",
        "events": [
            {
                "type": "access",
                "name": event_name,
                "parameters": [
                    {"name": "doc_title", "value": title},
                    {"name": "doc_id", "value": f"id-{index}"},
                ],
            }
            for index, event_name in enumerate(event_names)
        ],
    }


class FakeRequest:
    def __init__(self, response: dict):
        self.response = response

    def execute(self) -> dict:
        return self.response


class FakeActivities:
    def __init__(self, pages_by_event: dict[str | None, list[dict]]):
        self.pages_by_event = pages_by_event
        self.calls: list[dict] = []

    def list(self, **kwargs):
        self.calls.append(kwargs)
        pages = self.pages_by_event.get(kwargs.get("eventName"), [{"items": []}])
        page_index = 1 if kwargs.get("pageToken") else 0
        return FakeRequest(pages[page_index])


class FakeService:
    def __init__(self, pages_by_event: dict[str | None, list[dict]]):
        self.resource = FakeActivities(pages_by_event)

    def activities(self):
        return self.resource


def options(
    preset: str = "opened_downloaded",
    formats: tuple[str, ...] = ("csv", "json"),
    scope: str = "user",
    user_email: str | None = "auditor@example.com",
    shared_drive_id: str | None = None,
) -> ExportOptions:
    return ExportOptions(
        user_email=user_email,
        start_time=datetime(2025, 1, 15, tzinfo=UTC),
        end_time=datetime(2025, 1, 16, tzinfo=UTC),
        preset=preset,
        formats=formats,
        timezone="Europe/Paris",
        scope=scope,
        shared_drive_id=shared_drive_id,
    )


def test_flatten_activities_keeps_every_event_and_local_time():
    rows = flatten_activities([activity(["download", "view"])], "Europe/Paris")

    assert [row["event_name"] for row in rows] == ["download", "view"]
    assert rows[0]["local_time"] == "2025-01-15T14:00:00+01:00"
    assert rows[0]["doc_title"] == "Evidence.pdf"


def test_run_export_filters_candidates_and_writes_new_evidence_files(tmp_path):
    service = FakeService(
        {
            "download": [
                {
                    "items": [activity(["download", "edit"])],
                    "nextPageToken": "page-2",
                },
                {"items": []},
            ],
            "view": [{"items": [activity(["view", "create"], title="Second.pdf")]}],
        }
    )
    updates = []

    manifest = run_export(
        "20260716T120000Z_0123456789",
        options(),
        updates.append,
        output_root=tmp_path,
        service_factory=lambda: service,
    )

    assert manifest["events"] == 2
    assert manifest["pages"] == 6
    assert {call["eventName"] for call in service.resource.calls} == {
        "access_item_content",
        "download",
        "prefetch_item_content",
        "sync_item_content",
        "view",
    }
    assert updates[-1]["stage"] == "completed"

    export_dir = tmp_path / manifest["id"]
    with (export_dir / manifest["files"]["json"]["name"]).open() as handle:
        raw = json.load(handle)
    assert [event["name"] for item in raw for event in item["events"]] == ["download", "view"]

    with (export_dir / manifest["files"]["csv"]["name"]).open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [row["event_name"] for row in rows] == ["download", "view"]


def test_download_preset_uses_api_event_filter(tmp_path):
    service = FakeService({"download": [{"items": [activity(["download"])]}]})

    run_export(
        "20260716T120001Z_0123456789",
        options("downloads"),
        lambda _: None,
        output_root=tmp_path,
        service_factory=lambda: service,
    )

    assert service.resource.calls[0]["eventName"] == "download"


def test_domain_scope_queries_all_users(tmp_path):
    service = FakeService({"download": [{"items": []}]})

    run_export(
        "20260716T120003Z_0123456789",
        options("downloads", scope="domain", user_email=None),
        lambda _: None,
        output_root=tmp_path,
        service_factory=lambda: service,
    )

    assert service.resource.calls == [
        {
            "userKey": "all",
            "applicationName": "drive",
            "startTime": "2025-01-15T00:00:00.000Z",
            "endTime": "2025-01-16T00:00:00.000Z",
            "maxResults": 1000,
            "eventName": "download",
        }
    ]


def test_sharing_preset_filters_a_shared_drive(tmp_path):
    service = FakeService(
        {"change_user_access": [{"items": [activity(["change_user_access", "view"])]}]}
    )

    manifest = run_export(
        "20260716T120004Z_0123456789",
        options(
            "sharing_changes",
            scope="shared_drive",
            user_email=None,
            shared_drive_id="example-drive-id",
        ),
        lambda _: None,
        output_root=tmp_path,
        service_factory=lambda: service,
    )

    assert manifest["events"] == 1
    assert all(call["userKey"] == "all" for call in service.resource.calls)
    assert all(
        call["filters"] == "shared_drive_id==example-drive-id"
        for call in service.resource.calls
    )
    assert {call["eventName"] for call in service.resource.calls} == {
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
    }


def test_evidence_bundle_contains_sources_manifest_and_checksums(tmp_path):
    service = FakeService({"download": [{"items": [activity(["download"])]}]})

    manifest = run_export(
        "20260716T120005Z_0123456789",
        options("downloads", formats=("bundle",)),
        lambda _: None,
        output_root=tmp_path,
        service_factory=lambda: service,
    )

    assert set(manifest["files"]) == {"csv", "json", "bundle"}
    assert all(
        len(file_metadata["sha256"]) == 64
        for file_metadata in manifest["files"].values()
    )
    export_dir = tmp_path / manifest["id"]
    bundle_path = export_dir / manifest["files"]["bundle"]["name"]
    assert hashlib.sha256(bundle_path.read_bytes()).hexdigest() == manifest["files"]["bundle"]["sha256"]

    with zipfile.ZipFile(bundle_path) as archive:
        names = set(archive.namelist())
        assert "evidence_manifest.json" in names
        assert "checksums.sha256" in names
        assert manifest["files"]["csv"]["name"] in names
        assert manifest["files"]["json"]["name"] in names
        checksum_text = archive.read("checksums.sha256").decode()
        assert manifest["files"]["csv"]["sha256"] in checksum_text
        assert manifest["files"]["json"]["sha256"] in checksum_text


def test_run_export_never_reuses_an_existing_directory(tmp_path):
    export_id = "20260716T120002Z_0123456789"
    existing = tmp_path / export_id
    existing.mkdir()
    marker = existing / "preserved.txt"
    marker.write_text("do not replace")

    with pytest.raises(FileExistsError):
        run_export(
            export_id,
            options(),
            lambda _: None,
            output_root=tmp_path,
            service_factory=lambda: FakeService({None: [{"items": []}]}),
        )

    assert marker.read_text() == "do not replace"

import json
import stat

from fastapi.testclient import TestClient

import web.backend as backend
from web.backend import app


client = TestClient(app)


def test_health_has_local_app_security_headers():
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "script-src 'self'" in response.headers["content-security-policy"]


def test_request_rejects_unknown_fields_before_starting_export():
    response = client.post(
        "/api/exports",
        json={
            "user_email": "auditor@example.com",
            "start_time": "2025-01-01T00:00:00Z",
            "end_time": "2025-01-02T00:00:00Z",
            "preset": "downloads",
            "formats": ["csv"],
            "timezone": "UTC",
            "unexpected": "value",
        },
    )

    assert response.status_code == 422


def test_request_requires_scope_specific_identifier():
    response = client.post(
        "/api/exports",
        json={
            "scope": "shared_drive",
            "user_email": None,
            "shared_drive_id": None,
            "start_time": "2025-01-01T00:00:00Z",
            "end_time": "2025-01-02T00:00:00Z",
            "preset": "sharing_changes",
            "formats": ["bundle"],
            "timezone": "UTC",
        },
    )

    assert response.status_code == 422


def test_domain_scope_does_not_accept_a_user_identifier():
    response = client.post(
        "/api/exports",
        json={
            "scope": "domain",
            "user_email": "auditor@example.com",
            "shared_drive_id": None,
            "start_time": "2025-01-01T00:00:00Z",
            "end_time": "2025-01-02T00:00:00Z",
            "preset": "downloads",
            "formats": ["csv"],
            "timezone": "UTC",
        },
    )

    assert response.status_code == 422


def test_untrusted_host_is_rejected():
    response = client.get("/api/health", headers={"Host": "untrusted.example"})

    assert response.status_code == 400


def test_credentials_upload_validates_and_never_replaces_file(tmp_path, monkeypatch):
    credentials_path = tmp_path / "credentials.json"
    monkeypatch.setattr(backend, "CREDENTIALS_FILE", credentials_path)
    payload = {
        "installed": dict(
            client_id="example-client",
            client_secret="example-secret",  # pragma: allowlist secret
            auth_uri="https://accounts.example.com/auth",
            token_uri="https://accounts.example.com/token",
            redirect_uris=["http://localhost"],
        )
    }

    response = client.post(
        "/api/setup/credentials",
        content=json.dumps(payload),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 201
    assert response.json() == {"status": "stored", "credentials_present": True}
    assert stat.S_IMODE(credentials_path.stat().st_mode) == 0o600

    second_response = client.post(
        "/api/setup/credentials",
        content=json.dumps(payload),
        headers={"Content-Type": "application/json"},
    )
    assert second_response.status_code == 409


def test_credentials_upload_rejects_non_desktop_configuration(tmp_path, monkeypatch):
    monkeypatch.setattr(backend, "CREDENTIALS_FILE", tmp_path / "credentials.json")

    response = client.post(
        "/api/setup/credentials",
        content=json.dumps({"web": {"client_id": "example-client"}}),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422

from pathlib import Path

from scripts.check_public_safety import is_sensitive_path, scan_text


def test_allows_reserved_example_addresses():
    assert scan_text(Path("example.txt"), "auditor@example.com") == []


def test_rejects_non_example_addresses_without_echoing_value():
    address = "user" + "@" + "company.test"
    findings = scan_text(Path("example.txt"), address)

    assert len(findings) == 1
    assert findings[0].reason == "non-example email address"


def test_rejects_sensitive_output_and_oauth_filenames():
    assert is_sensitive_path(Path("credentials.json"))
    assert is_sensitive_path(Path("output/drive_logs_20260101.json"))
    assert is_sensitive_path(Path("client_secret_desktop.json"))

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
ALLOWED_EMAIL_DOMAINS = {
    "example.com",
    "example.net",
    "example.org",
    "users.noreply.github.com",
}
SENSITIVE_FILENAMES = {
    ".env",
    "credentials.json",
    "token.json",
}
EMAIL_PATTERN = re.compile(r"(?<![\w.+-])([\w.+-]+)@([a-z0-9.-]+\.[a-z]{2,})(?![\w.-])", re.I)
OAUTH_CLIENT_PATTERN = re.compile(r"\b\d{6,}-[a-z0-9_-]{12,}\.apps\.googleusercontent\.com\b", re.I)
SECRET_JSON_PATTERN = re.compile(
    r'"(?:client_secret|refresh_token|access_token|id_token|private_key)"\s*:\s*"[^"\n]{8,}"',
    re.I,
)
PRIVATE_KEY_PATTERN = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    reason: str


def scan_text(path: Path, text: str) -> list[Finding]:
    findings: list[Finding] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        for match in EMAIL_PATTERN.finditer(line):
            if match.group(2).lower() not in ALLOWED_EMAIL_DOMAINS:
                findings.append(Finding(path, line_number, "non-example email address"))
        if OAUTH_CLIENT_PATTERN.search(line):
            findings.append(Finding(path, line_number, "Google OAuth client identifier"))
        if SECRET_JSON_PATTERN.search(line):
            findings.append(Finding(path, line_number, "credential value"))
        if PRIVATE_KEY_PATTERN.search(line):
            findings.append(Finding(path, line_number, "private key"))
    return findings


def repository_paths() -> list[Path]:
    output = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        text=True,
    )
    return [ROOT / value for value in output.splitlines() if value]


def is_sensitive_path(path: Path) -> bool:
    name = path.name.lower()
    return (
        name in SENSITIVE_FILENAMES
        or name.startswith("client_secret") and name.endswith(".json")
        or name.startswith("drive_logs_") and path.suffix.lower() in {".csv", ".json"}
        or name.startswith("intermediate_page") and path.suffix.lower() == ".json"
    )


def scan_path(path: Path) -> list[Finding]:
    relative = path.resolve().relative_to(ROOT)
    if is_sensitive_path(relative):
        return [Finding(relative, 1, "sensitive file must not be tracked")]
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    return scan_text(relative, text)


def main(arguments: list[str] | None = None) -> int:
    values = arguments if arguments is not None else sys.argv[1:]
    paths = [ROOT / value for value in values] if values else repository_paths()
    findings = [finding for path in paths if path.exists() for finding in scan_path(path)]
    if not findings:
        print(f"Public safety check passed ({len(paths)} files scanned).")
        return 0
    for finding in findings:
        print(f"{finding.path}:{finding.line}: {finding.reason}", file=sys.stderr)
    print(f"Public safety check failed with {len(findings)} finding(s).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

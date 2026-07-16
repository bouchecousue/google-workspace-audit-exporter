from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from web.exporter import (
    CREDENTIALS_FILE,
    OUTPUT_ROOT,
    ExportOptions,
    allocate_export_id,
    auth_status,
    list_manifests,
    resolve_download,
    run_export,
)


TERMINAL_STAGES = {"completed", "failed"}
MAX_CREDENTIAL_BYTES = 128 * 1024
REQUIRED_OAUTH_FIELDS = {
    "client_id",
    "client_secret",
    "auth_uri",
    "token_uri",
    "redirect_uris",
}


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["user", "domain", "shared_drive"] = "user"
    user_email: EmailStr | None = None
    shared_drive_id: str | None = Field(
        default=None,
        min_length=5,
        max_length=200,
        pattern=r"^[A-Za-z0-9_-]+$",
    )
    start_time: datetime
    end_time: datetime
    preset: Literal[
        "opened_downloaded",
        "downloads",
        "views",
        "sharing_changes",
        "all",
    ]
    formats: list[Literal["csv", "json", "bundle"]] = Field(min_length=1)
    timezone: str = Field(default="Europe/Paris", min_length=1, max_length=80)

    @field_validator("formats")
    @classmethod
    def unique_formats(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def validate_scope_fields(self) -> "ExportRequest":
        if self.scope == "user" and self.user_email is None:
            raise ValueError("User scope requires a Workspace email")
        if self.scope != "user" and self.user_email is not None:
            raise ValueError("User email is only valid for user scope")
        if self.scope == "shared_drive" and self.shared_drive_id is None:
            raise ValueError("Shared drive scope requires a shared drive ID")
        if self.scope != "shared_drive" and self.shared_drive_id is not None:
            raise ValueError("Shared drive ID is only valid for shared drive scope")
        return self


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="audit-export")

    def create(self, request: ExportRequest) -> dict[str, Any]:
        export_id = allocate_export_id()
        now = time.time()
        job = {
            "id": export_id,
            "status": "queued",
            "stage": "queued",
            "message": "Queued for export",
            "progress": 0,
            "pages": 0,
            "events": 0,
            "created_at": datetime.fromtimestamp(now).astimezone().isoformat(),
            "elapsed_seconds": 0,
            "request": request.model_dump(mode="json"),
            "version": 1,
            "timeline": [
                {
                    "stage": "queued",
                    "message": "Queued for export",
                    "timestamp": now,
                }
            ],
        }
        with self._lock:
            self._jobs[export_id] = job
        self._executor.submit(self._run, export_id, request)
        return self.get(export_id)

    def _run(self, export_id: str, request: ExportRequest) -> None:
        options = ExportOptions(
            user_email=str(request.user_email) if request.user_email else None,
            start_time=request.start_time,
            end_time=request.end_time,
            preset=request.preset,
            formats=tuple(request.formats),
            timezone=request.timezone,
            scope=request.scope,
            shared_drive_id=request.shared_drive_id,
        )

        try:
            run_export(export_id, options, lambda update: self.update(export_id, update))
        except Exception:
            return

    def update(self, export_id: str, update: dict[str, Any]) -> None:
        now = time.time()
        with self._lock:
            job = self._jobs[export_id]
            previous_stage = job["stage"]
            job.update(update)
            job["status"] = (
                "completed"
                if update.get("stage") == "completed"
                else "failed"
                if update.get("stage") == "failed"
                else "running"
            )
            created_timestamp = datetime.fromisoformat(job["created_at"]).timestamp()
            job["elapsed_seconds"] = round(now - created_timestamp, 1)
            job["version"] += 1
            if update.get("stage") != previous_stage or update.get("message") != job["timeline"][-1]["message"]:
                job["timeline"].append(
                    {
                        "stage": update.get("stage", previous_stage),
                        "message": update.get("message", ""),
                        "timestamp": now,
                    }
                )

    def get(self, export_id: str) -> dict[str, Any]:
        with self._lock:
            if export_id not in self._jobs:
                raise KeyError(export_id)
            return json.loads(json.dumps(self._jobs[export_id]))


jobs = JobStore()
app = FastAPI(
    title="Google Workspace Audit Exporter",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["127.0.0.1", "localhost", "testserver"],
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; "
        "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "auth": auth_status()}


@app.post("/api/setup/credentials", status_code=201)
async def store_credentials(request: Request) -> dict[str, Any]:
    if CREDENTIALS_FILE.exists():
        raise HTTPException(status_code=409, detail="credentials.json already exists")
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
        raise HTTPException(status_code=415, detail="Choose a JSON OAuth file")

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_CREDENTIAL_BYTES:
                raise HTTPException(status_code=413, detail="OAuth file must be smaller than 128 KB")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid content length") from exc

    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_CREDENTIAL_BYTES:
            raise HTTPException(status_code=413, detail="OAuth file must be smaller than 128 KB")
        content.extend(chunk)
    if not content:
        raise HTTPException(status_code=413, detail="OAuth file must be smaller than 128 KB")
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail="OAuth file is not valid JSON") from exc

    installed = payload.get("installed") if isinstance(payload, dict) else None
    if not isinstance(installed, dict) or not REQUIRED_OAUTH_FIELDS.issubset(installed):
        raise HTTPException(
            status_code=422,
            detail="Choose OAuth credentials created for a Desktop app",
        )
    text_fields = REQUIRED_OAUTH_FIELDS - {"redirect_uris"}
    text_values_valid = all(
        isinstance(installed.get(field), str) and installed[field].strip()
        for field in text_fields
    )
    redirect_uris = installed.get("redirect_uris")
    redirects_valid = (
        isinstance(redirect_uris, list)
        and bool(redirect_uris)
        and all(isinstance(uri, str) and uri for uri in redirect_uris)
    )
    if not text_values_valid or not redirects_valid:
        raise HTTPException(status_code=422, detail="OAuth file is missing required values")

    CREDENTIALS_FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(
            CREDENTIALS_FILE,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail="credentials.json already exists") from exc
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(bytes(content))
        handle.write(b"\n")
    return {"status": "stored", "credentials_present": True}


@app.get("/api/exports")
def exports() -> dict[str, Any]:
    return {"items": list_manifests()}


@app.post("/api/exports", status_code=202)
def create_export(request: ExportRequest) -> dict[str, Any]:
    if request.end_time <= request.start_time:
        raise HTTPException(status_code=422, detail="End time must be after start time")
    if not auth_status()["ready"]:
        raise HTTPException(status_code=409, detail="Google authorization is not ready")
    return jobs.create(request)


@app.get("/api/exports/{export_id}")
def export_status(export_id: str) -> dict[str, Any]:
    try:
        return jobs.get(export_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Export job not found") from exc


@app.get("/api/exports/{export_id}/events")
async def export_events(export_id: str) -> StreamingResponse:
    try:
        jobs.get(export_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Export job not found") from exc

    async def stream():
        last_version = -1
        last_emit = 0.0
        while True:
            try:
                job = jobs.get(export_id)
            except KeyError:
                break
            now = time.monotonic()
            if job["version"] != last_version:
                yield f"event: progress\ndata: {json.dumps(job)}\n\n"
                last_version = job["version"]
                last_emit = now
            elif now - last_emit > 15:
                yield ": keep-alive\n\n"
                last_emit = now
            if job["stage"] in TERMINAL_STAGES:
                break
            await asyncio.sleep(0.4)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/exports/{export_id}/download/{file_format}")
def download_export(export_id: str, file_format: str) -> FileResponse:
    try:
        path = resolve_download(export_id, file_format, OUTPUT_ROOT)
    except (FileNotFoundError, OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=404, detail="Export file not found") from exc
    media_types = {
        "csv": "text/csv",
        "json": "application/json",
        "bundle": "application/zip",
    }
    media_type = media_types.get(file_format, "application/octet-stream")
    return FileResponse(path, media_type=media_type, filename=path.name)


frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")

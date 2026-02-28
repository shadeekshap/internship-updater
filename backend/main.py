from __future__ import annotations

import plistlib
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import app as updater_core


ROOT = Path(__file__).resolve().parents[1]
LAUNCHD_LABEL = "com.shade.internshipupdater"
LAUNCH_AGENT_PATH = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"
DEFAULT_ACCOUNTS = [
    "spokhare@terpmail.umd.edu",
    "shadeekshapokharel@gmail.com",
]
DEFAULT_SETTINGS = {
    "start_date": "2025-06-26",
    "include_spam": True,
    "include_promotions_updates": True,
}


class SettingsPayload(BaseModel):
    accounts: list[str] = Field(min_length=1)
    start_date: str
    include_spam: bool = True
    include_promotions_updates: bool = True


class RunRequest(BaseModel):
    settings: Optional[SettingsPayload] = None


class ScheduleRequest(BaseModel):
    enabled: bool
    hour: int = Field(default=8, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)


app = FastAPI(title="Internship Updater API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _validate_date(value: str) -> None:
    datetime.strptime(value, "%Y-%m-%d")


def _settings_dict(payload: SettingsPayload) -> dict[str, Any]:
    _validate_date(payload.start_date)
    return {
        "start_date": payload.start_date,
        "include_spam": payload.include_spam,
        "include_promotions_updates": payload.include_promotions_updates,
    }


def _ensure_personal_defaults() -> tuple[list[str], dict[str, Any]]:
    accounts = updater_core.save_accounts(DEFAULT_ACCOUNTS)
    settings = updater_core.save_settings(DEFAULT_SETTINGS)
    return accounts, settings


def _schedule_status() -> dict[str, Any]:
    if not LAUNCH_AGENT_PATH.exists():
        return {"enabled": False, "hour": 8, "minute": 0}
    try:
        with LAUNCH_AGENT_PATH.open("rb") as f:
            data = plistlib.load(f)
        interval = data.get("StartCalendarInterval", {})
        return {
            "enabled": True,
            "hour": int(interval.get("Hour", 8)),
            "minute": int(interval.get("Minute", 0)),
        }
    except Exception:
        return {"enabled": True, "hour": 8, "minute": 0}


def _write_launch_agent(hour: int, minute: int) -> None:
    updater_core.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": [
            sys.executable,
            str(updater_core.ROOT / "app.py"),
            "--non-interactive",
        ],
        "WorkingDirectory": str(updater_core.ROOT),
        "RunAtLoad": True,
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "StandardOutPath": str(updater_core.OUTPUT_DIR / "launchd.out.log"),
        "StandardErrorPath": str(updater_core.OUTPUT_DIR / "launchd.err.log"),
    }
    LAUNCH_AGENT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LAUNCH_AGENT_PATH.open("wb") as f:
        plistlib.dump(payload, f)


def _run_launchctl(*args: str) -> None:
    result = subprocess.run(
        ["/bin/launchctl", *args],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        stderr = result.stderr.strip() or result.stdout.strip() or "launchctl command failed"
        raise RuntimeError(stderr)


@app.get("/api/settings")
def get_settings() -> dict[str, Any]:
    accounts, saved_settings = _ensure_personal_defaults()
    return {
        "accounts": accounts,
        "settings": {
            "start_date": saved_settings.get("start_date", ""),
            "include_spam": bool(saved_settings.get("include_spam", True)),
            "include_promotions_updates": bool(saved_settings.get("include_promotions_updates", True)),
        },
        "schedule": _schedule_status(),
    }


@app.post("/api/settings")
def save_settings(payload: SettingsPayload) -> dict[str, Any]:
    settings = _settings_dict(payload)
    updater_core.save_accounts(payload.accounts)
    updater_core.save_settings(settings)
    return {"ok": True}


@app.post("/api/run")
def run_scan(request: RunRequest) -> dict[str, Any]:
    try:
        # Personal/local mode: always use fixed accounts + fixed scan settings.
        accounts, saved_settings = _ensure_personal_defaults()
        result = updater_core.run_pipeline(settings=saved_settings, accounts=accounts)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    preview = result.combined_log_rows[:200]
    return {
        "tracked_applications": result.tracked_applications,
        "total_events": result.total_events,
        "needs_review_count": result.needs_review_count,
        "output_path": str(result.output_path),
        "rows": preview,
    }


@app.get("/api/results")
def get_results(limit: int = 500) -> dict[str, Any]:
    rows = updater_core.read_output_rows()
    if limit > 0:
        rows = rows[:limit]
    needs_review_count = sum(1 for row in rows if row.get("needs_review") == "Yes")
    return {
        "rows": rows,
        "total_events": len(rows),
        "needs_review_count": needs_review_count,
    }


@app.get("/api/download")
def download_csv() -> FileResponse:
    output_path = updater_core.OUTPUT_DIR / "internship_log.csv"
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="No CSV found yet. Run a scan first.")
    return FileResponse(path=output_path, filename="internship_log.csv", media_type="text/csv")


@app.post("/api/schedule")
def update_schedule(payload: ScheduleRequest) -> dict[str, Any]:
    try:
        if payload.enabled:
            _write_launch_agent(payload.hour, payload.minute)
            _run_launchctl("unload", str(LAUNCH_AGENT_PATH))
            _run_launchctl("load", str(LAUNCH_AGENT_PATH))
        else:
            if LAUNCH_AGENT_PATH.exists():
                _run_launchctl("unload", str(LAUNCH_AGENT_PATH))
                LAUNCH_AGENT_PATH.unlink(missing_ok=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "schedule": _schedule_status()}

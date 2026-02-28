# Internship Updater

Internship Updater scans Gmail for internship-related threads and generates one combined tracking CSV:

- `Submitted` (application confirmation)
- `In Progress` (assessment, interview, next steps, under review)
- `Rejected` (only if rejection is newer than positive updates for the same role)

It writes:

- `output/internship_log.csv`
  - one row per detected email event
  - derived final status per application key
  - uncertain rows flagged as `Needs Review`

## Quickstart

```bash
cd "/Users/shade/Internship/Internship_Updater"
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Gmail OAuth setup

1. In Google Cloud Console, create/use a project.
2. Enable Gmail API.
3. OAuth consent screen:
   - `External`
   - `Testing`
   - add your Gmail accounts as test users
4. Create OAuth client ID with application type `Desktop app`.
5. Download JSON and save as:
   - `config/credentials.json`

For public sharing, each user should create their own `credentials.json` and keep it local.

## CLI usage

### Configure accounts

```bash
cp config/accounts.example.json config/accounts.json
```

Edit `config/accounts.json`:

```json
{
  "accounts": [
    "your_email_1@gmail.com",
    "your_email_2@gmail.com"
  ]
}
```

### First run (interactive)

```bash
python app.py
```

### Daily run (non-interactive)

```bash
python app.py --non-interactive
```

## Local web app (React + FastAPI)

This project now includes:

- FastAPI backend: `backend/main.py`
- React frontend: `frontend/`

### 1) Start backend

```bash
cd "/Users/shade/Internship/Internship_Updater"
source .venv/bin/activate
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

### 2) Start frontend

```bash
cd "/Users/shade/Internship/Internship_Updater/frontend"
npm install
npm run dev
```

Open `http://localhost:5173`.

From the UI you can:

- set account emails, start date, and scan filters
- run scans and view table results
- download `internship_log.csv`
- enable/disable local daily scheduling (launchd)

## Backend API

- `GET /api/settings` - load saved settings + accounts + schedule status
- `POST /api/settings` - save accounts/settings
- `POST /api/run` - run scan and return summary + preview rows
- `GET /api/results` - fetch latest rows
- `GET /api/download` - download CSV
- `POST /api/schedule` - enable/disable daily launchd job

## macOS daily scheduler

Scheduling is managed through backend API/UI and writes:

- `~/Library/LaunchAgents/com.shade.internshipupdater.plist`

The launch agent runs:

- `python app.py --non-interactive`

Output logs:

- `output/launchd.out.log`
- `output/launchd.err.log`

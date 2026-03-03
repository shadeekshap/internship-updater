# Internship Updater

> Public repo note: The current frontend is configured for a personal workflow. To reuse this project with your own setup, update default accounts/date/filter values in `backend/main.py`.

## Make it work for yourself

Follow this once before running the app:

1. **Clone and install dependencies**
   ```bash
   git clone <your-repo-url>
   cd internship-updater
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cd frontend
   npm install
   cd ..
   ```

2. **Create your Gmail OAuth app (Google Cloud Console)**
   - Create/select a project
   - Enable **Gmail API**
   - OAuth consent screen:
     - User type: **External**
     - Publishing status: **Testing**
     - Add your email(s) as test users
   - Create OAuth Client ID:
     - Application type: **Desktop app**
   - Download the JSON and save it as:
     - `config/credentials.json`

3. **Set your own scan defaults**
   - Open `backend/main.py`
   - Edit `DEFAULT_ACCOUNTS` with your email address(es)
   - Edit `DEFAULT_SETTINGS`:
     - `start_date` in `YYYY-MM-DD`
     - `include_spam` (`True/False`)
     - `include_promotions_updates` (`True/False`)

4. **Run backend + frontend**
   - Terminal 1:
     ```bash
     cd "/absolute/path/to/internship-updater"
     source .venv/bin/activate
     uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
     ```
   - Terminal 2:
     ```bash
     cd "/absolute/path/to/internship-updater/frontend"
     npm run dev -- --host 127.0.0.1 --port 5173
     ```
   - Open: `http://127.0.0.1:5173`

5. **Use the app**
   - Click **Scan** to refresh one CSV:
     - `output/internship_log.csv`
   - Click **Open Connected Google Sheet** to open your sheet link.

6. **(Optional) Change Google Sheet destination**
   - Open `frontend/src/App.tsx`
   - Replace `SHEET_URL` with your own sheet link.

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

Open `http://127.0.0.1:5173`.

From the UI you can:

- run a scan (`Scan`) that refreshes one CSV file
- open your connected Google Sheet in a new tab

### Personal mode defaults in UI flow

The current UI flow is simplified for personal use:

- fixed accounts
- fixed start date (`2025-06-26`)
- fixed filters (`include_spam=true`, `include_promotions_updates=true`)

Each scan updates a single file:

- `output/internship_log.csv`

## Backend API (available)

- `GET /api/settings` - load saved settings + accounts + schedule status
- `POST /api/settings` - save accounts/settings
- `POST /api/run` - run scan and return summary + preview rows
- `GET /api/results` - fetch latest rows
- `GET /api/download` - download CSV
- `POST /api/schedule` - enable/disable daily launchd job

## Optional macOS daily scheduler

Scheduling can be managed through backend API and writes:

- `~/Library/LaunchAgents/com.shade.internshipupdater.plist`

The launch agent runs:

- `python app.py --non-interactive`

Output logs:

- `output/launchd.out.log`
- `output/launchd.err.log`

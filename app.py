from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime, parseaddr
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

ROOT = Path(__file__).resolve().parent
CONFIG_DIR = ROOT / "config"
TOKENS_DIR = CONFIG_DIR / "tokens"
OUTPUT_DIR = ROOT / "output"
SETTINGS_PATH = CONFIG_DIR / "settings.json"
ACCOUNTS_PATH = CONFIG_DIR / "accounts.json"
CREDS_PATH = CONFIG_DIR / "credentials.json"


@dataclass
class Event:
    account: str
    message_id: str
    thread_id: str
    date: str
    from_name: str
    from_email: str
    subject: str
    snippet: str
    company: str
    job_title: str
    event_type: str
    confidence: float
    confidence_reason: str


@dataclass
class PipelineRunResult:
    status_rows: list[dict[str, Any]]
    combined_log_rows: list[dict[str, Any]]
    output_path: Path

    @property
    def tracked_applications(self) -> int:
        return len(self.status_rows)

    @property
    def total_events(self) -> int:
        return len(self.combined_log_rows)

    @property
    def needs_review_count(self) -> int:
        return sum(1 for row in self.combined_log_rows if row.get("needs_review") == "Yes")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update internship status from Gmail.")
    parser.add_argument(
        "--start-date",
        help="Start date in YYYY-MM-DD. If omitted, script uses saved setting or asks.",
    )
    parser.add_argument(
        "--include-spam",
        action="store_true",
        help="Include spam folder in search.",
    )
    parser.add_argument(
        "--include-promotions-updates",
        action="store_true",
        help="Include Gmail Promotions/Updates categories.",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Do not prompt; use saved settings and defaults.",
    )
    return parser.parse_args()


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text())


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))


def prompt_bool(question: str, default: bool) -> bool:
    default_str = "Y/n" if default else "y/N"
    raw = input(f"{question} [{default_str}]: ").strip().lower()
    if not raw:
        return default
    return raw in {"y", "yes", "true", "1"}


def get_settings(args: argparse.Namespace) -> dict[str, Any]:
    saved = load_json(SETTINGS_PATH, {})
    settings: dict[str, Any] = {}

    if args.start_date:
        settings["start_date"] = args.start_date
    elif saved.get("start_date"):
        settings["start_date"] = saved["start_date"]
    elif not args.non_interactive:
        settings["start_date"] = input("Enter start date (YYYY-MM-DD): ").strip()
    else:
        raise ValueError("Missing start date. Use --start-date or run interactive mode.")

    if args.include_spam:
        settings["include_spam"] = True
    elif "include_spam" in saved:
        settings["include_spam"] = bool(saved["include_spam"])
    elif not args.non_interactive:
        settings["include_spam"] = prompt_bool("Include spam/trash?", True)
    else:
        settings["include_spam"] = True

    if args.include_promotions_updates:
        settings["include_promotions_updates"] = True
    elif "include_promotions_updates" in saved:
        settings["include_promotions_updates"] = bool(saved["include_promotions_updates"])
    elif not args.non_interactive:
        settings["include_promotions_updates"] = prompt_bool(
            "Include Promotions/Updates categories?", True
        )
    else:
        settings["include_promotions_updates"] = True

    # Validate date format
    datetime.strptime(settings["start_date"], "%Y-%m-%d")
    save_json(SETTINGS_PATH, settings)
    return settings


def get_accounts() -> list[str]:
    accounts_data = load_json(ACCOUNTS_PATH, None)
    if not accounts_data:
        raise FileNotFoundError(
            f"Missing {ACCOUNTS_PATH}. Copy config/accounts.example.json to config/accounts.json."
        )
    accounts = accounts_data.get("accounts", [])
    if not accounts:
        raise ValueError("No accounts configured in config/accounts.json")
    return accounts


def save_accounts(accounts: list[str]) -> list[str]:
    cleaned = [a.strip() for a in accounts if a and a.strip()]
    if not cleaned:
        raise ValueError("At least one account email is required.")
    save_json(ACCOUNTS_PATH, {"accounts": cleaned})
    return cleaned


def get_saved_settings() -> dict[str, Any]:
    return load_json(SETTINGS_PATH, {})


def save_settings(settings: dict[str, Any]) -> dict[str, Any]:
    normalized = {
        "start_date": settings["start_date"],
        "include_spam": bool(settings.get("include_spam", True)),
        "include_promotions_updates": bool(settings.get("include_promotions_updates", True)),
    }
    datetime.strptime(normalized["start_date"], "%Y-%m-%d")
    save_json(SETTINGS_PATH, normalized)
    return normalized


def gmail_service_for_account(account_email: str):
    TOKENS_DIR.mkdir(parents=True, exist_ok=True)
    token_path = TOKENS_DIR / f"{account_email}.json"
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDS_PATH.exists():
                raise FileNotFoundError(
                    f"Missing OAuth client file: {CREDS_PATH}. Download it from Google Cloud Console."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDS_PATH), SCOPES)
            creds = flow.run_local_server(
                port=0,
                authorization_prompt_message=(
                    f"Authorize Gmail account {account_email} by visiting this URL:\n{{url}}"
                ),
                login_hint=account_email,
            )
        token_path.write_text(creds.to_json())
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def build_query(start_date: str, include_promotions_updates: bool) -> str:
    dt = datetime.strptime(start_date, "%Y-%m-%d")
    query = [f"after:{dt.strftime('%Y/%m/%d')}", "-from:me"]
    if not include_promotions_updates:
        query.extend(["-category:promotions", "-category:updates"])
    # Keep only likely internship-related threads to reduce noise
    query.append(
        '("thank you for applying" OR "application received" OR "application submitted" OR '
        '"we received your application" OR internship OR intern OR interview OR assessment OR '
        '"under review" OR "next steps" OR "not moving forward" OR "regret to inform" OR recruiter OR hiring)'
    )
    return " ".join(query)


def list_messages(service, query: str, include_spam: bool) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    page_token = None
    while True:
        resp = (
            service.users()
            .messages()
            .list(
                userId="me",
                q=query,
                includeSpamTrash=include_spam,
                pageToken=page_token,
                maxResults=500,
            )
            .execute()
        )
        messages.extend(resp.get("messages", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return messages


def header_map(payload_headers: list[dict[str, str]]) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in payload_headers if "name" in h and "value" in h}


GENERIC_SENDER_WORDS = {
    "hiring team",
    "recruiting team",
    "talent acquisition",
    "careers",
    "jobs",
    "notifications",
    "support",
    "no-reply",
    "noreply",
}


def normalize_company_from_sender(from_name: str, from_email: str) -> tuple[str, float, str]:
    name = (from_name or "").strip()
    email = (from_email or "").strip().lower()
    if name:
        lowered = name.lower()
        for g in GENERIC_SENDER_WORDS:
            lowered = lowered.replace(g, "")
        cleaned = re.sub(r"[^a-zA-Z0-9& .'-]", " ", lowered).strip()
        cleaned = re.sub(r"\s+", " ", cleaned).title()
        if cleaned and len(cleaned) >= 3:
            return cleaned, 0.9, "from display name"
    domain = email.split("@")[-1] if "@" in email else ""
    root = domain.split(".")[0] if domain else ""
    if root:
        return root.replace("-", " ").title(), 0.6, "from sender domain"
    return "Unknown", 0.2, "missing sender information"


def clean_subject(subject: str) -> str:
    s = subject.strip()
    s = re.sub(r"^\s*(re|fw|fwd)\s*:\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_job_title(subject: str) -> tuple[str, float, str]:
    s = clean_subject(subject)
    if not s:
        return "Unknown", 0.2, "empty subject"

    patterns = [
        r'application (?:for|to)\s+"?([^"|]+?)"?(?:\s+at\s+.+)?$',
        r'thank you for applying(?: to)?\s+"?([^"|]+?)"?$',
        r'for\s+"?([^"|]+?)"?\s+(?:position|opportunity|role)$',
        r'([^|]+?)\s*-\s*(?:summer|fall|spring|winter)\s*\d{4}',
        r'^([^|]+?)\s*\|\s*careers?$',
    ]
    for p in patterns:
        m = re.search(p, s, flags=re.IGNORECASE)
        if m:
            title = re.sub(r"\s+", " ", m.group(1)).strip(" -:|")
            if len(title) >= 4:
                return title, 0.85, "parsed from subject pattern"

    # fallback: subject itself can still be useful
    if len(s) >= 6:
        return s, 0.5, "used full subject as title"
    return "Unknown", 0.2, "subject too short"


REJECTION_PATTERNS = [
    r"not moving forward",
    r"regret to inform",
    r"unfortunately",
    r"position (?:has been|is) filled",
    r"declined",
    r"other candidates",
    r"will not be proceeding",
    r"unable to offer",
    r"no longer under consideration",
]

NEXT_STEP_PATTERNS = [
    r"next step",
    r"interview",
    r"phone screen",
    r"technical screen",
    r"assessment",
    r"under review",
    r"complete .* application",
    r"coding assessment",
    r"hirevue",
    r"continue application",
]

APPLIED_PATTERNS = [
    r"thank you for applying",
    r"thank you for your interest",
    r"application received",
    r"application submitted",
    r"we received your application",
    r"you applied for this job",
    r"received your interest",
    r"we have received your",
]


HIRING_CONTEXT_PATTERNS = [
    r"\bintern(?:ship)?\b",
    r"\bnew grad\b",
    r"\bjob\b",
    r"\brole\b",
    r"\bposition\b",
    r"\bcandidate\b",
    r"\bcareers?\b",
    r"\brecruit(?:er|ing|ment)?\b",
    r"\bhiring\b",
    r"\binterview\b",
    r"\bassessment\b",
    r"\boffer\b",
    r"\bunder consideration\b",
    r"\bworkday\b",
    r"\bgreenhouse\b",
    r"\blever\b",
    r"\bicims\b",
    r"\bsmartrecruiters\b",
]

APPLICATION_SIGNAL_PATTERNS = [
    r"thank you for applying",
    r"thank you for your interest",
    r"application received",
    r"application submitted",
    r"we received your application",
    r"applied for this job",
    r"application for",
    r"we have received your",
    r"your candidacy",
]

ATS_SENDER_PATTERNS = [
    r"myworkday",
    r"greenhouse",
    r"lever",
    r"icims",
    r"smartrecruiters",
    r"successfactors",
    r"taleo",
    r"ashbyhq",
    r"jobs\.",
    r"careers\.",
]

NON_HIRING_NOISE_PATTERNS = [
    r"\brent\b",
    r"\bcart\b",
    r"\bcoupon\b",
    r"\bsale\b",
    r"\bshipping\b",
    r"\bdelivery\b",
    r"\border\b",
    r"\bbank\b",
    r"\bstatement\b",
    r"\bnewsletter\b",
    r"\bpromo(?:tion|tional)?\b",
    r"\btemu\b",
    r"\bspotify\b",
    r"\biheart\b",
    r"\bgithub\b",
]


def has_hiring_context(subject: str, snippet: str, from_name: str, from_email: str) -> bool:
    text = " ".join(
        [
            (subject or "").lower(),
            (snippet or "").lower(),
            (from_name or "").lower(),
            (from_email or "").lower(),
        ]
    )
    if any(re.search(p, text) for p in NON_HIRING_NOISE_PATTERNS):
        return False

    has_strong_hiring_signal = any(re.search(p, text) for p in HIRING_CONTEXT_PATTERNS)
    if has_strong_hiring_signal:
        return True

    has_application_signal = any(re.search(p, text) for p in APPLICATION_SIGNAL_PATTERNS)
    has_ats_sender_signal = any(re.search(p, (from_email or "").lower()) for p in ATS_SENDER_PATTERNS)
    sender = (from_email or "").lower()
    sender_looks_company = bool(re.search(r"\.(com|io|ai|co|org|edu)$", sender))
    return has_application_signal and (has_ats_sender_signal or sender_looks_company)


def detect_event_type(subject: str, snippet: str) -> str:
    text = f"{subject} {snippet}".lower()
    for p in REJECTION_PATTERNS:
        if re.search(p, text):
            return "Rejected"
    for p in NEXT_STEP_PATTERNS:
        if re.search(p, text):
            return "In Progress"
    for p in APPLIED_PATTERNS:
        if re.search(p, text):
            return "Submitted"
    return "Other"


def parse_message_date(date_raw: str) -> str:
    if not date_raw:
        return datetime.now(timezone.utc).isoformat()
    try:
        dt = parsedate_to_datetime(date_raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    except Exception:
        return datetime.now(timezone.utc).isoformat()


def fetch_events_for_account(service, account: str, query: str, include_spam: bool) -> list[Event]:
    events: list[Event] = []
    messages = list_messages(service, query, include_spam)
    for msg in messages:
        full = (
            service.users()
            .messages()
            .get(userId="me", id=msg["id"], format="metadata", metadataHeaders=["From", "Subject", "Date"])
            .execute()
        )
        payload = full.get("payload", {})
        headers = header_map(payload.get("headers", []))
        from_raw = headers.get("from", "")
        from_name, from_email = parseaddr(from_raw)
        subject = clean_subject(headers.get("subject", ""))
        date_iso = parse_message_date(headers.get("date", ""))
        snippet = full.get("snippet", "")

        if not has_hiring_context(subject, snippet, from_name, from_email):
            continue

        event_type = detect_event_type(subject, snippet)
        if event_type == "Other":
            continue

        company, company_conf, company_reason = normalize_company_from_sender(from_name, from_email)
        title, title_conf, title_reason = extract_job_title(subject)

        confidence = round((company_conf + title_conf) / 2.0, 2)
        confidence_reason = f"{company_reason}; {title_reason}"

        events.append(
            Event(
                account=account,
                message_id=full["id"],
                thread_id=full.get("threadId", ""),
                date=date_iso,
                from_name=from_name,
                from_email=from_email,
                subject=subject,
                snippet=snippet,
                company=company,
                job_title=title,
                event_type=event_type,
                confidence=confidence,
                confidence_reason=confidence_reason,
            )
        )
    return events


def is_uncertain(event: Event) -> bool:
    if event.company == "Unknown" or event.job_title == "Unknown":
        return True
    if event.confidence < 0.65:
        return True
    # If subject itself was used as title, it's noisier
    if "used full subject as title" in event.confidence_reason.lower():
        return True
    return False


def normalize_key(company: str, title: str) -> str:
    c = re.sub(r"[^a-z0-9]+", " ", company.lower()).strip()
    t = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return f"{c}::{t}"


def consolidate(events: list[Event]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    events_sorted = sorted(events, key=lambda e: e.date)
    grouped: dict[str, list[Event]] = {}
    uncertain_keys: set[str] = set()

    for ev in events_sorted:
        if is_uncertain(ev):
            uncertain_keys.add(f"{ev.message_id}")
            continue
        key = normalize_key(ev.company, ev.job_title)
        grouped.setdefault(key, []).append(ev)

    status_rows: list[dict[str, Any]] = []
    status_by_key: dict[str, str] = {}

    for key, evs in grouped.items():
        evs = sorted(evs, key=lambda e: e.date)
        first_date = evs[0].date
        company = evs[-1].company
        title = evs[-1].job_title
        latest_non_reject = max((e for e in evs if e.event_type != "Rejected"), key=lambda e: e.date, default=None)
        latest_reject = max((e for e in evs if e.event_type == "Rejected"), key=lambda e: e.date, default=None)

        if latest_reject and (not latest_non_reject or latest_reject.date > latest_non_reject.date):
            final_status = "Rejected"
        elif any(e.event_type == "In Progress" for e in evs):
            final_status = "In Progress"
        else:
            final_status = "Submitted"
        status_by_key[key] = final_status

        status_rows.append(
            {
                "company": company,
                "job_title": title,
                "first_seen_date": first_date,
                "latest_status_date": evs[-1].date,
                "status": final_status,
                "accounts_seen_in": "; ".join(sorted({e.account for e in evs})),
                "latest_subject": evs[-1].subject,
            }
        )

    status_rows.sort(key=lambda x: x["latest_status_date"], reverse=True)
    combined_log_rows: list[dict[str, Any]] = []
    for ev in events_sorted:
        uncertain = ev.message_id in uncertain_keys
        row = asdict(ev)
        if uncertain:
            row["application_key"] = ""
            row["final_status_for_application"] = "Needs Review"
            row["needs_review"] = "Yes"
        else:
            key = normalize_key(ev.company, ev.job_title)
            row["application_key"] = key
            row["final_status_for_application"] = status_by_key.get(key, "")
            row["needs_review"] = "No"
        combined_log_rows.append(row)
    return status_rows, combined_log_rows


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("")
        return
    fields = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def read_output_rows(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or (OUTPUT_DIR / "internship_log.csv")
    if not target.exists() or target.stat().st_size == 0:
        return []
    with target.open("r", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run_pipeline(settings: dict[str, Any], accounts: list[str] | None = None) -> PipelineRunResult:
    normalized_settings = save_settings(settings)
    scan_accounts = accounts or get_accounts()
    if not scan_accounts:
        raise ValueError("No accounts configured for scan.")

    query = build_query(
        normalized_settings["start_date"],
        normalized_settings["include_promotions_updates"],
    )

    all_events: list[Event] = []
    for account in scan_accounts:
        service = gmail_service_for_account(account)
        all_events.extend(
            fetch_events_for_account(
                service=service,
                account=account,
                query=query,
                include_spam=normalized_settings["include_spam"],
            )
        )

    status_rows, combined_log_rows = consolidate(all_events)
    output_path = OUTPUT_DIR / "internship_log.csv"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(output_path, combined_log_rows)
    return PipelineRunResult(
        status_rows=status_rows,
        combined_log_rows=combined_log_rows,
        output_path=output_path,
    )


def main() -> None:
    args = parse_args()
    settings = get_settings(args)
    accounts = get_accounts()
    result = run_pipeline(settings=settings, accounts=accounts)
    print(f"Done. {result.tracked_applications} tracked applications detected.")
    print(f"Wrote one combined file: output/internship_log.csv")
    print(f"Total email events logged: {result.total_events}")
    print(f"Needs review rows: {result.needs_review_count}")


if __name__ == "__main__":
    main()

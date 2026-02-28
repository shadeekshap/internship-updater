export type SettingsPayload = {
  accounts: string[];
  start_date: string;
  include_spam: boolean;
  include_promotions_updates: boolean;
};

export type SchedulePayload = {
  enabled: boolean;
  hour: number;
  minute: number;
};

const API_BASE = "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json"
    },
    ...init
  });

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${response.status})`);
  }

  return response.json() as Promise<T>;
}

export function getSettings() {
  return request<{
    accounts: string[];
    settings: {
      start_date: string;
      include_spam: boolean;
      include_promotions_updates: boolean;
    };
    schedule: {
      enabled: boolean;
      hour: number;
      minute: number;
    };
  }>("/api/settings");
}

export function saveSettings(payload: SettingsPayload) {
  return request<{ ok: boolean }>("/api/settings", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function runScan() {
  return request<{
    tracked_applications: number;
    total_events: number;
    needs_review_count: number;
    output_path: string;
    rows: Record<string, string>[];
  }>("/api/run", {
    method: "POST",
    body: JSON.stringify({})
  });
}

export function getResults() {
  return request<{
    rows: Record<string, string>[];
    total_events: number;
    needs_review_count: number;
  }>("/api/results?limit=1000");
}

export function updateSchedule(payload: SchedulePayload) {
  return request<{
    ok: boolean;
    schedule: {
      enabled: boolean;
      hour: number;
      minute: number;
    };
  }>("/api/schedule", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function downloadUrl() {
  return `${API_BASE}/api/download`;
}

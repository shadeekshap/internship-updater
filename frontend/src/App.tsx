import { useState } from "react";
import { runScan } from "./api";
const SHEET_URL =
  "https://docs.google.com/spreadsheets/d/1uSb55MRNz-YMP1MvWVw6I37dVedDuWE1gaYsrhG_fcU/edit?usp=sharing";

export default function App() {
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function onRunScan() {
    setError("");
    setMessage("");
    setLoading(true);
    try {
      const result = await runScan();
      setMessage(
        `Scan complete. Updated one CSV (events: ${result.total_events}, tracked applications: ${result.tracked_applications}).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run scan.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="app-shell">
      <h1>Internship Updater</h1>
      <p className="subtitle">
        Personal mode is active with fixed emails, start date (2025-06-26), and filters. One CSV is reused
        and updated on every scan.
      </p>

      <section className="card">
        <h2>Actions</h2>
        <div className="button-row">
          <button type="button" onClick={onRunScan} disabled={loading}>
            {loading ? "Scanning..." : "Scan"}
          </button>
          <button
            type="button"
            className="button-link"
            onClick={() => window.open(SHEET_URL, "_blank", "noopener,noreferrer")}
          >
            Open Connected Google Sheet
          </button>
        </div>
        {message ? <p className="success">{message}</p> : null}
        {error ? <p className="error">{error}</p> : null}
      </section>
    </main>
  );
}

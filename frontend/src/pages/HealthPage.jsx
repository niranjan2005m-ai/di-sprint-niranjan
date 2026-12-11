import { useCallback, useEffect, useState } from "react";
import StatusCard from "../components/StatusCard";
import { API_BASE_URL, fetchHealthStatus } from "../services/api";

export default function HealthPage() {
  const [loading, setLoading] = useState(true);
  const [backendState, setBackendState] = useState("checking");
  const [databaseState, setDatabaseState] = useState("checking");
  const [errorMessage, setErrorMessage] = useState(null);
  const [lastChecked, setLastChecked] = useState(null);

  const checkHealth = useCallback(async () => {
    setLoading(true);
    setBackendState("checking");
    setDatabaseState("checking");
    setErrorMessage(null);

    try {
      const result = await fetchHealthStatus();
      setBackendState(result.backend === "connected" ? "connected" : "unavailable");
      setDatabaseState(result.database === "connected" ? "connected" : "unavailable");
      if (result.detail) {
        setErrorMessage(result.detail);
      }
    } catch (err) {
      setBackendState("unavailable");
      setDatabaseState("unavailable");
      setErrorMessage(err.message || "Unable to reach backend API.");
    } finally {
      setLastChecked(new Date().toLocaleTimeString());
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    checkHealth();
  }, [checkHealth]);

  return (
    <main className="mx-auto max-w-2xl px-4 py-12">
      <div className="mb-8">
        <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
          Gokula Fresh Dairy · Vijayanagar, Mysuru
        </p>
        <h1 className="mt-1 text-3xl font-bold tracking-tight text-slate-900">
          Gokula MilkFlow
        </h1>
        <p className="mt-2 text-sm text-slate-600">
          Phase 1 Foundation — Live Frontend, Backend, and PostgreSQL connectivity check.
        </p>
      </div>

      <div className="space-y-4">
        <StatusCard
          title="Frontend Application"
          subtitle="React + Vite + Tailwind CSS client"
          state="ready"
          detail={`API target: ${API_BASE_URL}/health`}
        />

        <StatusCard
          title="Backend API"
          subtitle="FastAPI service status"
          state={backendState}
        />

        <StatusCard
          title="Database Connection"
          subtitle="PostgreSQL connectivity via SELECT 1"
          state={databaseState}
          detail={errorMessage}
        />
      </div>

      <div className="mt-6 flex items-center justify-between">
        <button
          type="button"
          onClick={checkHealth}
          disabled={loading}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? "Checking..." : "Re-check Health"}
        </button>

        {lastChecked ? (
          <span className="text-xs text-slate-500">Last checked: {lastChecked}</span>
        ) : null}
      </div>
    </main>
  );
}

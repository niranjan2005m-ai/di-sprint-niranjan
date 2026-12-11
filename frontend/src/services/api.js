const rawBaseUrl = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, "");

/**
 * Fetch real backend and database health status from FastAPI GET /health.
 * Never returns fake success data if the server or database is unreachable.
 */
export async function fetchHealthStatus() {
  const response = await fetch(`${API_BASE_URL}/health`, {
    method: "GET",
    headers: { Accept: "application/json" },
  });

  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error(`Invalid response from health endpoint (HTTP ${response.status}).`);
  }

  return {
    httpStatus: response.status,
    ok: response.ok,
    status: data.status || "unknown",
    backend: data.backend || (response.ok ? "connected" : "unknown"),
    database: data.database || "unavailable",
    detail: data.detail || null,
  };
}

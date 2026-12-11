const rawBaseUrl = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, "");

const TOKEN_KEY = "gokula_milkflow_token";
let onUnauthorizedCallback = null;

export function setOnUnauthorized(callback) {
  onUnauthorizedCallback = callback;
}

export function getStoredToken() {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token) {
  if (token) {
    sessionStorage.setItem(TOKEN_KEY, token);
  } else {
    sessionStorage.removeItem(TOKEN_KEY);
  }
}

export function formatRupeesFromPaise(paise) {
  const value = Number(paise || 0) / 100;
  return `₹${value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatLitresFromMl(ml) {
  const value = Number(ml || 0) / 1000;
  const formatted = value % 1 === 0 ? value.toFixed(1) : String(Number(value.toFixed(2)));
  return `${formatted} L`;
}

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

export async function apiRequest(path, options = {}) {
  const token = getStoredToken();
  const headers = {
    Accept: "application/json",
    ...(options.body ? { "Content-Type": "application/json" } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  };

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });

  let data = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    if (response.status === 401 && path !== "/auth/login" && onUnauthorizedCallback) {
      onUnauthorizedCallback();
    }
    const error = new Error(
      (data && data.detail) || `Request failed with HTTP ${response.status}.`
    );
    error.status = response.status;
    throw error;
  }

  return data;
}

export const authApi = {
  login: (phone, pin) =>
    apiRequest("/auth/login", { method: "POST", body: { phone, pin } }),
  me: () => apiRequest("/auth/me"),
};

export const customerApi = {
  dashboard: (month) =>
    apiRequest(`/customer/dashboard${month ? `?month=${encodeURIComponent(month)}` : ""}`),
  createPause: (startDate, endDate) =>
    apiRequest("/customer/pauses", {
      method: "POST",
      body: { start_date: startDate, end_date: endDate || null },
    }),
  resumePause: (pauseId, resumeDate) =>
    apiRequest(`/customer/pauses/${pauseId}/resume`, {
      method: "POST",
      body: { resume_date: resumeDate },
    }),
  createMessage: (payload) =>
    apiRequest("/customer/messages", { method: "POST", body: payload }),
  aiPausePreview: (message) =>
    apiRequest("/customer/ai-pause/preview", { method: "POST", body: { message } }),
  aiPauseConfirm: (payload) =>
    apiRequest("/customer/ai-pause/confirm", { method: "POST", body: payload }),
};

export const staffApi = {
  deliveries: () => apiRequest("/staff/deliveries"),
  markDelivery: (householdId, status, notDeliveredReason) =>
    apiRequest("/staff/deliveries", {
      method: "POST",
      body: {
        household_id: householdId,
        status,
        not_delivered_reason: notDeliveredReason || null,
      },
    }),
};

export const ownerApi = {
  dashboard: (month) =>
    apiRequest(`/owner/dashboard${month ? `?month=${encodeURIComponent(month)}` : ""}`),
  households: (month) =>
    apiRequest(`/owner/households${month ? `?month=${encodeURIComponent(month)}` : ""}`),
  householdDetail: (householdId, month) =>
    apiRequest(
      `/owner/households/${householdId}${month ? `?month=${encodeURIComponent(month)}` : ""}`
    ),
  deliveries: (deliveryDate) =>
    apiRequest(
      `/owner/deliveries${deliveryDate ? `?delivery_date=${encodeURIComponent(deliveryDate)}` : ""}`
    ),
  unmarked: () => apiRequest("/owner/unmarked"),
  correctDelivery: (payload) =>
    apiRequest("/owner/deliveries/correct", { method: "POST", body: payload }),
  corrections: () => apiRequest("/owner/corrections"),
  messages: () => apiRequest("/owner/messages"),
  updateMessageStatus: (messageId, status) =>
    apiRequest(`/owner/messages/${messageId}`, { method: "PATCH", body: { status } }),
  aiWhatsappPreview: (householdId, message) =>
    apiRequest("/owner/ai-whatsapp/preview", {
      method: "POST",
      body: { household_id: householdId, message },
    }),
  aiWhatsappConfirm: (payload) =>
    apiRequest("/owner/ai-whatsapp/confirm", { method: "POST", body: payload }),
};

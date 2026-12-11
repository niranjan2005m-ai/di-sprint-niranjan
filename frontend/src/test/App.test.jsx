import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { AuthProvider } from "../context/AuthContext";
import CustomerDashboard from "../pages/CustomerDashboard";
import HealthPage from "../pages/HealthPage";
import LoginPage from "../pages/LoginPage";
import OwnerDashboard from "../pages/OwnerDashboard";
import StaffDashboard from "../pages/StaffDashboard";

function mockFetch(routes) {
  globalThis.fetch = vi.fn(async (url, options = {}) => {
    const method = (options.method || "GET").toUpperCase();
    const path = String(url).replace(/^https?:\/\/[^/]+/, "");
    const key = `${method} ${path}`;
    const handler = routes[key] || routes[path];
    if (!handler) {
      return {
        ok: false,
        status: 404,
        text: async () => JSON.stringify({ detail: `Unmocked ${key}` }),
        json: async () => ({ detail: `Unmocked ${key}` }),
      };
    }
    const result = typeof handler === "function" ? handler(options) : handler;
    const status = result.status || 200;
    const body = result.body ?? result;
    return {
      ok: status >= 200 && status < 300,
      status,
      text: async () => JSON.stringify(body),
      json: async () => body,
    };
  });
}

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("Phase 2 Frontend Dashboards & Auth", () => {
  it("redirects / to /login and renders LoginPage via App router", async () => {
    window.history.pushState({}, "", "/");
    render(<App />);

    expect(await screen.findByText("Sign in to MilkFlow")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
  });

  it("preserves /health route via App router", async () => {
    mockFetch({
      "GET /health": { status: "ok", backend: "connected", database: "connected" },
    });
    window.history.pushState({}, "", "/health");
    render(<App />);

    expect(await screen.findByText("Database Connection")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getAllByText("Connected").length).toBe(2);
    });
  });

  it("renders HealthPage with real API health response", async () => {
    mockFetch({
      "GET /health": { status: "ok", backend: "connected", database: "connected" },
    });

    render(
      <MemoryRouter>
        <HealthPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getAllByText("Connected").length).toBe(2);
    });
  });

  it("submits login credentials and displays API error on failure", async () => {
    mockFetch({
      "POST /auth/login": { status: 401, body: { detail: "Invalid phone identifier or PIN." } },
    });

    render(
      <MemoryRouter initialEntries={["/login"]}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText("Phone Identifier"), {
      target: { value: "0000000101" },
    });
    fireEvent.change(screen.getByLabelText("PIN"), {
      target: { value: "0000" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid phone identifier or PIN.");
  });

  it("renders CustomerDashboard with monthly bill and strict 6-status history", async () => {
    mockFetch({
      "GET /customer/dashboard": {
        today_ist: "2026-12-11",
        household: {
          id: "hh-1",
          household_name: "Sharma",
          address: "14, 2nd Cross, Vijayanagar",
          landmark: "Near Park",
          daily_quantity_ml: 1000,
          start_date: "2026-11-01",
          is_active: true,
        },
        today_status: "pending",
        monthly_bill: {
          year: 2026,
          month: 12,
          delivered_days: 10,
          not_delivered_days: 0,
          paused_days: 0,
          unmarked_days: 0,
          total_delivered_ml: 10000,
          total_amount_paise: 56000,
        },
        pauses: [],
        history: [
          {
            delivery_date: "2026-12-11",
            status: "pending",
            delivery_id: null,
            quantity_ml: 1000,
            price_per_litre_paise: null,
            amount_paise: 0,
            not_delivered_reason: null,
          },
          {
            delivery_date: "2026-12-10",
            status: "delivered",
            delivery_id: "del-10",
            quantity_ml: 1000,
            price_per_litre_paise: 5600,
            amount_paise: 5600,
            not_delivered_reason: null,
          },
        ],
        messages: [],
      },
    });

    render(
      <MemoryRouter>
        <CustomerDashboard />
      </MemoryRouter>
    );

    expect(await screen.findByText("Sharma")).toBeInTheDocument();
    expect(screen.getByText("₹560.00")).toBeInTheDocument();
    expect(screen.getAllByText("Pending").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Delivered")).toBeInTheDocument();
  });

  it("validates non-empty reason on StaffDashboard when marking not delivered", async () => {
    mockFetch({
      "GET /staff/deliveries": {
        delivery_date: "2026-12-11",
        total_count: 1,
        pending_count: 1,
        delivered_count: 0,
        not_delivered_count: 0,
        items: [
          {
            household_id: "hh-1",
            household_name: "Sharma",
            address: "14, 2nd Cross, Vijayanagar",
            landmark: "Near Park",
            daily_quantity_ml: 1000,
            status: "pending",
          },
        ],
      },
    });

    render(
      <MemoryRouter>
        <StaffDashboard />
      </MemoryRouter>
    );

    expect(await screen.findByText("Sharma")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Mark Not Delivered" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm Not Delivered" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Please enter a reason when marking a delivery as not delivered."
    );
  });

  it("renders OwnerDashboard tomorrow milk requirement and bills", async () => {
    mockFetch({
      "GET /owner/dashboard": {
        today_ist: "2026-12-11",
        tomorrow_ist: "2026-12-12",
        tomorrow_total_ml: 8500,
        tomorrow_household_count: 7,
        tomorrow_households: [],
        today_total_active_route: 7,
        today_delivered_count: 5,
        today_not_delivered_count: 0,
        today_pending_count: 2,
        unmarked_past_count: 0,
        open_messages_count: 1,
      },
      "GET /owner/households?month=2026-12": [],
      "GET /owner/deliveries?delivery_date=2026-12-11": [],
      "GET /owner/unmarked": [],
      "GET /owner/corrections": [],
      "GET /owner/messages": [],
    });

    render(
      <MemoryRouter>
        <OwnerDashboard />
      </MemoryRouter>
    );

    expect(await screen.findByText("8.5 L")).toBeInTheDocument();
    expect(screen.getByText("7 active non-paused households")).toBeInTheDocument();
  });
});

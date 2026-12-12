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
  sessionStorage.clear();
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("Phase 3 Frontend Dashboards & Auth", () => {
  it("redirects / to /login and renders LoginPage with 3 demo buttons", async () => {
    window.history.pushState({}, "", "/");
    render(<App />);

    expect(await screen.findByText("Sign in to MilkFlow")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
    expect(screen.getByText("Household customer (Sharma)")).toBeInTheDocument();
    expect(screen.getByText("Delivery staff")).toBeInTheDocument();
    expect(screen.getByText("Owner")).toBeInTheDocument();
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

    fireEvent.change(screen.getByLabelText("Phone Number"), {
      target: { value: "0000000101" },
    });
    fireEvent.change(screen.getByLabelText("PIN"), {
      target: { value: "0000" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Login" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid phone identifier or PIN.");
  });

  it("renders CustomerDashboard calendar, tomorrow status, and 'I didn't get milk' action", async () => {
    const postMsg = vi.fn(() => ({
      status: 201,
      body: {
        id: "m-1",
        household_id: "hh-1",
        household_name: "Sharma",
        delivery_id: "del-10",
        delivery_date: "2026-12-10",
        message: "I didn't get milk on this date.",
        message_type: "missed_delivery",
        status: "open",
        created_at: "2026-12-11T08:00:00Z",
      },
    }));

    mockFetch({
      "GET /customer/dashboard": {
        today_ist: "2026-12-11",
        tomorrow_ist: "2026-12-12",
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
        tomorrow_status: null,
        tomorrow_is_scheduled: true,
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
        calendar_days: [
          {
            delivery_date: "2026-12-10",
            status: "delivered",
            is_scheduled: false,
            delivery_id: "del-10",
            quantity_ml: 1000,
            price_per_litre_paise: 5600,
            amount_paise: 5600,
            not_delivered_reason: null,
          },
          {
            delivery_date: "2026-12-11",
            status: "pending",
            is_scheduled: false,
            delivery_id: null,
            quantity_ml: 1000,
            price_per_litre_paise: null,
            amount_paise: 0,
            not_delivered_reason: null,
          },
          {
            delivery_date: "2026-12-12",
            status: null,
            is_scheduled: true,
            delivery_id: null,
            quantity_ml: 1000,
            price_per_litre_paise: null,
            amount_paise: 0,
            not_delivered_reason: null,
          },
        ],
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
      "POST /customer/messages": postMsg,
    });

    render(
      <MemoryRouter>
        <CustomerDashboard />
      </MemoryRouter>
    );

    expect(await screen.findByText("Sharma")).toBeInTheDocument();
    expect(screen.getByText("₹560.00")).toBeInTheDocument();
    expect(screen.getByText("Scheduled for delivery")).toBeInTheDocument();

    // Select delivered date Dec 10 and trigger "I didn't get milk"
    fireEvent.click(screen.getByRole("button", { name: "Select 2026-12-10" }));
    fireEvent.click(screen.getByRole("button", { name: "I didn't get milk" }));
    fireEvent.click(screen.getByRole("button", { name: "Submit Complaint" }));

    await waitFor(() => {
      expect(postMsg).toHaveBeenCalledTimes(1);
    });
  });

  it("previews and confirms AI pause on CustomerDashboard without auto-saving", async () => {
    const aiPreviewMock = vi.fn(() => ({
      intent: "pause",
      pause_start_date: "2026-12-15",
      pause_end_date: "2026-12-18",
      is_indefinite_pause: false,
      resume_date: null,
      needs_clarification: false,
      clarification_question: null,
      can_confirm: true,
      validation_error: null,
      target_pause_summary: null,
    }));
    const aiConfirmMock = vi.fn(() => ({
      status: 201,
      body: {
        intent: "pause",
        pause: {
          id: "p-1",
          household_id: "hh-1",
          start_date: "2026-12-15",
          end_date: "2026-12-18",
          created_at: "2026-12-11T08:00:00Z",
          cancelled_at: null,
          is_active: true,
        },
        message_id: "m-99",
      },
    }));

    mockFetch({
      "GET /customer/dashboard": {
        today_ist: "2026-12-11",
        tomorrow_ist: "2026-12-12",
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
        tomorrow_status: null,
        tomorrow_is_scheduled: true,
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
        calendar_days: [],
        history: [],
        messages: [],
      },
      "GET /customer/dashboard?month=2026-12": {
        today_ist: "2026-12-11",
        tomorrow_ist: "2026-12-12",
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
        tomorrow_status: null,
        tomorrow_is_scheduled: true,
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
        calendar_days: [],
        history: [],
        messages: [],
      },
      "POST /customer/ai-pause/preview": aiPreviewMock,
      "POST /customer/ai-pause/confirm": aiConfirmMock,
    });

    render(
      <MemoryRouter>
        <CustomerDashboard />
      </MemoryRouter>
    );

    expect(await screen.findByText("AI Pause Assistant (Gemini)")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("AI pause request"), {
      target: { value: "I am travelling from December 15 to December 18." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview Dates" }));

    expect(await screen.findByText("Ready to Confirm")).toBeInTheDocument();
    expect(aiConfirmMock).not.toHaveBeenCalled();

    aiPreviewMock.mockReturnValueOnce({
      intent: "unclear", needs_clarification: true, can_confirm: false,
      clarification_question: "Please confirm both the start and end dates of your pause.",
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview Dates" }));
    expect(await screen.findByText("Please confirm both the start and end dates of your pause.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm & Save" })).not.toBeInTheDocument();
    expect(aiConfirmMock).not.toHaveBeenCalled();

    aiPreviewMock.mockReturnValueOnce({status: 503, body: {
      detail: "AI assistant is temporarily unavailable. Please retry or use the manual pause form.",
    }});
    fireEvent.click(screen.getByRole("button", { name: "Preview Dates" }));
    expect(await screen.findByText(/Please retry or use the manual pause form/)).toBeInTheDocument();
    expect(aiConfirmMock).not.toHaveBeenCalled();

    aiPreviewMock.mockReturnValueOnce({
      intent: "pause", pause_start_date: "2026-12-12", pause_end_date: "2026-12-12",
      needs_clarification: false, can_confirm: false,
      evaluated_at_ist: "2026-12-11T21:01:00+05:30",
      cutoff_at_ist: "2026-12-11T21:00:00+05:30",
      validation_error: "Cutoff passed for 2026-12-12. Deadline: 2026-12-11 21:00:00 IST.",
    });
    fireEvent.change(screen.getByLabelText("AI pause request"), {
      target: { value: "Please stop milk delivery tomorrow." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview Dates" }));
    expect(await screen.findByText(/Cutoff passed for 2026-12-12/)).toBeInTheDocument();
    expect(screen.getByText(/Checked at 2026-12-11 21:01:00 IST; cutoff 2026-12-11 21:00:00 IST/)).toBeInTheDocument();
    expect(screen.getAllByText("2026-12-12")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Confirm & Save" })).not.toBeInTheDocument();
    expect(aiConfirmMock).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("AI pause request"), {
      target: { value: "I am travelling from December 15 to December 18." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview Dates" }));
    expect(await screen.findByText("Ready to Confirm")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Confirm & Save" }));
    await waitFor(() => {
      expect(aiConfirmMock).toHaveBeenCalledTimes(1);
    });
  });

  it("renders StaffDashboard paused households and validates not-delivered reason", async () => {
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
        paused_households: [
          {
            household_id: "hh-4",
            household_name: "Khan",
            address: "42, 8th Main, Vijayanagar",
            landmark: "Near Double Road",
            daily_quantity_ml: 1000,
            pause_start_date: "2026-12-10",
            pause_end_date: "2026-12-12",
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
    expect(screen.getByText("Paused Households Excluded Today (1)")).toBeInTheDocument();
    expect(screen.getByText("Khan")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Not Delivered" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm Not Delivered" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Please enter a reason when marking a delivery as not delivered."
    );
  });

  it("renders OwnerDashboard totals, individual household view, and inbox actions", async () => {
    mockFetch({
      "GET /owner/dashboard": {
        today_ist: "2026-12-11",
        tomorrow_ist: "2026-12-12",
        active_household_count: 8,
        total_monthly_bill_paise: 1534400,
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
      "GET /owner/dashboard?month=2026-12": {
        today_ist: "2026-12-11",
        tomorrow_ist: "2026-12-12",
        active_household_count: 8,
        total_monthly_bill_paise: 1534400,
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
      "GET /owner/households?month=2026-12": [
        {
          household: {
            id: "hh-1",
            household_name: "Sharma",
            address: "14, 2nd Cross",
            landmark: "Park",
            daily_quantity_ml: 1000,
            start_date: "2026-11-01",
            is_active: true,
          },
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
        },
      ],
      "GET /owner/households/hh-1?month=2026-12": {
        today_ist: "2026-12-11",
        household: {
          id: "hh-1",
          household_name: "Sharma",
          address: "14, 2nd Cross",
          landmark: "Park",
          daily_quantity_ml: 1000,
          start_date: "2026-11-01",
          is_active: true,
        },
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
        history: [],
      },
      "GET /owner/deliveries?delivery_date=2026-12-11": [],
      "GET /owner/unmarked": [],
      "GET /owner/corrections": [],
      "GET /owner/messages": [
        {
          id: "m-1",
          household_id: "hh-1",
          household_name: "Sharma",
          delivery_id: null,
          delivery_date: "2026-12-10",
          message: "Missed milk",
          message_type: "missed_delivery",
          status: "open",
          created_at: "2026-12-11T08:00:00Z",
        },
      ],
    });

    render(
      <MemoryRouter>
        <OwnerDashboard />
      </MemoryRouter>
    );

    expect(await screen.findByText("8.5 L")).toBeInTheDocument();
    expect(screen.getByText("₹15,344.00")).toBeInTheDocument();

    // Open individual household view
    fireEvent.click(screen.getByRole("button", { name: "View Details" }));
    expect(
      await screen.findByRole("heading", { name: "Individual Household View" })
    ).toBeInTheDocument();
    expect(await screen.findByText("14, 2nd Cross")).toBeInTheDocument();

    // Open inbox and verify Open / Under Review / Resolved buttons
    fireEvent.click(screen.getByRole("button", { name: "Inbox (1)" }));
    expect(await screen.findByText("Missed milk")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Under Review" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Resolved" })).toBeInTheDocument();
  });
});

import { useCallback, useEffect, useState } from "react";
import AlertBanner from "../components/AlertBanner";
import ConfirmDialog from "../components/ConfirmDialog";
import DeliveryCalendar from "../components/DeliveryCalendar";
import StatusBadge from "../components/StatusBadge";
import SummaryStatCard from "../components/SummaryStatCard";
import {
  customerApi,
  formatLitresFromMl,
  formatRupeesFromPaise,
} from "../services/api";

const MESSAGE_STATUS_STYLES = {
  open: "bg-amber-100 text-amber-800",
  under_review: "bg-sky-100 text-sky-800",
  resolved: "bg-emerald-100 text-emerald-800",
};

export default function CustomerDashboard() {
  const [selectedMonth, setSelectedMonth] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Selected calendar date & complaint drawer state
  const [selectedDate, setSelectedDate] = useState("");
  const [complaintOpen, setComplaintOpen] = useState(false);
  const [complaintText, setComplaintText] = useState("");

  // Pause & resume state
  const [pauseStart, setPauseStart] = useState("");
  const [pauseEnd, setPauseEnd] = useState("");
  const [resumeDateMap, setResumeDateMap] = useState({});
  const [confirmState, setConfirmState] = useState(null);
  const [actionBusy, setActionBusy] = useState(false);

  // General message state
  const [messageType, setMessageType] = useState("missed_delivery");
  const [reportDate, setReportDate] = useState("");
  const [reportDeliveryId, setReportDeliveryId] = useState("");
  const [messageText, setMessageText] = useState("");

  // AI Pause Assistant state
  const [aiInput, setAiInput] = useState("");
  const [aiLoading, setAiLoading] = useState(false);
  const [aiPreview, setAiPreview] = useState(null);
  const [aiError, setAiError] = useState("");

  const loadDashboard = useCallback(async (monthParam) => {
    setLoading(true);
    setError("");
    try {
      const res = await customerApi.dashboard(monthParam);
      setData(res);
      if (!monthParam) {
        const ym = `${res.monthly_bill.year}-${String(res.monthly_bill.month).padStart(2, "0")}`;
        setSelectedMonth(ym);
      }
      setSelectedDate((prev) => {
        if (prev && res.calendar_days.some((d) => d.delivery_date === prev)) {
          return prev;
        }
        const todayMatch = res.calendar_days.find((d) => d.delivery_date === res.today_ist);
        return todayMatch ? todayMatch.delivery_date : res.calendar_days[0]?.delivery_date || "";
      });
      setReportDate((prev) => prev || res.today_ist);
    } catch (err) {
      setError(err.message || "Failed to load customer dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard(selectedMonth || undefined);
  }, [selectedMonth, loadDashboard]);

  function requestPauseConfirmation(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    if (!pauseStart) {
      setError("Please select a pause start date.");
      return;
    }
    if (pauseEnd && pauseEnd < pauseStart) {
      setError("Pause end date cannot be earlier than start date.");
      return;
    }
    const rangeLabel = pauseEnd ? `${pauseStart} to ${pauseEnd}` : `starting ${pauseStart} until resumed`;
    setConfirmState({
      title: "Confirm Pause Schedule",
      message: `Pause milk delivery ${rangeLabel}? Changes must be submitted by 9:00 PM IST on the previous day.`,
      confirmLabel: "Confirm Pause",
      variant: "primary",
      action: async () => {
        await customerApi.createPause(pauseStart, pauseEnd || null);
        setPauseStart("");
        setPauseEnd("");
        setNotice("Pause period scheduled.");
        await loadDashboard(selectedMonth);
      },
    });
  }

  function requestResumeConfirmation(pause) {
    setError("");
    setNotice("");
    const resumeDate = resumeDateMap[pause.id];
    if (!resumeDate) {
      setError("Please select a resume date before confirming.");
      return;
    }
    setConfirmState({
      title: "Confirm Resume Delivery",
      message: `Resume milk delivery on ${resumeDate} for pause starting ${pause.start_date}?`,
      confirmLabel: "Confirm Resume",
      variant: "primary",
      action: async () => {
        await customerApi.resumePause(pause.id, resumeDate);
        setNotice("Delivery schedule updated.");
        await loadDashboard(selectedMonth);
      },
    });
  }

  async function runConfirmedAction() {
    if (!confirmState) return;
    setActionBusy(true);
    setError("");
    try {
      await confirmState.action();
      setConfirmState(null);
    } catch (err) {
      setError(err.message || "Action failed.");
      setConfirmState(null);
    } finally {
      setActionBusy(false);
    }
  }

  async function handleCalendarComplaintSubmit(event) {
    event.preventDefault();
    if (!selectedDay || !complaintText.trim()) {
      setError("Please describe what happened with the delivery.");
      return;
    }
    setActionBusy(true);
    setError("");
    setNotice("");
    try {
      await customerApi.createMessage({
        message_type: "missed_delivery",
        delivery_date: selectedDay.delivery_date,
        delivery_id: selectedDay.delivery_id || null,
        message: complaintText.trim(),
      });
      setComplaintText("");
      setComplaintOpen(false);
      setNotice(`Complaint submitted for ${selectedDay.delivery_date}.`);
      await loadDashboard(selectedMonth);
    } catch (err) {
      setError(err.message || "Could not submit complaint.");
    } finally {
      setActionBusy(false);
    }
  }

  async function handleSendMessage(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    if (!messageText.trim()) {
      setError("Please enter a message.");
      return;
    }
    if (messageType === "missed_delivery" && !reportDate) {
      setError("Please select a delivery date for your missed-delivery report.");
      return;
    }
    try {
      await customerApi.createMessage({
        message_type: messageType,
        delivery_date: reportDate || null,
        delivery_id: reportDeliveryId || null,
        message: messageText.trim(),
      });
      setMessageText("");
      setReportDeliveryId("");
      setNotice("Message sent to Gokula Fresh Dairy.");
      await loadDashboard(selectedMonth);
    } catch (err) {
      setError(err.message || "Could not send message.");
    }
  }

  async function handleAiPreview(event) {
    event.preventDefault();
    setAiError("");
    setAiPreview(null);
    setNotice("");
    if (!aiInput.trim()) {
      setAiError("Please describe when you want to pause or resume delivery.");
      return;
    }
    setAiLoading(true);
    try {
      const preview = await customerApi.aiPausePreview(aiInput.trim());
      setAiPreview(preview);
    } catch (err) {
      setAiError(
        err.message ||
          "AI Pause Assistant is unavailable right now. Please use the manual pause form below."
      );
    } finally {
      setAiLoading(false);
    }
  }

  async function handleAiConfirm() {
    if (!aiPreview || !aiPreview.can_confirm) return;
    setActionBusy(true);
    setAiError("");
    setNotice("");
    try {
      await customerApi.aiPauseConfirm({
        original_message: aiInput.trim(),
        intent: aiPreview.intent,
        pause_start_date: aiPreview.pause_start_date,
        pause_end_date: aiPreview.pause_end_date,
        is_indefinite_pause: aiPreview.is_indefinite_pause,
        resume_date: aiPreview.resume_date,
      });
      setAiInput("");
      setAiPreview(null);
      setNotice("Confirmed and saved delivery schedule update.");
      await loadDashboard(selectedMonth);
    } catch (err) {
      setAiError(err.message || "Could not confirm AI request.");
    } finally {
      setActionBusy(false);
    }
  }

  async function handleSendUnclearToOwner() {
    if (!aiInput.trim()) return;
    setActionBusy(true);
    setAiError("");
    try {
      await customerApi.createMessage({
        message_type: "pause_request",
        delivery_date: null,
        delivery_id: null,
        message: aiInput.trim(),
      });
      setAiInput("");
      setAiPreview(null);
      setNotice("Your pause request was sent to the owner for review.");
      await loadDashboard(selectedMonth);
    } catch (err) {
      setAiError(err.message || "Could not send request to owner.");
    } finally {
      setActionBusy(false);
    }
  }

  if (loading && !data) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-8 text-sm text-slate-600">
        Loading customer dashboard...
      </main>
    );
  }

  const selectedDay =
    data?.calendar_days?.find((d) => d.delivery_date === selectedDate) || null;

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 py-6 sm:py-8">
      <ConfirmDialog
        open={Boolean(confirmState)}
        title={confirmState?.title || ""}
        message={confirmState?.message || ""}
        confirmLabel={confirmState?.confirmLabel || "Confirm"}
        variant={confirmState?.variant || "primary"}
        busy={actionBusy}
        onConfirm={runConfirmedAction}
        onCancel={() => setConfirmState(null)}
      />

      <AlertBanner type="error" message={error} onDismiss={() => setError("")} />
      <AlertBanner type="success" message={notice} onDismiss={() => setNotice("")} />

      {data ? (
        <>
          {/* Summary cards */}
          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <SummaryStatCard
              label="Household"
              value={data.household.household_name}
              subtext={`${data.household.address}${data.household.landmark ? ` (${data.household.landmark})` : ""}`}
            />

            <SummaryStatCard
              label="Daily Milk Quantity"
              value={formatLitresFromMl(data.household.daily_quantity_ml)}
              subtext={`Subscribed since ${data.household.start_date}`}
            />

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                Tomorrow ({data.tomorrow_ist})
              </p>
              <div className="mt-2">
                {data.tomorrow_status ? (
                  <StatusBadge status={data.tomorrow_status} />
                ) : data.tomorrow_is_scheduled ? (
                  <span className="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-800">
                    Scheduled for delivery
                  </span>
                ) : (
                  <span className="text-sm text-slate-500">Subscription inactive</span>
                )}
              </div>
              <p className="mt-2 text-xs text-slate-500">
                Today ({data.today_ist}):{" "}
                {data.today_status ? <StatusBadge status={data.today_status} /> : "Inactive"}
              </p>
            </div>

            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <p className="text-xs font-medium uppercase tracking-wide text-emerald-900">
                  Running Bill
                </p>
                <input
                  type="month"
                  aria-label="Select billing month"
                  value={selectedMonth}
                  onChange={(e) => setSelectedMonth(e.target.value)}
                  className="rounded border border-emerald-300 bg-white px-2 py-0.5 text-xs"
                />
              </div>
              <p className="mt-1 text-2xl font-bold text-emerald-900">
                {formatRupeesFromPaise(data.monthly_bill.total_amount_paise)}
              </p>
              <p className="mt-1 text-xs text-emerald-800">
                {formatLitresFromMl(data.monthly_bill.total_delivered_ml)} ·{" "}
                {data.monthly_bill.delivered_days} delivered, {data.monthly_bill.paused_days} paused
              </p>
            </div>
          </section>

          {/* Delivery Calendar + Selected Date Details */}
          <section className="grid gap-6 lg:grid-cols-3">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-base font-semibold text-slate-900">
                  Delivery Calendar ({selectedMonth})
                </h2>
                <span className="text-xs text-slate-500">Tap any date for details</span>
              </div>
              <DeliveryCalendar
                calendarDays={data.calendar_days}
                selectedDate={selectedDate}
                onSelectDate={(dayItem) => {
                  setSelectedDate(dayItem.delivery_date);
                  setComplaintOpen(false);
                  setComplaintText("");
                }}
              />
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">Selected Date Details</h2>
              {selectedDay ? (
                <div className="mt-3 space-y-3 text-sm">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs text-slate-600">
                      {selectedDay.delivery_date}
                    </span>
                    {selectedDay.status ? (
                      <StatusBadge status={selectedDay.status} />
                    ) : selectedDay.is_scheduled ? (
                      <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                        Upcoming delivery
                      </span>
                    ) : (
                      <span className="text-xs text-slate-500">Inactive</span>
                    )}
                  </div>

                  <div className="rounded-lg bg-slate-50 p-3 text-xs space-y-1.5">
                    <p>
                      <span className="text-slate-500">Quantity:</span>{" "}
                      <span className="font-semibold text-slate-800">
                        {formatLitresFromMl(selectedDay.quantity_ml)}
                      </span>
                    </p>
                    <p>
                      <span className="text-slate-500">Charge:</span>{" "}
                      <span className="font-semibold text-slate-800">
                        {selectedDay.status === "delivered"
                          ? formatRupeesFromPaise(selectedDay.amount_paise)
                          : "₹0.00"}
                      </span>
                    </p>
                    {selectedDay.not_delivered_reason ? (
                      <p>
                        <span className="text-slate-500">Reason:</span>{" "}
                        <span className="text-rose-700">{selectedDay.not_delivered_reason}</span>
                      </p>
                    ) : null}
                  </div>

                  {selectedDay.status === "delivered" ? (
                    <div className="pt-1">
                      {!complaintOpen ? (
                        <button
                          type="button"
                          onClick={() => {
                            setComplaintOpen(true);
                            setComplaintText("I didn't get milk on this date.");
                          }}
                          className="w-full rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                        >
                          I didn&apos;t get milk
                        </button>
                      ) : (
                        <form onSubmit={handleCalendarComplaintSubmit} className="space-y-2">
                          <label
                            htmlFor="calendar-complaint-text"
                            className="block text-xs font-medium text-slate-700"
                          >
                            Complaint for {selectedDay.delivery_date}
                          </label>
                          <textarea
                            id="calendar-complaint-text"
                            rows={2}
                            value={complaintText}
                            onChange={(e) => setComplaintText(e.target.value)}
                            className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                          />
                          <div className="flex gap-2">
                            <button
                              type="submit"
                              disabled={actionBusy}
                              className="rounded-lg bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-800"
                            >
                              Submit Complaint
                            </button>
                            <button
                              type="button"
                              onClick={() => setComplaintOpen(false)}
                              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-600"
                            >
                              Cancel
                            </button>
                          </div>
                        </form>
                      )}
                    </div>
                  ) : null}
                </div>
              ) : (
                <p className="mt-3 text-xs text-slate-500">Select a date from the calendar.</p>
              )}
            </div>
          </section>

          {/* AI Pause Assistant */}
          <section className="rounded-xl border border-emerald-200 bg-white p-5 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  AI Pause Assistant (Gemini)
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  Describe a pause or resume in plain English. Nothing is saved until you review and confirm exact dates.
                </p>
              </div>
            </div>

            <div className="mt-3 flex flex-wrap gap-2">
              {[
                "I am travelling from December 15 to December 18.",
                "Please stop milk delivery tomorrow.",
                "Resume my milk from December 20.",
              ].map((example) => (
                <button
                  key={example}
                  type="button"
                  onClick={() => {
                    setAiInput(example);
                    setAiPreview(null);
                    setAiError("");
                  }}
                  className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-700 hover:bg-slate-100"
                >
                  {example}
                </button>
              ))}
            </div>

            <form onSubmit={handleAiPreview} className="mt-3 flex flex-col gap-2 sm:flex-row">
              <input
                type="text"
                aria-label="AI pause request"
                maxLength={500}
                value={aiInput}
                onChange={(e) => setAiInput(e.target.value)}
                placeholder="e.g. I am travelling from December 15 to December 18."
                className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
              <button
                type="submit"
                disabled={aiLoading}
                className="rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
              >
                {aiLoading ? "Checking..." : "Preview Dates"}
              </button>
            </form>

            {aiError ? (
              <div role="alert" className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                {aiError}
              </div>
            ) : null}

            {aiPreview ? (
              <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-semibold uppercase text-slate-700">
                    Interpreted Intent: {aiPreview.intent}
                  </span>
                  {aiPreview.can_confirm ? (
                    <span className="rounded-full bg-emerald-100 px-2 py-0.5 font-medium text-emerald-800">
                      Ready to Confirm
                    </span>
                  ) : (
                    <span className="rounded-full bg-amber-100 px-2 py-0.5 font-medium text-amber-800">
                      Action Required
                    </span>
                  )}
                </div>

                {aiPreview.intent === "pause" && aiPreview.pause_start_date ? (
                  <p className="text-slate-800">
                    Pause dates:{" "}
                    <span className="font-mono font-semibold">
                      {aiPreview.pause_start_date}
                    </span>{" "}
                    to{" "}
                    <span className="font-mono font-semibold">
                      {aiPreview.pause_end_date ||
                        (aiPreview.is_indefinite_pause ? "Until resumed" : "Unspecified")}
                    </span>
                  </p>
                ) : null}

                {aiPreview.intent === "resume" && aiPreview.resume_date ? (
                  <p className="text-slate-800">
                    Resume date:{" "}
                    <span className="font-mono font-semibold">{aiPreview.resume_date}</span>
                    {aiPreview.target_pause_summary
                      ? ` (Pause: ${aiPreview.target_pause_summary})`
                      : ""}
                  </p>
                ) : null}

                {aiPreview.clarification_question ? (
                  <p className="text-amber-900">{aiPreview.clarification_question}</p>
                ) : null}

                {aiPreview.validation_error ? (
                  <p className="font-medium text-rose-700">{aiPreview.validation_error}</p>
                ) : null}

                {aiPreview.evaluated_at_ist ? (
                  <p className="text-slate-600">
                    Checked at {aiPreview.evaluated_at_ist.split("+")[0].replace("T", " ")} IST
                    {aiPreview.cutoff_at_ist
                      ? `; cutoff ${aiPreview.cutoff_at_ist.split("+")[0].replace("T", " ")} IST (inclusive).`
                      : "."}
                  </p>
                ) : null}

                <div className="flex flex-wrap gap-2 pt-1">
                  {aiPreview.can_confirm ? (
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={handleAiConfirm}
                      className="rounded-lg bg-emerald-700 px-3.5 py-2 font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
                    >
                      {actionBusy ? "Saving..." : "Confirm & Save"}
                    </button>
                  ) : null}

                  {aiPreview.needs_clarification ? (
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={handleSendUnclearToOwner}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-medium text-slate-700 hover:bg-slate-100"
                    >
                      Send to Owner for Review
                    </button>
                  ) : null}

                  <button
                    type="button"
                    onClick={() => setAiPreview(null)}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-600 hover:bg-slate-100"
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            ) : null}
          </section>

          {/* Pause / Resume & Message Forms */}
          <section className="grid gap-6 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">Pause & Resume Deliveries</h2>
              <p className="mt-1 text-xs text-slate-500">
                Changes affecting a delivery date must be submitted before 9:00 PM IST the previous day.
              </p>

              <form onSubmit={requestPauseConfirmation} className="mt-4 space-y-3">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="pause-start" className="block text-xs font-medium text-slate-700">
                      Start Date
                    </label>
                    <input
                      id="pause-start"
                      type="date"
                      value={pauseStart}
                      onChange={(e) => setPauseStart(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="pause-end" className="block text-xs font-medium text-slate-700">
                      End Date (optional)
                    </label>
                    <input
                      id="pause-end"
                      type="date"
                      value={pauseEnd}
                      onChange={(e) => setPauseEnd(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                </div>
                <button
                  type="submit"
                  className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  Schedule Pause
                </button>
              </form>

              <div className="mt-5 space-y-2">
                <h3 className="text-xs font-semibold uppercase text-slate-500">Pause Periods</h3>
                {data.pauses.length === 0 ? (
                  <p className="text-xs text-slate-500">No pauses scheduled.</p>
                ) : (
                  data.pauses.map((pause) => (
                    <div
                      key={pause.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-2.5 text-xs"
                    >
                      <div>
                        <span className="font-medium text-slate-800">
                          {pause.start_date} → {pause.end_date || "Until resumed"}
                        </span>
                        {!pause.is_active ? (
                          <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">
                            Cancelled
                          </span>
                        ) : null}
                      </div>
                      {pause.is_active ? (
                        <div className="flex items-center gap-1.5">
                          <input
                            type="date"
                            aria-label={`Resume date for ${pause.start_date}`}
                            value={resumeDateMap[pause.id] || ""}
                            onChange={(e) =>
                              setResumeDateMap((prev) => ({ ...prev, [pause.id]: e.target.value }))
                            }
                            className="rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                          <button
                            type="button"
                            onClick={() => requestResumeConfirmation(pause)}
                            className="rounded bg-emerald-700 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-800"
                          >
                            Resume
                          </button>
                        </div>
                      ) : null}
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Messages & Missed-Delivery Reports
              </h2>
              <form onSubmit={handleSendMessage} className="mt-4 space-y-3">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="msg-type" className="block text-xs font-medium text-slate-700">
                      Type
                    </label>
                    <select
                      id="msg-type"
                      value={messageType}
                      onChange={(e) => setMessageType(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                    >
                      <option value="missed_delivery">Missed Delivery</option>
                      <option value="complaint">Complaint</option>
                      <option value="general">General Message</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="report-date" className="block text-xs font-medium text-slate-700">
                      Delivery Date
                    </label>
                    <input
                      id="report-date"
                      type="date"
                      value={reportDate}
                      onChange={(e) => {
                        const chosen = e.target.value;
                        setReportDate(chosen);
                        const match = data.history.find((h) => h.delivery_date === chosen);
                        setReportDeliveryId(match?.delivery_id || "");
                      }}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                </div>
                <div>
                  <label htmlFor="msg-text" className="block text-xs font-medium text-slate-700">
                    Details
                  </label>
                  <textarea
                    id="msg-text"
                    rows={2}
                    value={messageText}
                    onChange={(e) => setMessageText(e.target.value)}
                    placeholder="Write your message or missed delivery details..."
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  className="rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
                >
                  Send Message
                </button>
              </form>

              <div className="mt-5 space-y-2">
                <h3 className="text-xs font-semibold uppercase text-slate-500">Your Messages</h3>
                {data.messages.length === 0 ? (
                  <p className="text-xs text-slate-500">No messages submitted yet.</p>
                ) : (
                  data.messages.map((msg) => (
                    <div key={msg.id} className="rounded-lg border border-slate-200 p-2.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-slate-800">
                          {msg.message_type}
                          {msg.delivery_date ? ` (${msg.delivery_date})` : ""}
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[11px] font-medium capitalize ${
                            MESSAGE_STATUS_STYLES[msg.status] || "bg-slate-100 text-slate-700"
                          }`}
                        >
                          {msg.status.replace("_", " ")}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-600">{msg.message}</p>
                    </div>
                  ))
                )}
              </div>
            </div>
          </section>

          {/* Day-by-Day Delivery History Table */}
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-base font-semibold text-slate-900">Day-by-Day Delivery History</h2>
            {data.history.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">No delivery history for this month.</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                      <th className="py-2 pr-4">Date</th>
                      <th className="py-2 pr-4">Status</th>
                      <th className="py-2 pr-4">Quantity</th>
                      <th className="py-2 pr-4">Amount</th>
                      <th className="py-2">Notes</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.history.map((item) => (
                      <tr key={item.delivery_date}>
                        <td className="py-2 pr-4 font-mono text-xs">{item.delivery_date}</td>
                        <td className="py-2 pr-4">
                          <StatusBadge status={item.status} />
                        </td>
                        <td className="py-2 pr-4 text-xs">
                          {formatLitresFromMl(item.quantity_ml)}
                        </td>
                        <td className="py-2 pr-4 text-xs font-medium">
                          {item.status === "delivered"
                            ? formatRupeesFromPaise(item.amount_paise)
                            : "—"}
                        </td>
                        <td className="py-2 text-xs text-slate-500">
                          {item.not_delivered_reason || "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      ) : null}
    </main>
  );
}

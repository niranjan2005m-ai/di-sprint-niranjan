import { useCallback, useEffect, useState } from "react";
import StatusBadge from "../components/StatusBadge";
import {
  customerApi,
  formatLitresFromMl,
  formatRupeesFromPaise,
} from "../services/api";

export default function CustomerDashboard() {
  const [selectedMonth, setSelectedMonth] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Pause form state
  const [pauseStart, setPauseStart] = useState("");
  const [pauseEnd, setPauseEnd] = useState("");
  const [resumeDateMap, setResumeDateMap] = useState({});

  // Message / missed-delivery form state
  const [messageType, setMessageType] = useState("missed_delivery");
  const [reportDate, setReportDate] = useState("");
  const [reportDeliveryId, setReportDeliveryId] = useState("");
  const [messageText, setMessageText] = useState("");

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
      if (!reportDate && res.today_ist) {
        setReportDate(res.today_ist);
      }
    } catch (err) {
      setError(err.message || "Failed to load customer dashboard.");
    } finally {
      setLoading(false);
    }
  }, [reportDate]);

  useEffect(() => {
    loadDashboard(selectedMonth || undefined);
  }, [selectedMonth]); // eslint-disable-line react-hooks/exhaustive-deps

  async function handleCreatePause(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    if (!pauseStart) {
      setError("Please select a pause start date.");
      return;
    }
    try {
      await customerApi.createPause(pauseStart, pauseEnd || null);
      setPauseStart("");
      setPauseEnd("");
      setNotice("Pause period scheduled.");
      await loadDashboard(selectedMonth);
    } catch (err) {
      setError(err.message || "Could not schedule pause.");
    }
  }

  async function handleResumePause(pauseId) {
    setError("");
    setNotice("");
    const resumeDate = resumeDateMap[pauseId];
    if (!resumeDate) {
      setError("Please select a resume date.");
      return;
    }
    try {
      await customerApi.resumePause(pauseId, resumeDate);
      setNotice("Pause updated for resume date.");
      await loadDashboard(selectedMonth);
    } catch (err) {
      setError(err.message || "Could not resume pause.");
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
      setError("Please choose the delivery date for the missed delivery report.");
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
      setNotice("Your message has been sent to Gokula Fresh Dairy.");
      await loadDashboard(selectedMonth);
    } catch (err) {
      setError(err.message || "Could not send message.");
    }
  }

  if (loading && !data) {
    return (
      <main className="mx-auto max-w-5xl px-4 py-8 text-sm text-slate-600">
        Loading customer dashboard...
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-5xl space-y-6 px-4 py-8">
      {error ? (
        <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </div>
      ) : null}

      {data ? (
        <>
          {/* Summary cards */}
          <section className="grid gap-4 md:grid-cols-3">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <p className="text-xs font-medium uppercase text-slate-500">Household</p>
              <h1 className="mt-1 text-xl font-bold text-slate-900">
                {data.household.household_name}
              </h1>
              <p className="mt-1 text-xs text-slate-600">{data.household.address}</p>
              <p className="mt-2 text-sm font-medium text-slate-800">
                Daily: {formatLitresFromMl(data.household.daily_quantity_ml)}
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <p className="text-xs font-medium uppercase text-slate-500">
                Today ({data.today_ist})
              </p>
              <div className="mt-2">
                {data.today_status ? (
                  <StatusBadge status={data.today_status} />
                ) : (
                  <span className="text-sm text-slate-500">Subscription inactive</span>
                )}
              </div>
              <p className="mt-3 text-xs text-slate-500">
                Started: {data.household.start_date}
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <p className="text-xs font-medium uppercase text-slate-500">Monthly Bill</p>
                <input
                  type="month"
                  aria-label="Select billing month"
                  value={selectedMonth}
                  onChange={(e) => setSelectedMonth(e.target.value)}
                  className="rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
              <p className="mt-2 text-2xl font-bold text-emerald-700">
                {formatRupeesFromPaise(data.monthly_bill.total_amount_paise)}
              </p>
              <p className="mt-1 text-xs text-slate-600">
                {formatLitresFromMl(data.monthly_bill.total_delivered_ml)} delivered ·{" "}
                {data.monthly_bill.delivered_days}d delivered, {data.monthly_bill.paused_days}d paused
              </p>
            </div>
          </section>

          {/* Pause & Resume */}
          <section className="grid gap-6 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">Pause Milk Delivery</h2>
              <p className="mt-1 text-xs text-slate-500">
                Cutoff: changes affecting a delivery date must be submitted by 9:00 PM IST the previous day.
              </p>
              <form onSubmit={handleCreatePause} className="mt-4 space-y-3">
                <div className="grid grid-cols-2 gap-3">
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
                <h3 className="text-xs font-semibold uppercase text-slate-500">Pause History</h3>
                {data.pauses.length === 0 ? (
                  <p className="text-xs text-slate-500">No pauses recorded.</p>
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
                            onClick={() => handleResumePause(pause.id)}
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

            {/* Missed Delivery / Message Form */}
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Report Missed Delivery or Send Message
              </h2>
              <form onSubmit={handleSendMessage} className="mt-4 space-y-3">
                <div className="grid grid-cols-2 gap-3">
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
                        const chosenDate = e.target.value;
                        setReportDate(chosenDate);
                        const match = data.history.find((h) => h.delivery_date === chosenDate);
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
                    placeholder="Describe the missed delivery or message..."
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  className="rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
                >
                  Submit Report
                </button>
              </form>

              <div className="mt-5 space-y-2">
                <h3 className="text-xs font-semibold uppercase text-slate-500">Recent Messages</h3>
                {data.messages.length === 0 ? (
                  <p className="text-xs text-slate-500">No messages sent yet.</p>
                ) : (
                  data.messages.map((msg) => (
                    <div key={msg.id} className="rounded-lg border border-slate-200 p-2.5 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-medium text-slate-800">
                          {msg.message_type} {msg.delivery_date ? `(${msg.delivery_date})` : ""}
                        </span>
                        <span className="rounded bg-slate-100 px-2 py-0.5 capitalize text-slate-700">
                          {msg.status}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-600">{msg.message}</p>
                    </div>
                  ))
                )}
              </div>
            </div>
          </section>

          {/* Day-by-Day Delivery History */}
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-base font-semibold text-slate-900">Day-by-Day Delivery History</h2>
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
                      <td className="py-2 pr-4 text-xs">{formatLitresFromMl(item.quantity_ml)}</td>
                      <td className="py-2 pr-4 text-xs font-medium">
                        {item.status === "delivered" ? formatRupeesFromPaise(item.amount_paise) : "—"}
                      </td>
                      <td className="py-2 text-xs text-slate-500">
                        {item.not_delivered_reason || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      ) : null}
    </main>
  );
}

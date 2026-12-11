import { useCallback, useEffect, useState } from "react";
import StatusBadge from "../components/StatusBadge";
import {
  formatLitresFromMl,
  formatRupeesFromPaise,
  ownerApi,
} from "../services/api";

export default function OwnerDashboard() {
  const [tab, setTab] = useState("bills");
  const [dashboard, setDashboard] = useState(null);
  const [households, setHouseholds] = useState([]);
  const [selectedMonth, setSelectedMonth] = useState("");
  const [proofDate, setProofDate] = useState("");
  const [proofItems, setProofItems] = useState([]);
  const [unmarkedItems, setUnmarkedItems] = useState([]);
  const [corrections, setCorrections] = useState([]);
  const [messages, setMessages] = useState([]);

  // Correction form state
  const [corrHouseholdId, setCorrHouseholdId] = useState("");
  const [corrDate, setCorrDate] = useState("");
  const [corrStatus, setCorrStatus] = useState("delivered");
  const [corrReason, setCorrReason] = useState("");
  const [corrNotDeliveredReason, setCorrNotDeliveredReason] = useState("");

  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadAll = useCallback(async (monthVal, dateVal) => {
    setError("");
    try {
      const dash = await ownerApi.dashboard();
      setDashboard(dash);

      const effectiveMonth =
        monthVal || `${dash.today_ist.slice(0, 7)}`;
      const effectiveDate = dateVal || dash.today_ist;
      if (!monthVal) setSelectedMonth(effectiveMonth);
      if (!dateVal) setProofDate(effectiveDate);

      const [hhList, proofList, unmarkedList, corrList, msgList] = await Promise.all([
        ownerApi.households(effectiveMonth),
        ownerApi.deliveries(effectiveDate),
        ownerApi.unmarked(),
        ownerApi.corrections(),
        ownerApi.messages(),
      ]);
      setHouseholds(hhList);
      setProofItems(proofList);
      setUnmarkedItems(unmarkedList);
      setCorrections(corrList);
      setMessages(msgList);
      if (!corrHouseholdId && hhList.length > 0) {
        setCorrHouseholdId(hhList[0].household.id);
      }
    } catch (err) {
      setError(err.message || "Failed to load owner dashboard.");
    }
  }, [corrHouseholdId]);

  useEffect(() => {
    loadAll(selectedMonth || undefined, proofDate || undefined);
  }, [selectedMonth, proofDate]); // eslint-disable-line react-hooks/exhaustive-deps

  async function handleSubmitCorrection(event) {
    event.preventDefault();
    setError("");
    setNotice("");
    if (!corrHouseholdId || !corrDate || !corrReason.trim()) {
      setError("Household, date, and correction reason are required.");
      return;
    }
    if (corrStatus === "not_delivered" && !corrNotDeliveredReason.trim()) {
      setError("Please provide a not-delivered reason.");
      return;
    }

    try {
      await ownerApi.correctDelivery({
        household_id: corrHouseholdId,
        delivery_date: corrDate,
        corrected_status: corrStatus,
        correction_reason: corrReason.trim(),
        not_delivered_reason:
          corrStatus === "not_delivered" ? corrNotDeliveredReason.trim() : null,
      });
      setCorrReason("");
      setCorrNotDeliveredReason("");
      setNotice("Delivery record updated and audit history saved.");
      await loadAll(selectedMonth, proofDate);
    } catch (err) {
      setError(err.message || "Failed to apply correction.");
    }
  }

  async function handleResolveMessage(msgId, nextStatus) {
    setError("");
    try {
      await ownerApi.updateMessageStatus(msgId, nextStatus);
      await loadAll(selectedMonth, proofDate);
    } catch (err) {
      setError(err.message || "Failed to update message status.");
    }
  }

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 py-8">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Owner Operations Dashboard</h1>
        <p className="text-sm text-slate-600">
          Gokula Fresh Dairy overview, monthly billing, daily proof, and audit corrections.
        </p>
      </div>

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

      {dashboard ? (
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4">
            <p className="text-xs font-medium uppercase text-emerald-800">
              Tomorrow&apos;s Milk ({dashboard.tomorrow_ist})
            </p>
            <p className="mt-1 text-2xl font-bold text-emerald-900">
              {formatLitresFromMl(dashboard.tomorrow_total_ml)}
            </p>
            <p className="mt-1 text-xs text-emerald-800">
              {dashboard.tomorrow_household_count} active non-paused households
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <p className="text-xs font-medium uppercase text-slate-500">
              Today&apos;s Route ({dashboard.today_ist})
            </p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {dashboard.today_delivered_count} / {dashboard.today_total_active_route}
            </p>
            <p className="mt-1 text-xs text-slate-600">
              {dashboard.today_pending_count} pending · {dashboard.today_not_delivered_count} not delivered
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <p className="text-xs font-medium uppercase text-slate-500">Past Unmarked</p>
            <p className="mt-1 text-2xl font-bold text-orange-700">
              {dashboard.unmarked_past_count}
            </p>
            <p className="mt-1 text-xs text-slate-600">Require owner resolution</p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <p className="text-xs font-medium uppercase text-slate-500">Open Messages</p>
            <p className="mt-1 text-2xl font-bold text-slate-900">
              {dashboard.open_messages_count}
            </p>
            <p className="mt-1 text-xs text-slate-600">Customer complaints & notes</p>
          </div>
        </section>
      ) : null}

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
        {[
          ["bills", "Households & Bills"],
          ["proof", "Daily Delivery Proof"],
          ["corrections", `Unmarked & Corrections (${unmarkedItems.length})`],
          ["messages", `Messages (${messages.length})`],
        ].map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              tab === key
                ? "bg-slate-900 text-white"
                : "bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "bills" ? (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-slate-900">Households & Monthly Bills</h2>
            <input
              type="month"
              aria-label="Billing month"
              value={selectedMonth}
              onChange={(e) => setSelectedMonth(e.target.value)}
              className="rounded border border-slate-300 px-2.5 py-1 text-xs"
            />
          </div>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <th className="py-2 pr-4">Household</th>
                  <th className="py-2 pr-4">Daily Qty</th>
                  <th className="py-2 pr-4">Delivered Days</th>
                  <th className="py-2 pr-4">Paused Days</th>
                  <th className="py-2 pr-4">Litres Billed</th>
                  <th className="py-2">Monthly Bill</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {households.map((row) => (
                  <tr key={row.household.id}>
                    <td className="py-2 pr-4 font-medium">
                      {row.household.household_name}
                      {!row.household.is_active ? (
                        <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-500">
                          Inactive
                        </span>
                      ) : null}
                    </td>
                    <td className="py-2 pr-4 text-xs">
                      {formatLitresFromMl(row.household.daily_quantity_ml)}
                    </td>
                    <td className="py-2 pr-4 text-xs">{row.monthly_bill.delivered_days}</td>
                    <td className="py-2 pr-4 text-xs">{row.monthly_bill.paused_days}</td>
                    <td className="py-2 pr-4 text-xs">
                      {formatLitresFromMl(row.monthly_bill.total_delivered_ml)}
                    </td>
                    <td className="py-2 text-xs font-semibold text-emerald-700">
                      {formatRupeesFromPaise(row.monthly_bill.total_amount_paise)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {tab === "proof" ? (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-slate-900">Daily Delivery Proof</h2>
            <input
              type="date"
              aria-label="Proof date"
              value={proofDate}
              onChange={(e) => setProofDate(e.target.value)}
              className="rounded border border-slate-300 px-2.5 py-1 text-xs"
            />
          </div>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <th className="py-2 pr-4">Household</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2 pr-4">Quantity</th>
                  <th className="py-2 pr-4">Marked By</th>
                  <th className="py-2 pr-4">Reason</th>
                  <th className="py-2">Corrections</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {proofItems.map((item) => (
                  <tr key={item.household_id}>
                    <td className="py-2 pr-4 font-medium">{item.household_name}</td>
                    <td className="py-2 pr-4">
                      <StatusBadge status={item.status} />
                    </td>
                    <td className="py-2 pr-4 text-xs">{formatLitresFromMl(item.quantity_ml)}</td>
                    <td className="py-2 pr-4 text-xs">{item.marked_by_name || "—"}</td>
                    <td className="py-2 pr-4 text-xs text-slate-600">
                      {item.not_delivered_reason || "—"}
                    </td>
                    <td className="py-2 text-xs">{item.correction_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {tab === "corrections" ? (
        <section className="space-y-6">
          <div className="grid gap-6 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Past Unmarked Deliveries ({unmarkedItems.length})
              </h2>
              <div className="mt-3 space-y-2">
                {unmarkedItems.length === 0 ? (
                  <p className="text-xs text-slate-500">No unmarked past deliveries found.</p>
                ) : (
                  unmarkedItems.map((item) => (
                    <div
                      key={`${item.household_id}-${item.delivery_date}`}
                      className="flex items-center justify-between rounded-lg border border-slate-200 p-2.5 text-xs"
                    >
                      <div>
                        <span className="font-semibold text-slate-800">{item.household_name}</span>
                        <span className="ml-2 font-mono text-slate-600">{item.delivery_date}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setCorrHouseholdId(item.household_id);
                          setCorrDate(item.delivery_date);
                        }}
                        className="rounded bg-slate-900 px-2.5 py-1 font-medium text-white hover:bg-slate-800"
                      >
                        Select to Resolve
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">
                Resolve Unmarked or Correct Delivery
              </h2>
              <form onSubmit={handleSubmitCorrection} className="mt-3 space-y-3">
                <div>
                  <label htmlFor="corr-hh" className="block text-xs font-medium text-slate-700">
                    Household
                  </label>
                  <select
                    id="corr-hh"
                    value={corrHouseholdId}
                    onChange={(e) => setCorrHouseholdId(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                  >
                    {households.map((row) => (
                      <option key={row.household.id} value={row.household.id}>
                        {row.household.household_name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="corr-date" className="block text-xs font-medium text-slate-700">
                      Delivery Date
                    </label>
                    <input
                      id="corr-date"
                      type="date"
                      value={corrDate}
                      onChange={(e) => setCorrDate(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="corr-status" className="block text-xs font-medium text-slate-700">
                      Corrected Status
                    </label>
                    <select
                      id="corr-status"
                      value={corrStatus}
                      onChange={(e) => setCorrStatus(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                    >
                      <option value="delivered">Delivered</option>
                      <option value="not_delivered">Not Delivered</option>
                    </select>
                  </div>
                </div>
                {corrStatus === "not_delivered" ? (
                  <div>
                    <label htmlFor="corr-nd-reason" className="block text-xs font-medium text-slate-700">
                      Not-Delivered Reason
                    </label>
                    <input
                      id="corr-nd-reason"
                      type="text"
                      value={corrNotDeliveredReason}
                      onChange={(e) => setCorrNotDeliveredReason(e.target.value)}
                      placeholder="e.g. Gate locked"
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                    />
                  </div>
                ) : null}
                <div>
                  <label htmlFor="corr-reason" className="block text-xs font-medium text-slate-700">
                    Audit Correction Reason
                  </label>
                  <textarea
                    id="corr-reason"
                    rows={2}
                    value={corrReason}
                    onChange={(e) => setCorrReason(e.target.value)}
                    placeholder="Why is this record being resolved or corrected?"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  className="rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800"
                >
                  Save Correction
                </button>
              </form>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-base font-semibold text-slate-900">Correction Audit History</h2>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                    <th className="py-2 pr-4">Household</th>
                    <th className="py-2 pr-4">Date</th>
                    <th className="py-2 pr-4">Original → Corrected</th>
                    <th className="py-2 pr-4">Reason</th>
                    <th className="py-2">Owner</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {corrections.map((c) => (
                    <tr key={c.id}>
                      <td className="py-2 pr-4 font-medium">{c.household_name}</td>
                      <td className="py-2 pr-4 font-mono text-xs">{c.delivery_date}</td>
                      <td className="py-2 pr-4 text-xs">
                        <StatusBadge status={c.original_status} /> →{" "}
                        <StatusBadge status={c.corrected_status} />
                      </td>
                      <td className="py-2 pr-4 text-xs text-slate-700">{c.correction_reason}</td>
                      <td className="py-2 text-xs text-slate-600">{c.owner_name}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      ) : null}

      {tab === "messages" ? (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Household Messages & Missed-Delivery Reports
          </h2>
          <div className="mt-4 space-y-3">
            {messages.length === 0 ? (
              <p className="text-xs text-slate-500">No messages reported.</p>
            ) : (
              messages.map((msg) => (
                <div
                  key={msg.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 p-3 text-sm"
                >
                  <div>
                    <p className="font-semibold text-slate-900">
                      {msg.household_name} ·{" "}
                      <span className="font-normal text-xs text-slate-600">
                        {msg.message_type}
                        {msg.delivery_date ? ` (${msg.delivery_date})` : ""}
                      </span>
                    </p>
                    <p className="mt-1 text-xs text-slate-700">{msg.message}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-xs capitalize">
                      {msg.status}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        handleResolveMessage(msg.id, msg.status === "open" ? "resolved" : "open")
                      }
                      className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium hover:bg-slate-100"
                    >
                      {msg.status === "open" ? "Mark Resolved" : "Reopen"}
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </section>
      ) : null}
    </main>
  );
}
